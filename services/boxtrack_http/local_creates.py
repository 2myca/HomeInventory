"""Authenticated local creation transport. No hosted or legacy registration."""
import json
from uuid import uuid4

from flask import Blueprint, g, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from services.boxtrack_application.inventory_creates import InventoryCreateService
from services.boxtrack_application.write_validation import normalize_idempotency_key
from services.boxtrack_persistence.creation_receipts import CreationConflict
from services.boxtrack_persistence.container_numbers import NumberSequenceExhausted
from .local_protocol import LocalReadProtocol, LocalValidation
from .read_routes import PREFIX, _is_uuidv7, _path_id


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Nonfinite JSON number")


def _body():
    if request.mimetype != "application/json":
        raise LocalValidation("body", "JSON object required.")
    try:
        value = json.loads(request.get_data().decode("utf-8"),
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


def create_local_creation_routes(service: InventoryCreateService, *, authenticate, origin: str):
    if not isinstance(service, InventoryCreateService) or not callable(authenticate):
        raise TypeError("Trusted creation service and authenticator required")
    protocol = LocalReadProtocol()
    blueprint = Blueprint("boxtrack_local_creates", __name__, url_prefix=PREFIX)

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

    def create(group_id, operation):
        scope = {"account_id": g.boxtrack_account_id,
                 "group_id": _path_id(group_id, "groupId", protocol)}
        if request.args:
            raise LocalValidation("query", "Unsupported query parameter.")
        if "If-Match" in request.headers:
            raise LocalValidation("If-Match", "Not supported on creation.")
        payload, key = _body(), _key()
        try:
            result = operation(payload, **scope, idempotency_key=key)
        except (CreationConflict, NumberSequenceExhausted):
            raise
        except ValueError:
            # Domain validation messages can contain user input; do not reflect them.
            raise LocalValidation("body", "Invalid creation request.") from None
        return jsonify(protocol.detail_body(result, g.boxtrack_request_id)), 201

    @blueprint.post("/groups/<group_id>/locations", provide_automatic_options=False)
    def location(group_id):
        return create(group_id, service.create_location)

    @blueprint.post("/groups/<group_id>/catalogue-items", provide_automatic_options=False)
    def catalogue_item(group_id):
        return create(group_id, service.create_catalogue_item)

    @blueprint.post("/groups/<group_id>/containers", provide_automatic_options=False)
    def container(group_id):
        return create(group_id, service.create_container)

    return blueprint
