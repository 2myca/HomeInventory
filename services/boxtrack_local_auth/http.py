"""Isolated local HTTP sign-in contract, not mounted in HA or cloud.

This composition requires a dedicated HTTPS origin. HA ingress path,
trusted proxy configuration and direct port access are separate gates.
"""
from urllib.parse import urlsplit

from flask import Flask, jsonify, make_response, request
from werkzeug.exceptions import HTTPException

from services.boxtrack_application.inventory_reads import InventoryAccessUnavailable
from .database import require_local_auth_engine
from .identity import InvalidCredentials
from .sessions import ABSOLUTE_SECONDS, InvalidSession, LocalSessionStore, SessionLimitReached
from .throttle import LoginRateLimited, LoginThrottle

PREFIX = "/api/local-auth/v1"
COOKIE = "__Host-boxtrack-local"


def _require_origin(origin):
    if not isinstance(origin, str) or not origin.isascii():
        raise ValueError("Explicit HTTPS origin required")
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.path or parsed.query or parsed.fragment
            or origin != f"https://{parsed.netloc}" or any(c.isspace() for c in origin)
            or "\\" in origin or "%" in origin):
        raise ValueError("Explicit HTTPS origin required")
    # Reject malformed ports and noncanonical default port spelling.
    if parsed.port == 443 or parsed.netloc != parsed.netloc.lower():
        raise ValueError("Canonical HTTPS origin required")


def read_session_cookie(request):
    """Only one host session cookie is a credential; no header or query fallback."""
    values = request.cookies.getlist(COOKIE)
    return values[0] if len(values) == 1 else None


def create_local_auth_app(engine, *, origin: str, environ=None):
    """Test-only composition with no inventory routes or GroundCore imports."""
    require_local_auth_engine(engine, environ=environ)
    _require_origin(origin)
    store = LocalSessionStore(engine, environ=environ)
    throttle = LoginThrottle(engine, environ=environ)
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=4096, DEBUG=False, TESTING=False)

    def failure(status, code, message):
        return jsonify({"code": code, "message": message}), status

    def clear_cookie(response):
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="Strict")
        return response

    def token():
        # Never accept session tokens from query, JSON or Authorization.
        return read_session_cookie(request)

    def body():
        if request.mimetype != "application/json":
            return None
        result = request.get_json(silent=True)
        return result if isinstance(result, dict) else None

    def public_session(session):
        principal = session.principal
        return {"accountId": str(principal.account_id), "groupId": str(principal.group_id),
                "username": principal.username, "idleExpiresAt": session.idle_expires_at,
                "absoluteExpiresAt": session.absolute_expires_at}

    @app.before_request
    def request_boundary():
        # No ProxyFix or forwarded-header trust. A reviewed deployment must
        # establish the real external scheme/host before using this factory.
        if not request.is_secure or request.host_url.rstrip("/") != origin:
            return failure(403, "FORBIDDEN", "HTTPS origin required")
        if request.method not in ("GET", "POST", "PATCH"):
            return failure(405, "METHOD_NOT_ALLOWED", "Method not allowed")
        supplied_origin = request.headers.get("Origin")
        if supplied_origin is not None and supplied_origin != origin:
            return failure(403, "FORBIDDEN", "Origin not allowed")
        if request.method in ("POST", "PATCH"):
            # Exact origin plus a non-simple header; no CORS/preflight grant.
            # Require even on login, preventing login CSRF.
            if supplied_origin != origin or request.headers.get("X-CSRF") != "1":
                return failure(403, "FORBIDDEN", "Request protection required")
        return None

    @app.after_request
    def no_cache(response):
        # Private unless the response itself is marked as a public build file.
        # Only apply_asset_policy in boxtrack_local_api/web_policy.py marks one.
        if not getattr(response, "public_build_file", False):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.errorhandler(InvalidCredentials)
    def invalid_credentials(_error):
        return failure(401, "UNAUTHORIZED", "Invalid username or password")

    @app.errorhandler(InvalidSession)
    def invalid_session(_error):
        return clear_cookie(make_response(*failure(401, "UNAUTHORIZED", "Sign in required")))

    @app.errorhandler(LoginRateLimited)
    def rate_limited(error):
        response = make_response(*failure(429, "RATE_LIMITED", "Try again later"))
        response.headers["Retry-After"] = str(error.retry_after)
        return response

    @app.errorhandler(SessionLimitReached)
    def session_limit(_error):
        return failure(409, "CONFLICT", "Local session limit reached")

    @app.errorhandler(InventoryAccessUnavailable)
    def unavailable(_error):
        # In particular do not clear a still-live cookie on failed logout.
        return failure(503, "SERVICE_UNAVAILABLE", "Local authentication unavailable")

    @app.errorhandler(HTTPException)
    def http_error(error):
        return failure(error.code or 500, "HTTP_ERROR", "Request could not be processed")

    @app.errorhandler(Exception)
    def unexpected(error):
        app.logger.error("Local authentication failed: %s", type(error).__name__)
        return failure(500, "INTERNAL", "Request could not be processed")

    @app.post(PREFIX + "/login", provide_automatic_options=False)
    def login():
        payload = body()
        if (payload is None or set(payload) != {"username", "password"}
                or not isinstance(payload["username"], str) or not isinstance(payload["password"], str)):
            return failure(400, "VALIDATION_FAILED", "Username and password required")
        # Count all syntactically valid attempts, even unknown users and
        # correct passwords. No reset-on-success or untrusted client buckets.
        throttle.reserve()
        previous = token()
        if previous is not None:
            try:
                store.authenticate(previous)
            except InvalidSession:
                pass
            else:
                return failure(409, "CONFLICT", "Sign out before signing in again")
        issued = store.sign_in(payload["username"], payload["password"])
        response = jsonify(public_session(issued.session))
        response.set_cookie(COOKIE, issued.token, max_age=ABSOLUTE_SECONDS,
                            path="/", secure=True, httponly=True, samesite="Strict")
        return response

    @app.get(PREFIX + "/session", provide_automatic_options=False)
    def session():
        return jsonify(public_session(store.authenticate(token())))

    @app.post(PREFIX + "/logout", provide_automatic_options=False)
    def logout():
        if body() != {}:
            return failure(400, "VALIDATION_FAILED", "Empty JSON object required")
        store.sign_out(token())
        return clear_cookie(make_response("", 204))

    @app.post(PREFIX + "/logout-all", provide_automatic_options=False)
    def logout_all():
        if body() != {}:
            return failure(400, "VALIDATION_FAILED", "Empty JSON object required")
        store.sign_out_all(token())
        return clear_cookie(make_response("", 204))

    return app
