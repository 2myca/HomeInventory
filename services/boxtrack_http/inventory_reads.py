"""Flask read blueprint using the official GroundCore response utilities.

Only deployment composition code may supply the authenticator and service.
No defaults, test credentials, local-auth switch or token verification live
here. Until GroundCore #144 is resolved, this blueprint is test-only and is
not imported or registered by either deployed Flask app.
"""
from collections.abc import Callable
from uuid import RFC_4122, UUID, uuid4

from flask import Blueprint, Request, current_app, g, jsonify, request
from groundcore.envelope import PROBLEM_JSON, PageRequest, envelope, error_body, paged
from groundcore.errors import ApiError, ErrorCode
from werkzeug.exceptions import HTTPException, MethodNotAllowed

from services.boxtrack_application.inventory_reads import (
    InventoryAccessUnavailable, InventoryNotFound, InventoryReadService,
)

PREFIX = "/api/boxtrack/v1"
Authenticate = Callable[[Request], UUID]


class _RequestValidation(ApiError):
    """Validation generated locally from a fixed parameter name/message."""


def _validation(field: str, message: str) -> ApiError:
    return _RequestValidation(ErrorCode.VALIDATION_FAILED, message, field)


def _is_uuidv7(value) -> bool:
    return isinstance(value, UUID) and value.version == 7 and value.variant == RFC_4122


def _path_id(value: str, field: str) -> UUID:
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError):
        raise _validation(field, f"{field} must be a UUIDv7.") from None
    if not _is_uuidv7(parsed) or str(parsed) != value.lower():
        raise _validation(field, f"{field} must be a UUIDv7.")
    return parsed


def _query(*, paging: bool, search: bool = False, optional_search: bool = False) -> tuple[PageRequest | None, str | None]:
    allowed = ({"page", "pageSize"} if paging else set()) | ({"q"} if search or optional_search else set())
    # Reject ambiguity and undeclared parameters, particularly household overrides.
    # Do not reflect arbitrary client-provided keys in error responses.
    if set(request.args) - allowed:
        raise _validation("query", "Unsupported query parameter.")
    for key in allowed:
        if len(request.args.getlist(key)) > 1:
            raise _validation(key, "Query parameter must occur only once.")
    if paging:
        # Guard the package parser against empty and non-ASCII digit input.
        for key in ("page", "pageSize"):
            value = request.args.get(key)
            if value is not None and (not value or not value.isascii() or not value.isdecimal()
                                      or len(value) > 100):
                raise _validation(key, "Expected a positive whole number.")
        try:
            page = PageRequest.from_query(request.args)
        except ApiError as error:
            detail = error.errors[0]
            raise _validation(detail.field, detail.message) from None
    else:
        page = None
    query = request.args.get("q") if search or optional_search else None
    if (search and query is None) or (query is not None and (not query.strip() or len(query) > 200)):
        raise _validation("q", "Search query must contain 1 to 200 characters.")
    return page, query


