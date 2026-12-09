"""Hosted response adapter; official GroundCore helpers remain unchanged."""

from flask import Blueprint, current_app, g, jsonify
from groundcore.envelope import PROBLEM_JSON, PageRequest, envelope, error_body, paged
from groundcore.errors import ApiError, ErrorCode
from werkzeug.exceptions import HTTPException

from services.boxtrack_application.inventory_reads import (
    InventoryAccessUnavailable, InventoryNotFound, InventoryReadService,
)

from .read_routes import PREFIX, Authenticate, create_read_routes
from services.boxtrack_persistence.database import QuantityAdmissionUnavailable


class _RequestValidation(ApiError):
    """Validation generated locally from a fixed parameter name/message."""


def _validation(field: str, message: str) -> ApiError:
    return _RequestValidation(ErrorCode.VALIDATION_FAILED, message, field)



class GroundCoreReadProtocol:
    validation = staticmethod(_validation)

    @staticmethod
    def unauthorized():
        return ApiError(ErrorCode.UNAUTHORIZED, "Authentication required.")

    @staticmethod
    def parse_page(query):
        try:
            return PageRequest.from_query(query)
        except ApiError as error:
            detail = error.errors[0]
            raise _validation(detail.field, detail.message) from None

    @staticmethod
    def page_body(result, request_id):
        return paged(result.items, result.total_count,
                     PageRequest(result.page, result.page_size), request_id)

    detail_body = staticmethod(envelope)

    @staticmethod
    def install_errors(blueprint):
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

        @blueprint.errorhandler(QuantityAdmissionUnavailable)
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



def create_inventory_read_blueprint(service: InventoryReadService, *, authenticate: Authenticate) -> Blueprint:
    return create_read_routes(service, authenticate=authenticate, protocol=GroundCoreReadProtocol())
