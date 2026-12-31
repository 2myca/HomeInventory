"""Local inventory wire contract; no dependency on a platform package."""
from dataclasses import dataclass
from http import HTTPStatus

from flask import current_app, g, jsonify
from werkzeug.exceptions import HTTPException

from services.boxtrack_application.inventory_reads import InventoryAccessUnavailable, InventoryNotFound
from services.boxtrack_local_auth.sessions import InvalidSession
from services.boxtrack_application.write_validation import InventoryWriteForbidden
from services.boxtrack_application.inventory_updates import (
    InventoryPreconditionRequired, InventoryVersionMismatch, ContainerRelocationConflict,
)
from services.boxtrack_application.stock_transfers import StockConflict
from services.boxtrack_application.packing_states import PackingSessionConflict
from services.boxtrack_application.settings import SettingLocked
from services.boxtrack_application.type_detail_rules import DetailConflict
from services.boxtrack_persistence.creation_receipts import CreationConflict
from services.boxtrack_persistence.database import QuantityAdmissionUnavailable, QuantityContractRequired
from services.boxtrack_persistence.container_numbers import NumberSequenceExhausted
from sqlalchemy.exc import DBAPIError, TimeoutError


@dataclass(frozen=True)
class LocalPage:
    page: int
    page_size: int


class LocalValidation(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


class LocalReadProtocol:
    validation = staticmethod(LocalValidation)

    @staticmethod
    def unauthorized():
        return InvalidSession("Sign in required")

    @staticmethod
    def parse_page(query):
        # Shared route guards have already checked lexical form and length.
        page, size = int(query.get("page", "1")), int(query.get("pageSize", "50"))
        if page < 1:
            raise LocalValidation("page", "page must be 1 or more.")
        if not 1 <= size <= 200:
            raise LocalValidation("pageSize", "pageSize must be between 1 and 200.")
        return LocalPage(page, size)

    @staticmethod
    def detail_body(record, request_id):
        return {"data": record, "meta": {"requestId": request_id}}

    @staticmethod
    def page_body(result, request_id):
        return {"data": list(result.items), "meta": {
            "requestId": request_id, "page": result.page,
            "pageSize": result.page_size, "totalCount": result.total_count,
        }}

    @staticmethod
    def problem(status, code, message, field=None):
        error = {"code": code, "message": message}
        if field is not None:
            error["field"] = field
        response = jsonify({"type": "about:blank", "title": HTTPStatus(status).phrase,
                            "status": status, "detail": message, "code": code,
                            "errors": [error], "requestId": g.boxtrack_request_id})
        response.status_code = status
        response.content_type = "application/problem+json"
        if status == 503:
            response.headers["Retry-After"] = "5"
        return response

    def install_errors(self, blueprint):
        problem = self.problem

        @blueprint.errorhandler(LocalValidation)
        def validation(error):
            return problem(400, "VALIDATION_FAILED", str(error), error.field)

        @blueprint.errorhandler(InvalidSession)
        def unauthorized(_error):
            return problem(401, "UNAUTHORIZED", "Authentication required.")

        @blueprint.errorhandler(InventoryPreconditionRequired)
        def precondition(_error):
            return problem(428, "PRECONDITION_REQUIRED", "A current resource version is required.")

        @blueprint.errorhandler(InventoryVersionMismatch)
        def stale(_error):
            return problem(412, "VERSION_MISMATCH", "Inventory version changed. Refresh and reconcile.")

        @blueprint.errorhandler(OverflowError)
        def exhausted(_error):
            return problem(409, "CONFLICT", "Inventory version range exhausted.")

        @blueprint.errorhandler(InventoryWriteForbidden)
        def forbidden(_error):
            return problem(403, "FORBIDDEN", "Access denied.")

        @blueprint.errorhandler(CreationConflict)
        @blueprint.errorhandler(NumberSequenceExhausted)
        def conflict(_error):
            return problem(409, "CONFLICT", "Creation conflicts with current inventory state.")

        @blueprint.errorhandler(StockConflict)
        @blueprint.errorhandler(ContainerRelocationConflict)
        def movement_conflict(_error):
            return problem(409, "CONFLICT", "Movement conflicts with current inventory state.")

        @blueprint.errorhandler(PackingSessionConflict)
        def packing_session_conflict(error):
            # Same status, code and detail as other movement conflicts, plus
            # an additive machine-readable reason (#215). The legacy one-box
            # continuation endpoint never raises this subclass.
            body = problem(409, "CONFLICT", "Movement conflicts with current inventory state.").get_json()
            response = jsonify({**body, "reason": error.reason})
            response.status_code = 409
            response.content_type = "application/problem+json"
            return response

        @blueprint.errorhandler(DetailConflict)
        def detail_conflict(error):
            # The message is one of the class's fixed texts, never input (#178).
            body = problem(409, "CONFLICT", str(error) + ".").get_json()
            response = jsonify({**body, "reason": error.reason})
            response.status_code = 409
            response.content_type = "application/problem+json"
            return response

        @blueprint.errorhandler(SettingLocked)
        def setting_locked(_error):
            body = problem(409, "CONFLICT", "The setting is locked at a higher level.").get_json()
            response = jsonify({**body, "reason": "setting_locked"})
            response.status_code = 409
            response.content_type = "application/problem+json"
            return response

        @blueprint.errorhandler(InventoryNotFound)
        def not_found(_error):
            return problem(404, "NOT_FOUND", "Inventory not found.")

        @blueprint.errorhandler(QuantityContractRequired)
        def upgrade_required(_error):
            return problem(503, "SERVICE_UNAVAILABLE", "Inventory client upgrade required. Reload before continuing.")

        @blueprint.errorhandler(QuantityAdmissionUnavailable)
        @blueprint.errorhandler(InventoryAccessUnavailable)
        @blueprint.errorhandler(DBAPIError)
        @blueprint.errorhandler(TimeoutError)
        def unavailable(_error):
            return problem(503, "SERVICE_UNAVAILABLE", "Inventory access is temporarily unavailable.")

        @blueprint.errorhandler(Exception)
        def unexpected(error):
            if isinstance(error, HTTPException):
                return error
            current_app.logger.error("Local inventory request failed; requestId=%s errorType=%s",
                                     g.boxtrack_request_id, type(error).__name__)
            return problem(500, "INTERNAL", "An internal error occurred.")