def create_inventory_read_blueprint(
    service: InventoryReadService, *, authenticate: Authenticate,
) -> Blueprint:
    """Construct the shared read transport with an explicitly supplied auth boundary.

    authenticate must verify the request and return an authenticated account
    UUIDv7 or raise an official ApiError. The service independently checks live
    household access. Neither a route ID nor a header is a principal.
    """
    if not callable(authenticate):
        raise TypeError("A trusted authenticator is required")
    if not isinstance(service, InventoryReadService):
        raise TypeError("An inventory read service is required")

    blueprint = Blueprint("boxtrack_inventory_reads", __name__, url_prefix=PREFIX)

    @blueprint.before_request
    def establish_request():
        # A generated local correlation ID; gateway propagation is an explicit
        # future deployment concern, never trust a client-supplied ID here.
        g.boxtrack_request_id = str(uuid4())
        if request.method != "GET":
            raise MethodNotAllowed(valid_methods=["GET"])
        principal = authenticate(request)
        if not _is_uuidv7(principal):
            raise ApiError(ErrorCode.UNAUTHORIZED, "Authentication required.")
        g.boxtrack_account_id = principal

    @blueprint.after_request
    def prevent_caching(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-Id"] = g.boxtrack_request_id
        return response

    @blueprint.errorhandler(ApiError)
    def platform_error(error):
        # Never forward arbitrary dependency messages or paths. Local
        # validation errors carry only fixed messages and known field names.
        if error.code == ErrorCode.VALIDATION_FAILED:
            if not isinstance(error, _RequestValidation):
                error = ApiError(error.code, "Invalid request.")
        else:
            messages = {
                ErrorCode.UNAUTHORIZED: "Authentication required.",
                ErrorCode.TOKEN_EXPIRED: "Authentication expired.",
                ErrorCode.MFA_REQUIRED: "MFA enrolment required.",
                ErrorCode.NOT_FOUND: "Inventory not found.",
                ErrorCode.SERVICE_UNAVAILABLE: "Inventory access is temporarily unavailable.",
                ErrorCode.FORBIDDEN: "Access denied.",
                ErrorCode.RATE_LIMITED: "Too many requests.",
                ErrorCode.INTERNAL: "An internal error occurred.",
            }
            error = ApiError(error.code, messages.get(error.code, "Request could not be completed."))
        response = jsonify(error_body(error, g.boxtrack_request_id))
        response.status_code = error.status
        response.content_type = PROBLEM_JSON
        if error.status in (429, 503):
            response.headers["Retry-After"] = "5"
        return response

    @blueprint.errorhandler(InventoryNotFound)
    def not_found(_error):
        return platform_error(ApiError(ErrorCode.NOT_FOUND, "Inventory not found."))

    @blueprint.errorhandler(InventoryAccessUnavailable)
    def unavailable(_error):
        return platform_error(ApiError(ErrorCode.SERVICE_UNAVAILABLE, "Inventory access unavailable."))

    @blueprint.errorhandler(Exception)
    def unexpected(error):
        if isinstance(error, HTTPException):
            return error
        # Avoid logging raw SQL parameters, upstream response bodies or tokens.
        current_app.logger.error("Inventory read failed; requestId=%s errorType=%s",
                                 g.boxtrack_request_id, type(error).__name__)
        return platform_error(ApiError(ErrorCode.INTERNAL, "An internal error occurred."))

    def scope(group_id):
        return {"account_id": g.boxtrack_account_id, "group_id": _path_id(group_id, "groupId")}

    def list_response(result):
        return jsonify(paged(result.items, result.total_count,
                             PageRequest(result.page, result.page_size), g.boxtrack_request_id))

    def list_args(group_id):
        identity = scope(group_id)
        page, _ = _query(paging=True)
        return {**identity, "page": page.page, "page_size": page.page_size}

    @blueprint.get("/groups/<group_id>/locations", provide_automatic_options=False)
    def locations(group_id):
        return list_response(service.locations(**list_args(group_id)))

    @blueprint.get("/groups/<group_id>/containers", provide_automatic_options=False)
    def containers(group_id):
        identity = scope(group_id)
        page, query = _query(paging=True, optional_search=True)
        args = {**identity, "page": page.page, "page_size": page.page_size}
        if query is not None:
            args["query"] = query
        return list_response(service.containers(**args))

    @blueprint.get("/groups/<group_id>/containers/<container_id>", provide_automatic_options=False)
    def container(group_id, container_id):
        identity = scope(group_id)
        _query(paging=False)
        record = service.container(_path_id(container_id, "containerId"), **identity)
        return jsonify(envelope(record, g.boxtrack_request_id))

    @blueprint.get("/groups/<group_id>/containers/<container_id>/placements",
                   provide_automatic_options=False)
    def container_placements(group_id, container_id):
        return list_response(service.container_placements(
            _path_id(container_id, "containerId"), **list_args(group_id)))

    @blueprint.get("/groups/<group_id>/catalogue-items", provide_automatic_options=False)
    def catalogue_items(group_id):
        return list_response(service.catalogue_items(**list_args(group_id)))

    @blueprint.get("/groups/<group_id>/search", provide_automatic_options=False)
    def search(group_id):
        identity = scope(group_id)
        page, query = _query(paging=True, search=True)
        return list_response(service.search(query, **identity, page=page.page, page_size=page.page_size))

    return blueprint
