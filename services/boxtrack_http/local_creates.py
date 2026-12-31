"""Authenticated local mutation transport. No hosted or legacy registration."""
import json
import re
from uuid import uuid4

from flask import Blueprint, g, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from services.boxtrack_application.inventory_creates import InventoryCreateService
from services.boxtrack_application.inventory_updates import (
    InventoryUpdateService, InventoryPreconditionRequired, InventoryVersionMismatch, MAX_VERSION,
    ContainerRelocationConflict,
)
from services.boxtrack_application.write_validation import normalize_idempotency_key
from services.boxtrack_application.stock_transfers import StockTransferService, StockConflict
from services.boxtrack_application.detail_writes import DetailWriteService
from services.boxtrack_persistence.creation_receipts import CreationConflict
from services.boxtrack_persistence.setting_types import Level, SettingKey
from services.boxtrack_persistence.container_numbers import NumberSequenceExhausted
from .local_protocol import LocalReadProtocol, LocalValidation
from .confirmation import confirmation_result
from .read_routes import PREFIX, V2_PREFIX, _is_uuidv7, _path_id
from services.boxtrack_application.quantity_projections import quantity_response


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Nonfinite JSON number")


def _body(*, limit=None):
    if request.mimetype != "application/json":
        raise LocalValidation("body", "JSON object required.")
    try:
        if limit is None:
            raw = request.get_data()
        else:
            # Only explicitly registered larger endpoints use this bounded
            # stream; keep the auth/ordinary 4096-byte limit unchanged.
            from werkzeug.wsgi import get_input_stream
            if request.content_length is None or request.content_length > limit:
                raise RequestEntityTooLarge()
            raw = get_input_stream(request.environ, max_content_length=limit).read(limit + 1)
            if len(raw) > limit:
                raise RequestEntityTooLarge()
        value = json.loads(raw.decode("utf-8"),
                           object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        # Reject unpaired surrogate escapes rather than passing invalid text to SQL.
        json.dumps(value, ensure_ascii=False).encode("utf-8")
    except (ValueError, UnicodeError, RecursionError):
        raise LocalValidation("body", "Invalid JSON object.") from None
    if not isinstance(value, dict):
        raise LocalValidation("body", "JSON object required.")
    return value


def _key():
    key = request.headers.get("Idempotency-Key")
    # WSGI can coalesce repeated headers. Refuse ambiguous comma-separated keys.
    if key is not None and ("," in key or not key.isascii()):
        raise LocalValidation("Idempotency-Key", "Invalid Idempotency-Key.")
    try:
        return normalize_idempotency_key(key)
    except ValueError:
        raise LocalValidation("Idempotency-Key", "Invalid Idempotency-Key.") from None


def _expected_version():
    value = request.headers.get("If-Match")
    if value is None:
        raise InventoryPreconditionRequired("A current version is required")
    # Exactly one strong canonical quoted version; reject weak tags and lists.
    if not re.fullmatch(r'"[1-9][0-9]{0,9}"', value):
        raise LocalValidation("If-Match", "Expected a quoted positive integer version.")
    version = int(value[1:-1])
    if version > MAX_VERSION:
        raise LocalValidation("If-Match", "Version is out of range.")
    return version


def _expected_token():
    """The quoted token of a group read (#263), which stands for several versions."""
    value = request.headers.get("If-Match")
    if value is None:
        raise InventoryPreconditionRequired("A current group token is required")
    if not re.fullmatch(r'"[0-9a-f]{64}"', value):
        raise LocalValidation("If-Match", "Expected the quoted token of a group read.")
    return value[1:-1]


def create_local_creation_routes(service: InventoryCreateService, *, authenticate, origin: str,
                                 updates: InventoryUpdateService | None = None,
                                 stock: StockTransferService | None = None, recent_views=None, workspace_preferences=None, packing_continuation=None, shared_media=None, production_recipes=None, production_events=None, canonical_quantities=False, packing_session=None, household_settings=None, settings=None,
                                 details: DetailWriteService | None = None):
    if not isinstance(service, InventoryCreateService) or not callable(authenticate):
        raise TypeError("Trusted creation service and authenticator required")
    if updates is not None and not isinstance(updates, InventoryUpdateService):
        raise TypeError("Trusted update service required")
    if stock is not None and not isinstance(stock, StockTransferService):
        raise TypeError("Trusted stock service required")
    if details is not None and not isinstance(details, DetailWriteService):
        raise TypeError("Trusted detail service required")
    protocol = LocalReadProtocol()
    if type(canonical_quantities) is not bool:
        raise TypeError("Explicit inventory contract required")
    blueprint = Blueprint("boxtrack_local_creates_v2" if canonical_quantities else "boxtrack_local_creates",
                          __name__, url_prefix=V2_PREFIX if canonical_quantities else PREFIX)

    def quantity_result(record):
        return quantity_response(record) if canonical_quantities else record

    def transfer_result(record):
        if not canonical_quantities:
            return record
        return {"remaining": quantity_response(record["remaining"]) if record["remaining"] is not None else None,
                "destination": quantity_response(record["destination"])}

    @blueprint.before_request
    def establish_request():
        g.boxtrack_request_id = str(uuid4())
        # Enforce CSRF in the write blueprint as well as the enclosing app.
        # The enclosing app must establish the trusted HTTPS origin.
        if (not request.is_secure or request.host_url.rstrip("/") != origin
                or request.headers.get("Origin") != origin or request.headers.get("X-CSRF") != "1"):
            return protocol.problem(403, "FORBIDDEN", "Request protection required.")
        principal = authenticate(request)
        if not _is_uuidv7(principal):
            raise protocol.unauthorized()
        g.boxtrack_account_id = principal

    @blueprint.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        if hasattr(g, "boxtrack_request_id"):
            response.headers["X-Request-Id"] = g.boxtrack_request_id
        return response

    protocol.install_errors(blueprint)

    @blueprint.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return protocol.problem(413, "VALIDATION_FAILED", "Request body is too large.")

    def create(group_id, operation, *resource_ids, success_status=201, body_limit=None, project=lambda result: result):
        scope = {"account_id": g.boxtrack_account_id,
                 "group_id": _path_id(group_id, "groupId", protocol)}
        if request.args:
            raise LocalValidation("query", "Unsupported query parameter.")
        if "If-Match" in request.headers:
            raise LocalValidation("If-Match", "Not supported on creation.")
        payload, key = _body(limit=body_limit), _key()
        try:
            result = operation(*resource_ids, payload, **scope, idempotency_key=key)
        except (CreationConflict, NumberSequenceExhausted, StockConflict, InventoryVersionMismatch):
            raise
        except ValueError:
            # Domain validation messages can contain user input; do not reflect them.
            raise LocalValidation("body", "Invalid creation request.") from None
        return jsonify(protocol.detail_body(project(result), g.boxtrack_request_id)), success_status

    @blueprint.post("/groups/<group_id>/warranty-policies", provide_automatic_options=False)
    def create_warranty_policy(group_id):
        return create(group_id, service.create_warranty_policy)

    @blueprint.post("/groups/<group_id>/locations", provide_automatic_options=False)
    def location(group_id):
        return create(group_id, service.create_location)

    @blueprint.post("/groups/<group_id>/catalogue-items", provide_automatic_options=False)
    def catalogue_item(group_id):
        return create(group_id, service.create_catalogue_item)

    @blueprint.post("/groups/<group_id>/containers", provide_automatic_options=False)
    def container(group_id):
        return create(group_id, service.create_container)

    def move(group_id, resource_id, field, operation, *, project=lambda result: result, body_limit=None,
             invalid="Invalid movement request.", precondition=_expected_version):
        scope = {"account_id": g.boxtrack_account_id,
                 "group_id": _path_id(group_id, "groupId", protocol)}
        # Household settings have no ID besides the household's own.
        target = () if resource_id is None else (_path_id(resource_id, field, protocol),)
        if request.args:
            raise LocalValidation("query", "Unsupported query parameter.")
        version = precondition()
        payload, key = _body(limit=body_limit), _key()
        try:
            result = operation(*target, payload, **scope, expected_version=version,
                               idempotency_key=key)
        except (InventoryPreconditionRequired, InventoryVersionMismatch, CreationConflict,
                StockConflict, ContainerRelocationConflict):
            raise
        except ValueError:
            raise LocalValidation("body", invalid) from None
        return jsonify(protocol.detail_body(project(result), g.boxtrack_request_id))

    if details is not None:
        # Type details, barcodes and Item details (#178 phase 6b). Long text and
        # 50 options do not fit the ordinary 4096-byte limit.
        detail_limit, invalid = 262144, "Invalid detail request."

        def segments_result(record):
            if not canonical_quantities:
                return record
            return {name: quantity_response(value) if isinstance(value, dict) else value for name, value in record.items()}

        def group_result(record):
            return {**record, "changes": [segments_result(change) for change in record["changes"]]}

        def undo_result(record):
            result = segments_result(record)
            if canonical_quantities and "sources" in record:
                result["sources"] = [quantity_response(source) for source in record["sources"]]
            return result

        @blueprint.post("/groups/<group_id>/catalogue-items/<item_id>/details", provide_automatic_options=False)
        def create_type_detail(group_id, item_id):
            return create(group_id, details.create_definition, _path_id(item_id, "itemId", protocol), body_limit=detail_limit)

        @blueprint.patch("/groups/<group_id>/catalogue-items/<item_id>/details/<definition_id>", provide_automatic_options=False)
        def update_type_detail(group_id, item_id, definition_id):
            item = _path_id(item_id, "itemId", protocol)
            return move(group_id, definition_id, "definitionId",
                        lambda definition, payload, **scope: details.update_definition(item, definition, payload, **scope),
                        body_limit=detail_limit, invalid=invalid)

        @blueprint.patch("/groups/<group_id>/catalogue-items/<item_id>/barcodes", provide_automatic_options=False)
        def change_barcodes(group_id, item_id):
            return move(group_id, item_id, "itemId", details.change_barcodes, invalid=invalid)

        @blueprint.patch("/groups/<group_id>/placements/<placement_id>/details", provide_automatic_options=False)
        def set_segment_details(group_id, placement_id):
            return move(group_id, placement_id, "placementId", details.set_segment_details,
                        project=segments_result, body_limit=detail_limit, invalid=invalid)

        @blueprint.patch("/groups/<group_id>/placements/<placement_id>/group-details", provide_automatic_options=False)
        def set_group_details(group_id, placement_id):
            return move(group_id, placement_id, "placementId",
                        lambda placement, payload, *, expected_version, **scope: details.set_group_details(
                            placement, payload, expected_token=expected_version, **scope),
                        project=group_result, body_limit=detail_limit, invalid=invalid, precondition=_expected_token)

        @blueprint.post("/groups/<group_id>/detail-changes/<change_id>/undo", provide_automatic_options=False)
        def undo_segment_details(group_id, change_id):
            return create(group_id, details.undo_segment_details, _path_id(change_id, "changeId", protocol),
                          success_status=200, project=undo_result)

    if production_recipes is not None:
        @blueprint.post("/groups/<group_id>/production-recipes", provide_automatic_options=False)
        def create_production_recipe(group_id):
            return create(group_id, production_recipes.create, body_limit=262144)

        @blueprint.patch("/groups/<group_id>/production-recipes/<recipe_id>", provide_automatic_options=False)
        def revise_production_recipe(group_id, recipe_id):
            return move(group_id, recipe_id, "recipeId", production_recipes.revise, body_limit=262144)

    if production_events is not None:
        @blueprint.post("/groups/<group_id>/production-events", provide_automatic_options=False)
        def complete_production(group_id):
            return create(group_id, production_events.complete, body_limit=262144)

    if packing_continuation is not None:
        @blueprint.post("/groups/<group_id>/packing-continuation", provide_automatic_options=False)
        def set_packing_continuation(group_id):
            if request.args or "If-Match" in request.headers or "Idempotency-Key" in request.headers:
                raise LocalValidation("request", "Unsupported query or header.")
            group = _path_id(group_id, "groupId", protocol)
            body = _body()
            if set(body) != {"containerId", "expectedSessionId"}:
                raise LocalValidation("body", "Expected containerId and expectedSessionId.")
            for field in ("containerId", "expectedSessionId"):
                if body[field] is not None and not isinstance(body[field], str):
                    raise LocalValidation(field, "Expected UUID or null.")
            target = _path_id(body["containerId"], "containerId", protocol) if body["containerId"] is not None else None
            expected = _path_id(body["expectedSessionId"], "expectedSessionId", protocol) if body["expectedSessionId"] is not None else None
            result = packing_continuation.set(target, expected, account_id=g.boxtrack_account_id, group_id=group)
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

    if packing_session is not None:
        # Multi-box packing session (#215). Same request protection as the
        # legacy continuation POST: exact Origin/CSRF (before_request), no
        # query, If-Match or Idempotency-Key, and an exact body. Writes are
        # compare-and-set on expectedSessionId.
        def session_body(group_id, fields):
            if request.args or "If-Match" in request.headers or "Idempotency-Key" in request.headers:
                raise LocalValidation("request", "Unsupported query or header.")
            group = _path_id(group_id, "groupId", protocol)
            body = _body()
            if set(body) != set(fields):
                raise LocalValidation("body", "Expected " + " and ".join(sorted(fields)) + ".")
            values = {}
            for field, kind in fields.items():
                value = body[field]
                if kind == "bool":
                    if type(value) is not bool:
                        raise LocalValidation(field, "Expected boolean.")
                    values[field] = value
                    continue
                if value is None:
                    if kind == "uuid":
                        raise LocalValidation(field, "Expected UUID.")
                    values[field] = None
                    continue
                if not isinstance(value, str):
                    raise LocalValidation(field, "Expected UUID or null." if kind == "uuid?" else "Expected UUID.")
                values[field] = _path_id(value, field, protocol)
            return {"account_id": g.boxtrack_account_id, "group_id": group}, values

        def session_result(result):
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.post("/groups/<group_id>/packing-session/boxes", provide_automatic_options=False)
        def open_packing_box(group_id):
            scope, body = session_body(group_id, {"containerId": "uuid", "expectedSessionId": "uuid?"})
            return session_result(packing_session.open(body["containerId"], body["expectedSessionId"], **scope))

        @blueprint.post("/groups/<group_id>/packing-session/active", provide_automatic_options=False)
        def set_active_packing_box(group_id):
            scope, body = session_body(group_id, {"containerId": "uuid", "expectedSessionId": "uuid"})
            return session_result(packing_session.set_active(body["containerId"], body["expectedSessionId"], **scope))

        @blueprint.post("/groups/<group_id>/packing-session/area", provide_automatic_options=False)
        def set_packing_area(group_id):
            scope, body = session_body(group_id, {"locationId": "uuid?", "expectedSessionId": "uuid"})
            return session_result(packing_session.set_area(body["locationId"], body["expectedSessionId"], **scope))

        @blueprint.post("/groups/<group_id>/packing-session/boxes/<container_id>/close", provide_automatic_options=False)
        def close_packing_box(group_id, container_id):
            box = _path_id(container_id, "containerId", protocol)
            scope, body = session_body(group_id, {"expectedSessionId": "uuid?"})
            return session_result(packing_session.close(box, body["expectedSessionId"], **scope))

        @blueprint.post("/groups/<group_id>/packing-session/boxes/<container_id>/reopen", provide_automatic_options=False)
        def reopen_packing_box(group_id, container_id):
            box = _path_id(container_id, "containerId", protocol)
            scope, body = session_body(group_id, {"expectedSessionId": "uuid?"})
            return session_result(packing_session.reopen(box, body["expectedSessionId"], **scope))

        @blueprint.post("/groups/<group_id>/packing-session/finish", provide_automatic_options=False)
        def finish_packing_session(group_id):
            scope, body = session_body(group_id, {"expectedSessionId": "uuid?", "closeBoxes": "bool"})
            return session_result(packing_session.finish(body["expectedSessionId"], body["closeBoxes"], **scope))

    if household_settings is not None:
        @blueprint.patch("/groups/<group_id>/household-settings", provide_automatic_options=False)
        def update_household_settings(group_id):
            return move(group_id, None, None, household_settings.update, invalid="Invalid household settings request.")

    if settings is not None:
        @blueprint.patch("/groups/<group_id>/settings/<setting_key>/<level>", provide_automatic_options=False)
        def update_setting(group_id, setting_key, level):
            for field, value, known in (("settingKey", setting_key, SettingKey), ("level", level, Level)):
                if value not in set(known):
                    raise LocalValidation(field, "Unknown setting or level.")
            return move(group_id, None, None,
                        lambda payload, **scope: settings.update(SettingKey(setting_key), Level(level), payload, **scope),
                        invalid="Invalid setting request.")

    if workspace_preferences is not None:
        @blueprint.post("/groups/<group_id>/workspace-preferences", provide_automatic_options=False)
        def save_workspace_preferences(group_id):
            if request.args or "If-Match" in request.headers or "Idempotency-Key" in request.headers:
                raise LocalValidation("request", "Unsupported query or header.")
            group = _path_id(group_id, "groupId", protocol)
            try:
                result = workspace_preferences.save(_body(), account_id=g.boxtrack_account_id, group_id=group)
            except LocalValidation:
                raise
            except ValueError:
                raise LocalValidation("body", "Invalid workspace preferences.") from None
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

    if recent_views is not None:
        @blueprint.post("/groups/<group_id>/recent-views", provide_automatic_options=False)
        def record_recent_view(group_id):
            if request.args or "If-Match" in request.headers or "Idempotency-Key" in request.headers:
                raise LocalValidation("request", "Unsupported query or header.")
            group = _path_id(group_id, "groupId", protocol)
            body = _body()
            if set(body) != {"kind", "resourceId"} or not isinstance(body["kind"], str) or not isinstance(body["resourceId"], str):
                raise LocalValidation("body", "Expected kind and resourceId.")
            resource = _path_id(body["resourceId"], "resourceId", protocol)
            try:
                result = recent_views.record(body["kind"], resource,
                                             account_id=g.boxtrack_account_id, group_id=group)
            except ValueError:
                raise LocalValidation("body", "Invalid recent view.") from None
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

    if stock is not None:
        @blueprint.post("/groups/<group_id>/packing-additions/<addition_id>/undo",
                        provide_automatic_options=False)
        def undo_packing_addition(group_id, addition_id):
            return create(group_id, stock.undo_packing_addition,
                          _path_id(addition_id, "additionId", protocol), success_status=200)

        @blueprint.post("/groups/<group_id>/containers/<container_id>/placements",
                        provide_automatic_options=False)
        def packed_placement(group_id, container_id):
            return create(group_id, stock.create_packed_placement,
                          _path_id(container_id, "containerId", protocol), project=quantity_result)

        @blueprint.post("/groups/<group_id>/placements/<placement_id>/transfer",
                        provide_automatic_options=False)
        def transfer_placement(group_id, placement_id):
            return move(group_id, placement_id, "placementId", stock.transfer_placement, project=transfer_result)

        @blueprint.post("/groups/<group_id>/placements/<placement_id>/consume",
                        provide_automatic_options=False)
        def consume_placement(group_id, placement_id):
            return move(group_id, placement_id, "placementId", stock.consume_placement, project=quantity_result)

    if updates is not None:
        @blueprint.post("/groups/<group_id>/containers/<container_id>/relocate",
                        provide_automatic_options=False)
        def relocate_container(group_id, container_id):
            return move(group_id, container_id, "containerId", updates.relocate_container)

        @blueprint.post("/groups/<group_id>/containers/<container_id>/confirmation",
                        provide_automatic_options=False)
        def confirm_container(group_id, container_id):
            return move(group_id, container_id, "containerId", updates.confirm_container_location,
                        project=confirmation_result)

        def update(group_id, resource_id, field, operation, *, project=lambda result: result):
            scope = {"account_id": g.boxtrack_account_id,
                     "group_id": _path_id(group_id, "groupId", protocol)}
            resource_id = _path_id(resource_id, field, protocol)
            if request.args:
                raise LocalValidation("query", "Unsupported query parameter.")
            if "Idempotency-Key" in request.headers:
                raise LocalValidation("Idempotency-Key", "Not supported on metadata edits.")
            version = _expected_version()
            payload = _body()
            try:
                result = operation(resource_id, payload, **scope, expected_version=version)
            except (InventoryPreconditionRequired, InventoryVersionMismatch):
                raise
            except StockConflict:
                if canonical_quantities:
                    raise
                raise LocalValidation("body", "Invalid metadata update.") from None
            except ValueError:
                raise LocalValidation("body", "Invalid metadata update.") from None
            return jsonify(protocol.detail_body(project(result), g.boxtrack_request_id))

        def update_image(group_id, resource_id, field, operation):
            # Flask 3.0 has only the global request body limit. Read this
            # authenticated endpoint's bounded WSGI stream explicitly; leave
            # all other endpoints at the original 4096-byte limit.
            from werkzeug.wsgi import get_input_stream
            limit = 1_400_000
            if request.content_length is None or request.content_length > limit:
                raise RequestEntityTooLarge()
            if request.mimetype != "application/json":
                raise LocalValidation("body", "JSON object required.")
            if request.args or "Idempotency-Key" in request.headers:
                raise LocalValidation("request", "Unsupported query or header.")
            scope = {"account_id": g.boxtrack_account_id,
                     "group_id": _path_id(group_id, "groupId", protocol)}
            resource = _path_id(resource_id, field, protocol)
            version = _expected_version()
            try:
                raw = get_input_stream(request.environ, max_content_length=limit).read(limit + 1)
                if len(raw) > limit:
                    raise RequestEntityTooLarge()
                payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                                     parse_constant=_reject_constant)
                result = operation(resource, payload, **scope, expected_version=version)
            except (InventoryPreconditionRequired, InventoryVersionMismatch):
                raise
            except (ValueError, UnicodeError, RecursionError):
                raise LocalValidation("body", "Invalid custom image.") from None
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        if shared_media is not None:
            @blueprint.patch("/groups/<group_id>/media-links/<kind>/<resource_id>", provide_automatic_options=False)
            def change_media(group_id, kind, resource_id):
                if kind not in ("item", "location", "box"):
                    raise LocalValidation("kind", "Invalid media resource kind.")
                return update_image(group_id, resource_id, "resourceId",
                    lambda resource, payload, **scope: shared_media.change(kind, resource, payload, **scope))

        @blueprint.patch("/groups/<group_id>/locations/<location_id>/custom-image", provide_automatic_options=False)
        def set_custom_location_image(group_id, location_id):
            return update_image(group_id, location_id, "locationId", updates.set_custom_location_image)

        @blueprint.patch("/groups/<group_id>/catalogue-items/<item_id>/photos/<slot>", provide_automatic_options=False)
        def set_item_photo(group_id, item_id, slot):
            if slot not in ("1", "2", "3", "4"):
                raise LocalValidation("slot", "Expected photo slot 1 through 4.")
            return update_image(group_id, item_id, "itemId",
                                lambda resource, payload, **scope: updates.set_item_photo(resource, int(slot), payload, **scope))

        @blueprint.patch("/groups/<group_id>/locations/<location_id>/gallery", provide_automatic_options=False)
        def set_location_gallery(group_id, location_id):
            return update(group_id, location_id, "locationId", updates.set_location_gallery)

        @blueprint.patch("/groups/<group_id>/warranty-policies/<policy_id>", provide_automatic_options=False)
        def update_warranty_policy(group_id, policy_id):
            return update(group_id, policy_id, "policyId", updates.update_warranty_policy)

        @blueprint.patch("/groups/<group_id>/locations/<location_id>", provide_automatic_options=False)
        def update_location(group_id, location_id):
            return update(group_id, location_id, "locationId", updates.update_location)

        @blueprint.patch("/groups/<group_id>/placements/<placement_id>/warranty-policy", provide_automatic_options=False)
        def set_purchase_warranty(group_id, placement_id):
            def set_selection(resource_id, payload, **kwargs):
                if set(payload) != {"policy"}:
                    raise ValueError("Explicit policy selection or null required")
                selection = payload["policy"]
                if selection is not None and (not isinstance(selection, dict)
                        or type(selection.get("policyVersion")) is not int):
                    raise ValueError("Policy version required")
                return updates.set_purchase_warranty(resource_id, selection, **kwargs)
            return update(group_id, placement_id, "placementId", set_selection)

        @blueprint.patch("/groups/<group_id>/placements/<placement_id>/stock-details", provide_automatic_options=False)
        def update_stock_details(group_id, placement_id):
            return update(group_id, placement_id, "placementId", updates.update_stock_details, project=quantity_result)

        @blueprint.patch("/groups/<group_id>/placements/<placement_id>/purchase", provide_automatic_options=False)
        def set_asset_purchase(group_id, placement_id):
            return update(group_id, placement_id, "placementId", updates.set_asset_purchase)

        @blueprint.patch("/groups/<group_id>/placements/<placement_id>/asset", provide_automatic_options=False)
        def set_placement_asset(group_id, placement_id):
            return update(group_id, placement_id, "placementId", updates.set_placement_asset, project=quantity_result)

        @blueprint.patch("/groups/<group_id>/catalogue-items/<item_id>/text", provide_automatic_options=False)
        def update_item_text(group_id, item_id):
            return update(group_id, item_id, "itemId", updates.update_item_text)

        @blueprint.patch("/groups/<group_id>/catalogue-items/<item_id>", provide_automatic_options=False)
        def update_catalogue_item(group_id, item_id):
            return update(group_id, item_id, "itemId", updates.update_catalogue_item)

        @blueprint.patch("/groups/<group_id>/containers/<container_id>", provide_automatic_options=False)
        def update_container(group_id, container_id):
            return update(group_id, container_id, "containerId", updates.update_container_details)

    return blueprint
