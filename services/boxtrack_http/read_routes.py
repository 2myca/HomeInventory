"""Deployment-neutral inventory routes; response protocol is explicit."""
from collections.abc import Callable
import hashlib
import json
from datetime import date
import re
from uuid import RFC_4122, UUID, uuid4

from flask import Blueprint, Request, current_app, g, jsonify, request
from werkzeug.exceptions import MethodNotAllowed

from services.boxtrack_application.inventory_reads import (
    InventoryReadService,
)
from services.boxtrack_application.store_names import DEFAULT_STORES, MAX_QUERY, MAX_STORES

PREFIX = "/api/boxtrack/v1"
V2_PREFIX = "/api/boxtrack/v2"
Authenticate = Callable[[Request], UUID]


def _is_uuidv7(value) -> bool:
    return isinstance(value, UUID) and value.version == 7 and value.variant == RFC_4122


def _path_id(value: str, field: str, protocol) -> UUID:
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        raise protocol.validation(field, f"{field} must be a UUIDv7.") from None
    if not _is_uuidv7(parsed) or str(parsed) != value.lower():
        raise protocol.validation(field, f"{field} must be a UUIDv7.")
    return parsed


def _query(protocol, *, paging: bool, search: bool = False, optional_search: bool = False, extra=()):
    allowed = ({"page", "pageSize"} if paging else set()) | ({"q"} if search or optional_search else set()) | set(extra)
    # Reject ambiguity and undeclared parameters, particularly household overrides.
    # Do not reflect arbitrary client-provided keys in error responses.
    if set(request.args) - allowed:
        raise protocol.validation("query", "Unsupported query parameter.")
    for key in allowed:
        if len(request.args.getlist(key)) > 1:
            raise protocol.validation(key, "Query parameter must occur only once.")
    if paging:
        # Guard the package parser against empty and non-ASCII digit input.
        for key in ("page", "pageSize"):
            value = request.args.get(key)
            if value is not None and (not value or not value.isascii() or not value.isdecimal()
                                      or len(value) > 100):
                raise protocol.validation(key, "Expected a positive whole number.")
        page = protocol.parse_page(request.args)
    else:
        page = None
    query = request.args.get("q") if search or optional_search else None
    if (search and query is None) or (query is not None and (not query.strip() or len(query) > 200)):
        raise protocol.validation("q", "Search query must contain 1 to 200 characters.")
    return page, query


