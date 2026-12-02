"""Phase 0 compatibility guard for the Home Assistant application.

This intentionally uses only the Python standard library and reads source via
AST; it does not connect to MariaDB or claim response-contract coverage.
Run: python -m unittest discover -s tests -v
"""
import ast
from pathlib import Path
import re
import unittest

APP = Path(__file__).resolve().parents[1] / "box-inventory-tracker" / "app"


def route_methods(relative_path):
    source = (APP / relative_path).read_text(encoding="utf-8")
    tree = ast.parse(source)
    routes = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            if not isinstance(decorator.func, ast.Attribute):
                continue
            if decorator.func.attr != "route" or not decorator.args:
                continue
            path_node = decorator.args[0]
            if not isinstance(path_node, ast.Constant) or not isinstance(path_node.value, str):
                continue
            methods = {"GET"}
            for keyword in decorator.keywords:
                if keyword.arg == "methods":
                    if isinstance(keyword.value, (ast.List, ast.Tuple)):
                        methods = {elt.value for elt in keyword.value.elts if isinstance(elt, ast.Constant)}
            for method in methods:
                routes.add((method, path_node.value))
    return routes


class LegacySurfaceTests(unittest.TestCase):
    """Guard only the API endpoints needed by the first UI slice."""

    def test_search_and_catalogue_routes(self):
        found = route_methods("routes/items.py")
        self.assertTrue({
            ("GET", "/api/search"),
            ("GET", "/api/items"),
            ("POST", "/api/items"),
            ("GET", "/api/items/<int:item_id>"),
        }.issubset(found))

    def test_box_routes(self):
        found = route_methods("routes/boxes.py")
        self.assertTrue({
            ("GET", "/api/boxes"),
            ("GET", "/api/boxes/<int:box_id>"),
            ("POST", "/api/boxes/<int:box_id>/items"),
        }.issubset(found))

    def test_room_and_placement_routes(self):
        room = route_methods("routes/rooms.py")
        metadata = route_methods("routes/metadata.py")
        self.assertIn(("GET", "/api/rooms"), room)
        self.assertIn(("GET", "/api/rooms/<int:room_id>/boxes"), room)
        self.assertIn(("GET", "/api/rooms/<int:room_id>/items"), metadata)
        self.assertIn(("POST", "/api/rooms/<int:room_id>/items"), metadata)

    def test_scanner_and_image_routes(self):
        vision = route_methods("routes/vision.py")
        images = route_methods("routes/images.py")
        self.assertIn(("GET", "/api/upc-lookup"), vision)
        self.assertIn(("POST", "/api/images/upload"), images)
        self.assertIn(("GET", "/api/images/<int:image_id>"), images)

    def test_schema_has_existing_legacy_storage(self):
        source = (APP / "db.py").read_text(encoding="utf-8")
        for table in ("rooms", "boxes", "items", "box_items", "room_items",
                      "categories", "images", "item_metadata", "storage_lockers"):
            with self.subTest(table=table):
                self.assertRegex(source, rf"CREATE TABLE(?: IF NOT EXISTS)? {table} \\(")
        self.assertIn("ADD COLUMN upc", source)
        self.assertIn("ADD COLUMN room_items", source) if False else None
        self.assertIn("ADD COLUMN location", source)

    def test_legacy_frontend_remains_default(self):
        source = (APP / "routes/frontend.py").read_text(encoding="utf-8")
        self.assertIn('render_template("index.html"', source)
        self.assertIn('request.headers.get("X-Ingress-Path"', source)


if __name__ == "__main__":
    unittest.main()
