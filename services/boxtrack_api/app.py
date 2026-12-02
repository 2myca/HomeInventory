"""Development-only read API for the versioned BoxTrack inventory contract.

This reads the Step-2 domain acceptance database. It is *not* the production
service: GroundCore login, native sessions, mutable operations and durable
PostgreSQL storage are future work. Deliberately binds loopback only.
"""
import os
from pathlib import Path
import sqlite3
import sys
from uuid import UUID

from flask import Flask, g, jsonify, request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from groundcore_stub import AuthorizationUnavailable, get_development_context


def location(row):
    return {"id": row["id"], "householdId": row["household_id"],
            "name": row["name"], "parentId": row["parent_id"]}


def container(row):
    return {"id": row["id"], "householdId": row["household_id"],
            "number": row["number"], "label": row["label"],
            "description": row["description"], "locationId": row["location_id"],
            "moveStatus": row["move_status"]}


def catalogue_item(row):
    return {"id": row["id"], "householdId": row["household_id"],
            "name": row["name"], "upc": row["upc"], "category": row["category"]}


def placement(row):
    return {"id": row["id"], "householdId": row["household_id"],
            "itemId": row["item_id"], "containerId": row["container_id"],
            "locationId": row["location_id"], "locationNote": row["location_note"],
            "quantity": row["quantity"], "notes": row["notes"]}


def valid_uuid(identifier):
    try:
        return str(UUID(identifier)) == identifier.lower()
    except (ValueError, TypeError, AttributeError):
        return False