def create_read_routes(service: InventoryReadService, *, authenticate: Authenticate,
                       protocol, local_confirmation: bool = False, local_labels: bool = False,
                       local_location_contents: bool = False, recent_views=None, local_box_activity: bool = False, workspace_preferences=None, packing_continuation=None, local_room_gallery: bool = False, local_item_information: bool = False, shared_media=None, local_warranty_policies: bool = False, production_recipes=None, production_events=None, canonical_quantities=False, packing_session=None, household_settings=None, barcode_lookup=None, settings=None, local_store_names: bool = False) -> Blueprint:
    """Construct the shared read transport with an explicitly supplied auth boundary.

    authenticate must verify the request and return an authenticated account
    UUIDv7 or raise the deployment protocol's authentication error. The service independently checks live
    household access. Neither a route ID nor a header is a principal.
    """
    if not callable(authenticate):
        raise TypeError("A trusted authenticator is required")
    if not isinstance(service, InventoryReadService):
        raise TypeError("An inventory read service is required")

    if type(canonical_quantities) is not bool:
        raise TypeError("Explicit inventory contract required")
    # Only the isolated local composition opts into the candidate version.
    # Hosted and existing callers keep the original v1 defaults.
    blueprint = Blueprint("boxtrack_inventory_reads_v2" if canonical_quantities else "boxtrack_inventory_reads",
                          __name__, url_prefix=V2_PREFIX if canonical_quantities else PREFIX)

    @blueprint.before_request
    def establish_request():
        # A generated local correlation ID; gateway propagation is an explicit
        # future deployment concern, never trust a client-supplied ID here.
        g.boxtrack_request_id = str(uuid4())
        if request.method != "GET":
            raise MethodNotAllowed(valid_methods=["GET"])
        principal = authenticate(request)
        if not _is_uuidv7(principal):
            raise protocol.unauthorized()
        g.boxtrack_account_id = principal

    @blueprint.after_request
    def prevent_caching(response):
        response.headers["Cache-Control"] = "no-store"
        if hasattr(g, "boxtrack_request_id"):
            response.headers["X-Request-Id"] = g.boxtrack_request_id
        return response

    protocol.install_errors(blueprint)

    def scope(group_id):
        return {"account_id": g.boxtrack_account_id, "group_id": _path_id(group_id, "groupId", protocol)}

    def list_response(result):
        return jsonify(protocol.page_body(result, g.boxtrack_request_id))

    def list_args(group_id):
        identity = scope(group_id)
        page, _ = _query(protocol, paging=True)
        return {**identity, "page": page.page, "page_size": page.page_size}

    if production_recipes is not None:
        @blueprint.get("/groups/<group_id>/production-recipes", provide_automatic_options=False)
        def list_production_recipes(group_id):
            page, query = _query(protocol, paging=True, optional_search=True)
            return list_response(production_recipes.list(**scope(group_id), page=page.page,
                page_size=page.page_size, query=query))

        @blueprint.get("/groups/<group_id>/production-recipes/<recipe_id>", provide_automatic_options=False)
        def get_production_recipe(group_id, recipe_id):
            _query(protocol, paging=False)
            record = production_recipes.get(_path_id(recipe_id, "recipeId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(record, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/production-recipes/<recipe_id>/revisions", provide_automatic_options=False)
        def list_recipe_revisions(group_id, recipe_id):
            return list_response(production_recipes.revisions(
                _path_id(recipe_id, "recipeId", protocol), **list_args(group_id)))

        @blueprint.get("/groups/<group_id>/production-recipes/<recipe_id>/revisions/<revision>", provide_automatic_options=False)
        def get_recipe_revision(group_id, recipe_id, revision):
            _query(protocol, paging=False)
            if not re.fullmatch(r"[1-9][0-9]{0,9}", revision) or int(revision) > 2147483647:
                raise protocol.validation("revision", "Expected a positive integer revision.")
            record = production_recipes.get(_path_id(recipe_id, "recipeId", protocol),
                version=int(revision), **scope(group_id))
            return jsonify(protocol.detail_body(record, g.boxtrack_request_id))

    if production_events is not None:
        @blueprint.get("/groups/<group_id>/production-events", provide_automatic_options=False)
        def list_production_events(group_id):
            return list_response(production_events.list(**list_args(group_id)))

        @blueprint.get("/groups/<group_id>/production-events/<event_id>", provide_automatic_options=False)
        def get_production_event(group_id, event_id):
            _query(protocol, paging=False)
            record = production_events.get(_path_id(event_id, "eventId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(record, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/stock-lots/<lot_id>/producer", provide_automatic_options=False)
        def get_production_producer(group_id, lot_id):
            _query(protocol, paging=False)
            record = production_events.for_output_lot(_path_id(lot_id, "lotId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(record, g.boxtrack_request_id))

    if local_warranty_policies:
        @blueprint.get("/groups/<group_id>/placements/<placement_id>/warranty-policy", provide_automatic_options=False)
        def purchase_warranty(group_id, placement_id):
            _query(protocol, paging=False)
            result = service.purchase_warranty(_path_id(placement_id, "placementId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/warranty-policies", provide_automatic_options=False)
        def warranty_policies(group_id):
            identity = scope(group_id)
            page, query = _query(protocol, paging=True, optional_search=True)
            return list_response(service.warranty_policies(**identity, page=page.page,
                page_size=page.page_size, query=query))

        @blueprint.get("/groups/<group_id>/warranty-policies/<policy_id>", provide_automatic_options=False)
        def warranty_policy(group_id, policy_id):
            identity = scope(group_id)
            _query(protocol, paging=False)
            record = service.warranty_policy(_path_id(policy_id, "policyId", protocol), **identity)
            return jsonify(protocol.detail_body(record, g.boxtrack_request_id))

    @blueprint.get("/groups/<group_id>/locations", provide_automatic_options=False)
    def locations(group_id):
        if local_item_information:
            identity = scope(group_id)
            page, query = _query(protocol, paging=True, optional_search=True)
            return list_response(service.locations(**identity, page=page.page,
                page_size=page.page_size, query=query))
        return list_response(service.locations(**list_args(group_id)))

    @blueprint.get("/groups/<group_id>/containers", provide_automatic_options=False)
    def containers(group_id):
        identity = scope(group_id)
        page, query = _query(protocol, paging=True, optional_search=True)
        args = {**identity, "page": page.page, "page_size": page.page_size}
        if query is not None:
            args["query"] = query
        return list_response(service.containers(**args))

    @blueprint.get("/groups/<group_id>/containers/<container_id>", provide_automatic_options=False)
    def container(group_id, container_id):
        identity = scope(group_id)
        _query(protocol, paging=False)
        record = service.container(_path_id(container_id, "containerId", protocol), **identity)
        return jsonify(protocol.detail_body(record, g.boxtrack_request_id))

    @blueprint.get("/groups/<group_id>/containers/<container_id>/placements",
                   provide_automatic_options=False)
    def container_placements(group_id, container_id):
        return list_response(service.container_placements(
            _path_id(container_id, "containerId", protocol), **list_args(group_id)))

    @blueprint.get("/groups/<group_id>/catalogue-items", provide_automatic_options=False)
    def catalogue_items(group_id):
        # Only the local draft.17 contract enables catalogue filtering.
        if local_item_information:
            identity = scope(group_id)
            page, query = _query(protocol, paging=True, optional_search=True)
            return list_response(service.catalogue_items(**identity, page=page.page,
                page_size=page.page_size, query=query))
        return list_response(service.catalogue_items(**list_args(group_id)))

    if local_item_information:
        @blueprint.get("/groups/<group_id>/catalogue-items/by-barcode", provide_automatic_options=False)
        def catalogue_by_barcode(group_id):
            identity = scope(group_id)
            page, code = _query(protocol, paging=True, search=True)
            if not 1 <= len(code) <= 64 or not code.isascii() or not code.isdecimal():
                raise protocol.validation("q", "Barcode must be 1 to 64 ASCII digits.")
            return list_response(service.catalogue_by_barcode(code, **identity,
                page=page.page, page_size=page.page_size))

        @blueprint.get("/groups/<group_id>/stock", provide_automatic_options=False)
        def stock_view(group_id):
            identity = scope(group_id)
            page, query = _query(protocol, paging=True, optional_search=True,
                extra=("purpose", "expiresBy", "expiry", "barcode", "containerId", "itemId"))
            purpose = request.args.get("purpose")
            expiry = request.args.get("expiry")
            cutoff = request.args.get("expiresBy")
            barcode = request.args.get("barcode")
            if purpose not in (None, "household", "sale", "unassigned"):
                raise protocol.validation("purpose", "Invalid purpose filter.")
            if expiry not in (None, "unknown") or (expiry is not None and cutoff is not None):
                raise protocol.validation("expiry", "Choose unknown expiry or a date cutoff.")
            if cutoff is not None:
                try:
                    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", cutoff):
                        raise ValueError()
                    cutoff = date.fromisoformat(cutoff)
                    if cutoff.year < 1000:
                        raise ValueError()
                except ValueError:
                    raise protocol.validation("expiresBy", "Enter a valid calendar date.") from None
            if barcode is not None and not re.fullmatch(r"[0-9]{1,64}", barcode):
                raise protocol.validation("barcode", "Barcode must be 1 to 64 ASCII digits.")
            ids = {field: _path_id(request.args[field], field, protocol) if field in request.args else None
                   for field in ("containerId", "itemId")}
            return list_response(service.stock_view(**identity, page=page.page, page_size=page.page_size,
                purpose=purpose, expires_by=cutoff, unknown_expiry=expiry == "unknown", query=query,
                barcode=barcode, container_id=ids["containerId"], item_id=ids["itemId"]))

        @blueprint.get("/groups/<group_id>/stock/by-barcode", provide_automatic_options=False)
        def stock_by_barcode(group_id):
            identity = scope(group_id)
            page, code = _query(protocol, paging=True, search=True)
            if not 1 <= len(code) <= 64 or not code.isascii() or not code.isdecimal():
                raise protocol.validation("q", "Barcode must be 1 to 64 ASCII digits.")
            return list_response(service.stock_by_barcode(code, **identity,
                page=page.page, page_size=page.page_size))

        @blueprint.get("/groups/<group_id>/containers/<container_id>/stock", provide_automatic_options=False)
        def container_stock(group_id, container_id):
            result = service.container_stock(_path_id(container_id, "containerId", protocol), **list_args(group_id))
            return with_etag({"data": list(result.items), "page": result.page, "pageSize": result.page_size,
                              "totalCount": result.total_count}, lambda: list_response(result))

    @blueprint.get("/groups/<group_id>/search", provide_automatic_options=False)
    def search(group_id):
        identity = scope(group_id)
        page, query = _query(protocol, paging=True, search=True)
        return list_response(service.search(query, **identity, page=page.page, page_size=page.page_size))

    # The hosted contract intentionally retains its original six routes.
    # Only the explicit local composition opts into this minimized view.
    if local_confirmation:
        from .confirmation import confirmation_summary

        @blueprint.get("/groups/<group_id>/containers/<container_id>/confirmation",
                       provide_automatic_options=False)
        def container_confirmation(group_id, container_id):
            identity = scope(group_id)
            _query(protocol, paging=False)
            event = service.container_confirmation(
                _path_id(container_id, "containerId", protocol), **identity)
            return jsonify(protocol.detail_body(
                {"confirmation": confirmation_summary(event)}, g.boxtrack_request_id))

    if local_box_activity:
        @blueprint.get("/groups/<group_id>/containers/<container_id>/activity",
                       provide_automatic_options=False)
        def container_activity(group_id, container_id):
            return list_response(service.container_activity(
                _path_id(container_id, "containerId", protocol), **list_args(group_id)))

    if shared_media is not None:
        @blueprint.get("/groups/<group_id>/find-artwork", provide_automatic_options=False)
        def find_artwork(group_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(shared_media.find_artwork(**scope(group_id)), g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/media", provide_automatic_options=False)
        def media_library(group_id):
            page, query = _query(protocol, paging=True, optional_search=True)
            return list_response(shared_media.list(**scope(group_id), page=page.page, page_size=page.page_size, query=query))

        @blueprint.get("/groups/<group_id>/media/<media_id>", provide_automatic_options=False)
        def media_image(group_id, media_id):
            _query(protocol, paging=False)
            result = shared_media.image(_path_id(media_id, "mediaId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/media-links/<kind>/<resource_id>", provide_automatic_options=False)
        def media_gallery(group_id, kind, resource_id):
            if kind not in ("item", "location", "box"):
                raise protocol.validation("kind", "Invalid media resource kind.")
            version, result = shared_media.gallery(kind, _path_id(resource_id, "resourceId", protocol),
                                                    **list_args(group_id))
            response = protocol.page_body(result, g.boxtrack_request_id)
            response["data"] = {"version": version, "photos": response["data"]}
            return jsonify(response)

    if local_item_information:
        @blueprint.get("/groups/<group_id>/placements/<placement_id>", provide_automatic_options=False)
        def placement_information(group_id, placement_id):
            _query(protocol, paging=False)
            result = service.placement_information(_path_id(placement_id, "placementId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/placements/<placement_id>/stock-details", provide_automatic_options=False)
        def stock_details(group_id, placement_id):
            _query(protocol, paging=False)
            result = service.stock_details(_path_id(placement_id, "placementId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/placements/<placement_id>/purchase", provide_automatic_options=False)
        def asset_purchase(group_id, placement_id):
            _query(protocol, paging=False)
            result = service.asset_purchase(_path_id(placement_id, "placementId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/placements/<placement_id>/asset", provide_automatic_options=False)
        def placement_asset(group_id, placement_id):
            _query(protocol, paging=False)
            result = service.placement_asset(_path_id(placement_id, "placementId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/placements/<placement_id>/group-members", provide_automatic_options=False)
        def display_group_members(group_id, placement_id):
            return list_response(service.display_group_members(
                _path_id(placement_id, "placementId", protocol), **list_args(group_id)))

        @blueprint.get("/groups/<group_id>/placements/<placement_id>/group-details", provide_automatic_options=False)
        def display_group_details(group_id, placement_id):
            _query(protocol, paging=False)
            result = service.display_group_details(_path_id(placement_id, "placementId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/catalogue-items/<item_id>/details", provide_automatic_options=False)
        def item_details(group_id, item_id):
            return list_response(service.item_details(
                _path_id(item_id, "itemId", protocol), **list_args(group_id)))

        @blueprint.get("/groups/<group_id>/catalogue-items/<item_id>/barcodes", provide_automatic_options=False)
        def item_barcodes(group_id, item_id):
            _query(protocol, paging=False)
            result = service.item_barcodes(_path_id(item_id, "itemId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/catalogue-items/<item_id>/activity", provide_automatic_options=False)
        def item_activity(group_id, item_id):
            return list_response(service.item_activity(
                _path_id(item_id, "itemId", protocol), **list_args(group_id)))

        @blueprint.get("/groups/<group_id>/catalogue-items/<item_id>/photos", provide_automatic_options=False)
        def item_photos(group_id, item_id):
            _query(protocol, paging=False)
            result = service.item_photos(_path_id(item_id, "itemId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/catalogue-items/<item_id>", provide_automatic_options=False)
        def item_information(group_id, item_id):
            _query(protocol, paging=False)
            result = service.item_information(_path_id(item_id, "itemId", protocol), **scope(group_id))
            return jsonify(protocol.detail_body(result, g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/catalogue-items/<item_id>/placements", provide_automatic_options=False)
        def item_placements(group_id, item_id):
            return list_response(service.item_placements(
                _path_id(item_id, "itemId", protocol), **list_args(group_id)))

    if local_store_names:
        @blueprint.get("/groups/<group_id>/stores", provide_automatic_options=False)
        def store_names(group_id):
            identity = scope(group_id)
            _query(protocol, paging=False, extra=("q", "limit"))
            # Unlike a search, an empty q is a question too: which ones are used most.
            query, limit = request.args.get("q", ""), request.args.get("limit", str(DEFAULT_STORES))
            if len(query) > MAX_QUERY:
                raise protocol.validation("q", f"Search query must contain at most {MAX_QUERY} characters.")
            if not re.fullmatch(r"[0-9]{1,3}", limit) or not 1 <= int(limit) <= MAX_STORES:
                raise protocol.validation("limit", f"limit must be between 1 and {MAX_STORES}.")
            return jsonify(protocol.detail_body(service.store_names(**identity, query=query, limit=int(limit)),
                                                g.boxtrack_request_id))

    if local_room_gallery:
        @blueprint.get("/groups/<group_id>/locations/<location_id>/custom-image", provide_automatic_options=False)
        def custom_location_image(group_id, location_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(service.custom_location_image(
                _path_id(location_id, "locationId", protocol), **scope(group_id)), g.boxtrack_request_id))

        @blueprint.get("/groups/<group_id>/locations/<location_id>/gallery", provide_automatic_options=False)
        def location_gallery(group_id, location_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(service.location_gallery(
                _path_id(location_id, "locationId", protocol), **scope(group_id)), g.boxtrack_request_id))

    if local_location_contents:
        @blueprint.get("/groups/<group_id>/locations/<location_id>/containers",
                       provide_automatic_options=False)
        def location_containers(group_id, location_id):
            return list_response(service.location_containers(
                _path_id(location_id, "locationId", protocol), **list_args(group_id)))

    def with_etag(representation, respond):
        """Strong ETag over the exact representation, excluding the request ID,
        so frequent polling can be answered with 304 and no body (#215)."""
        encoded = json.dumps(representation, sort_keys=True, separators=(",", ":"), default=str)
        etag = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        response = (current_app.response_class(status=304) if request.if_none_match.contains_weak(etag)
                    else respond())
        response.set_etag(etag)
        return response

    if packing_session is not None:
        @blueprint.get("/groups/<group_id>/packing-session", provide_automatic_options=False)
        def get_packing_session(group_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(packing_session.get(**scope(group_id)), g.boxtrack_request_id))

        # Packing state is its own read, never part of the versioned box
        # record: it changes without the box version changing (Amendment 2).
        @blueprint.get("/groups/<group_id>/containers/<container_id>/packing-state", provide_automatic_options=False)
        def get_packing_state(group_id, container_id):
            identity = scope(group_id)
            _query(protocol, paging=False)
            record = packing_session.packing_state(_path_id(container_id, "containerId", protocol), **identity)
            return with_etag(record, lambda: jsonify(protocol.detail_body(record, g.boxtrack_request_id)))

        @blueprint.get("/groups/<group_id>/packing-states", provide_automatic_options=False)
        def get_packing_states(group_id):
            identity = scope(group_id)
            if set(request.args) - {"containerId"}:
                raise protocol.validation("query", "Unsupported query parameter.")
            values = request.args.getlist("containerId")
            if not 1 <= len(values) <= 100:
                raise protocol.validation("containerId", "Provide 1 to 100 container IDs.")
            ids = [_path_id(value, "containerId", protocol) for value in values]
            return jsonify(protocol.detail_body(packing_session.packing_states(ids, **identity),
                                                g.boxtrack_request_id))

    if packing_continuation is not None:
        @blueprint.get('/groups/<group_id>/packing-continuation/<session_id>/additions', provide_automatic_options=False)
        def packing_additions(group_id, session_id):
            return list_response(packing_continuation.additions(
                _path_id(session_id, 'sessionId', protocol), **list_args(group_id)))

        @blueprint.get("/groups/<group_id>/packing-continuation", provide_automatic_options=False)
        def get_packing_continuation(group_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(packing_continuation.get(**scope(group_id)), g.boxtrack_request_id))

    if household_settings is not None:
        @blueprint.get("/groups/<group_id>/household-settings", provide_automatic_options=False)
        def get_household_settings(group_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(household_settings.get(**scope(group_id)), g.boxtrack_request_id))

    if settings is not None:
        @blueprint.get("/groups/<group_id>/settings", provide_automatic_options=False)
        def list_settings(group_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(settings.list(**scope(group_id)), g.boxtrack_request_id))

    if barcode_lookup is not None:
        @blueprint.get("/groups/<group_id>/barcodes/<code>/lookup", provide_automatic_options=False)
        def look_up_barcode(group_id, code):
            identity = scope(group_id)
            _query(protocol, paging=False)
            if not re.fullmatch(r"[0-9]{1,64}", code):
                raise protocol.validation("code", "Barcode must be 1 to 64 ASCII digits.")
            return jsonify(protocol.detail_body(barcode_lookup.look_up(code, **identity), g.boxtrack_request_id))

    if workspace_preferences is not None:
        @blueprint.get("/groups/<group_id>/workspace-preferences", provide_automatic_options=False)
        def get_workspace_preferences(group_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(workspace_preferences.get(**scope(group_id)), g.boxtrack_request_id))

    if recent_views is not None:
        @blueprint.get("/groups/<group_id>/recent-views", provide_automatic_options=False)
        def get_recent_views(group_id):
            _query(protocol, paging=False)
            return jsonify(protocol.detail_body(recent_views.get(**scope(group_id)), g.boxtrack_request_id))

    if local_labels:
        from services.boxtrack_application.label_codes import parse_label_code

        @blueprint.get("/groups/<group_id>/labels/resolve", provide_automatic_options=False)
        def resolve_label(group_id):
            identity = scope(group_id)
            if set(request.args) != {"code"} or len(request.args.getlist("code")) != 1:
                raise protocol.validation("code", "Exactly one BoxTrack label code is required.")
            code = request.args["code"]
            try:
                parse_label_code(code)
            except ValueError:
                raise protocol.validation("code", "Invalid or unsupported BoxTrack label.") from None
            record = service.resolve_label(code, **identity)
            return jsonify(protocol.detail_body(record, g.boxtrack_request_id))

    return blueprint
