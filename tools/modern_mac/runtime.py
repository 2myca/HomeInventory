"""Explicit synthetic-only runtime. No configurable database destinations."""
import os
from pathlib import Path
import re

from flask import jsonify, send_from_directory
from sqlalchemy import select
from sqlalchemy.engine import URL

from services.boxtrack_local_api.app import create_local_inventory_app
from services.boxtrack_local_api.web_policy import apply_asset_policy, apply_page_policy, hashed_build_files
from services.boxtrack_local_auth.administration import owner_status
from services.boxtrack_local_auth.database import make_local_auth_engine
from services.boxtrack_persistence.database import make_engine, inventory_session
from services.boxtrack_persistence.models import ContainerNumberSequence, QuantityHouseholdMode

from .fixture import GROUP, MEASURED_GROUP

ORIGIN = "https://127.0.0.1:58443"
SECRETS = Path("/run/boxtrack")
WEB = Path("/opt/boxtrack/web")


def measured_preview():
    mode = os.environ.get("BOXTRACK_MODERN_MAC")
    if mode not in ("synthetic-only", "synthetic-measured-only"):
        raise RuntimeError("Explicit synthetic Mac preview required")
    return mode == "synthetic-measured-only"


def engines():
    measured_preview()
    # Refuse generic injected database URLs rather than accidentally honoring them.
    for name in ("BOXTRACK_LOCAL_AUTH_DATABASE_URL", "BOXTRACK_INVENTORY_DATABASE_URL",
                 "DATABASE_URL", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        if name in os.environ:
            raise RuntimeError("External database configuration is not supported")
    def url(user, database, file):
        password = (SECRETS / file).read_text().strip()
        if not re.fullmatch(r"[a-f0-9]{64}", password):
            raise ValueError("Invalid synthetic database secret")
        return URL.create("mariadb+pymysql", username=user, password=password,
                          host="127.0.0.1", port=3306, database=database,
                          query={"charset": "utf8mb4", "connect_timeout": "3"})
    auth = make_local_auth_engine(url("boxtrack_local", "boxtrack_local_auth", "auth-password"))
    inventory = make_engine(url("boxtrack_inventory", "boxtrack_inventory", "inventory-password"))
    return auth, inventory


def check_ready(auth, inventory):
    measured = measured_preview()
    group = MEASURED_GROUP if measured else GROUP
    owner = owner_status(auth)
    if owner.principal.group_id != group:
        raise RuntimeError("Not the selected synthetic preview household")
    with inventory_session(inventory, authorized_group_id=group, quantity_contract=2 if measured else 1) as session:
        if session.scalar(select(ContainerNumberSequence.next_number).where(
                ContainerNumberSequence.group_id == group)) is None:
            raise RuntimeError("Synthetic inventory is not initialized")
        if measured and session.get(QuantityHouseholdMode, group) is None:
            raise RuntimeError("Measured synthetic fixture marker missing")
    return owner


def create_app():
    auth, inventory = engines()
    check_ready(auth, inventory)
    measured = measured_preview()
    page = "measured.html" if measured else "modern.html"
    if not (WEB / page).is_file():
        raise RuntimeError("Selected frontend build missing")
    hashed_files = hashed_build_files(WEB)
    app = create_local_inventory_app(auth, inventory, origin=ORIGIN, enable_candidate_v2=measured)

    # The only route that serves the app's HTML. Views are #fragments of it.
    @app.get("/", provide_automatic_options=False)
    def index():
        return apply_page_policy(send_from_directory(WEB, page, conditional=False))

    @app.get("/assets/<path:name>", provide_automatic_options=False)
    def asset(name):
        # A missing file raises 404 here, before any cache header is chosen.
        return apply_asset_policy(send_from_directory(WEB / "assets", name, conditional=False), name, hashed_files)

    @app.get("/healthz", provide_automatic_options=False)
    def health():
        try:
            check_ready(auth, inventory)
        except Exception:
            return jsonify({"status": "unavailable"}), 503
        return jsonify({"status": "ready", "mode": "synthetic-measured-mac" if measured else "synthetic-mac"})

    return app