def create_app(domain_database=None):
    """Build the local/test app. No auth override and no production fallbacks."""
    app = Flask(__name__)
    db_path = domain_database or os.environ.get("BOXTRACK_DOMAIN_DB")

    @app.before_request
    def authorize():
        if not request.path.startswith("/api/v1/"):
            return jsonify({"error": "Not found"}), 404
        try:
            identity = get_development_context()
            identity.require("inventory.view")
        except AuthorizationUnavailable:
            return jsonify({"error": "Identity provider unavailable"}), 503
        except PermissionError:
            return jsonify({"error": "Permission denied"}), 403
        if not db_path or not Path(db_path).is_file():
            return jsonify({"error": "Domain store unavailable"}), 503
        g.household = identity.household_id

    def db():
        # SQLite's URI mode=ro ensures this service cannot mutate migration data.
        connection = sqlite3.connect(
            Path(db_path).resolve().as_uri() + "?mode=ro", uri=True
        )
        connection.row_factory = sqlite3.Row
        return connection

    @app.get("/api/v1/locations")
    def list_locations():
        with db() as conn:
            rows = conn.execute(
                "SELECT id,household_id,name,parent_id FROM location "
                "WHERE household_id=? ORDER BY name,id", (g.household,)
            ).fetchall()
        return jsonify([location(row) for row in rows])

    @app.get("/api/v1/containers")
    def list_containers():
        with db() as conn:
            rows = conn.execute(
                "SELECT id,household_id,number,label,description,location_id,move_status "
                "FROM container WHERE household_id=? ORDER BY number,id", (g.household,)
            ).fetchall()
        return jsonify([container(row) for row in rows])

    def one_container(conn, identifier):
        return conn.execute(
            "SELECT id,household_id,number,label,description,location_id,move_status "
            "FROM container WHERE id=? AND household_id=?", (identifier, g.household)
        ).fetchone()

    @app.get("/api/v1/containers/<identifier>")
    def get_container(identifier):
        if not valid_uuid(identifier):
            return jsonify({"error": "Not found"}), 404
        with db() as conn:
            row = one_container(conn, identifier)
        return jsonify(container(row)) if row else (jsonify({"error": "Not found"}), 404)

    @app.get("/api/v1/containers/<identifier>/placements")
    def container_placements(identifier):
        if not valid_uuid(identifier):
            return jsonify({"error": "Not found"}), 404
        with db() as conn:
            if one_container(conn, identifier) is None:
                return jsonify({"error": "Not found"}), 404
            rows = conn.execute(
                "SELECT p.id,p.household_id,p.item_id,p.container_id,p.location_id,"
                "p.location_note,p.quantity,p.notes FROM placement p "
                "JOIN catalogue_item i ON i.id=p.item_id AND i.household_id=? "
                "WHERE p.household_id=? AND p.container_id=? ORDER BY p.id",
                (g.household, g.household, identifier)
            ).fetchall()
        return jsonify([placement(row) for row in rows])

    @app.get("/api/v1/catalogue-items")
    def list_catalogue():
        with db() as conn:
            rows = conn.execute(
                "SELECT id,household_id,name,upc,category FROM catalogue_item "
                "WHERE household_id=? ORDER BY name,id", (g.household,)
            ).fetchall()
        return jsonify([catalogue_item(row) for row in rows])

    @app.get("/api/v1/search")
    def search():
        query = (request.args.get("q") or "").strip()
        if not query or len(query) > 200:
            return jsonify({"error": "q must contain 1 to 200 characters"}), 400
        # Literal search: % and _ from the user are not SQL wildcards.
        escaped = query.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        term = "%" + escaped + "%"
        with db() as conn:
            rows = conn.execute(
                """SELECT
                     i.id AS i_id, i.household_id AS i_household_id,
                     i.name AS i_name, i.upc AS i_upc, i.category AS i_category,
                     p.id AS p_id, p.household_id AS p_household_id,
                     p.item_id AS p_item_id, p.container_id AS p_container_id,
                     p.location_id AS p_location_id, p.location_note AS p_location_note,
                     p.quantity AS p_quantity, p.notes AS p_notes,
                     c.id AS c_id, c.household_id AS c_household_id,
                     c.number AS c_number, c.label AS c_label,
                     c.description AS c_description, c.location_id AS c_location_id,
                     c.move_status AS c_move_status
                   FROM placement p
                   JOIN catalogue_item i ON i.id=p.item_id AND i.household_id=p.household_id
                   LEFT JOIN container c ON c.id=p.container_id AND c.household_id=p.household_id
                   WHERE p.household_id=? AND (
                       LOWER(i.name) LIKE ? ESCAPE '\\' OR
                       LOWER(COALESCE(i.upc,'')) LIKE ? ESCAPE '\\' OR
                       LOWER(COALESCE(i.category,'')) LIKE ? ESCAPE '\\' OR
                       LOWER(COALESCE(c.label,'')) LIKE ? ESCAPE '\\' OR
                       LOWER(COALESCE(p.location_note,'')) LIKE ? ESCAPE '\\'
                   ) ORDER BY i.name,p.id LIMIT 200""",
                (g.household, term, term, term, term, term)
            ).fetchall()
        results = []
        for row in rows:
            item = {"id": row["i_id"], "householdId": row["i_household_id"],
                    "name": row["i_name"], "upc": row["i_upc"],
                    "category": row["i_category"]}
            place = {"id": row["p_id"], "householdId": row["p_household_id"],
                     "itemId": row["p_item_id"], "containerId": row["p_container_id"],
                     "locationId": row["p_location_id"],
                     "locationNote": row["p_location_note"],
                     "quantity": row["p_quantity"], "notes": row["p_notes"]}
            box = None
            if row["c_id"] is not None:
                box = {"id": row["c_id"], "householdId": row["c_household_id"],
                       "number": row["c_number"], "label": row["c_label"],
                       "description": row["c_description"],
                       "locationId": row["c_location_id"],
                       "moveStatus": row["c_move_status"]}
            results.append({"item": item, "placement": place, "container": box})
        return jsonify(results)

    return app


if __name__ == "__main__":
    # This runs with the same explicit local-only dev identity guard used on
    # every request. Never bind 0.0.0.0 or deploy the identity stub publicly.
    if os.environ.get("BOXTRACK_ENV") != "local":
        raise SystemExit("BoxTrack v1 development API is local-only")
    create_app().run(host="127.0.0.1",
                     port=int(os.environ.get("BOXTRACK_DEV_API_PORT", "5051")),
                     debug=False)
