"""Store name suggestions (#272) without a database: comparing, counting, order, and who gets the route.

Both-engine coverage is in integration_shared_persistence.py and the HTTP
contract in integration_local_inventory_http.py.
"""
import unittest
from unittest.mock import Mock

from flask import Flask

from services.boxtrack_application.inventory_reads import InventoryReadService
from services.boxtrack_application.store_names import rank_store_names
from services.boxtrack_http.local_protocol import LocalReadProtocol
from services.boxtrack_http.read_routes import create_read_routes


def names(recorded, **options):
    return [(row["name"], row["useCount"]) for row in rank_store_names(recorded, **options)]


class StoreNameTests(unittest.TestCase):
    def test_case_and_outer_spaces_make_one_store_in_its_most_used_spelling(self):
        self.assertEqual(names([("costco", 2), ("Costco ", 2), (" Costco", 1), ("COSTCO", 1), ("Costco Gas", 1)]),
                         [("Costco", 6), ("Costco Gas", 1)])
        self.assertEqual(names([("IKEA", 1), ("ikea", 3)]), [("ikea", 4)])
        self.assertEqual(names([("ikea", 1), ("IKEA", 1)]), [("IKEA", 2)])  # a tie is always decided the same way
        self.assertEqual(names([("Straße", 1), ("STRASSE", 2), ("ÉPICERIE", 1), ("épicerie\t", 2)]), [("STRASSE", 3), ("épicerie", 3)])
        self.assertEqual(names([("Café", 1), ("Cafe", 1), ("A  B", 1), ("A B", 1)]), [("A  B", 1), ("A B", 1), ("Cafe", 1), ("Café", 1)])

    def test_blank_texts_are_no_store(self):
        self.assertEqual(names([("", 4), ("  ", 3), ("\t", 2)]), [])
        self.assertEqual(names([]), [])

    def test_most_used_first_then_alphabetical_regardless_of_case(self):
        recorded = [("walmart", 1), ("Zellers", 5), ("Best Buy", 1), ("apple", 1), ("Canadian Tire", 2)]
        expected = [("Zellers", 5), ("Canadian Tire", 2), ("apple", 1), ("Best Buy", 1), ("walmart", 1)]
        self.assertEqual(names(recorded), expected)
        self.assertEqual(names(reversed(recorded)), expected)

    def test_query_matches_anywhere_and_literally(self):
        recorded = [("Home Depot", 3), ("The Depot", 2), ("100% Wool", 1), ("a_b", 1), ("acb", 1), ("back\\slash", 1)]
        for query, expected in {"DEPOT": ["Home Depot", "The Depot"], "  e dep ": ["Home Depot", "The Depot"], "%": ["100% Wool"],
                                "_": ["a_b"], "\\": ["back\\slash"], "0% w": ["100% Wool"], "nothing": []}.items():
            with self.subTest(query=query):
                self.assertEqual([name for name, _ in names(recorded, query=query)], expected)
        for blank in ("", "   "):
            self.assertEqual(names(recorded, query=blank), names(recorded))
        # One entry whichever of its spellings is typed, always with every use.
        self.assertEqual(names([("costco", 1), ("Costco", 2)], query="costco"), [("Costco", 3)])

    def test_limits(self):
        recorded = [(f"Store {number:02}", 1) for number in range(60)]
        self.assertEqual([len(names(recorded, **options)) for options in ({}, {"limit": 1}, {"limit": 50})], [20, 1, 50])
        for options in ({"limit": 0}, {"limit": 51}, {"limit": -1}, {"limit": True}, {"limit": "5"}, {"query": "x" * 201}, {"query": None}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                rank_store_names(recorded, **options)

    def test_the_route_exists_only_where_it_is_opted_in(self):
        def has_route(**options):
            app = Flask(__name__)
            app.register_blueprint(create_read_routes(InventoryReadService(Mock(), check_access=Mock()), authenticate=Mock(),
                                                      protocol=LocalReadProtocol(), **options))
            return any(rule.rule.endswith("/stores") for rule in app.url_map.iter_rules())
        self.assertFalse(has_route())
        self.assertFalse(has_route(local_item_information=True))
        self.assertTrue(has_route(local_store_names=True))


if __name__ == "__main__":
    unittest.main()
