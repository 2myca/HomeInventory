import unittest
from uuid import UUID
from services.boxtrack_application.label_codes import parse_label_code

GROUP = "018f0000-0000-7000-8000-000000000001"
ID = "018f0000-0000-7000-8000-000000000002"


class LabelCodeTests(unittest.TestCase):
    def test_exact_typed_versioned_pointers(self):
        for kind in ("container", "location"):
            self.assertEqual(parse_label_code(f"boxtrack:v1:{GROUP}:{kind}:{ID}"),
                             (UUID(GROUP), kind, UUID(ID)))

    def test_reject_noncanonical_and_external_codes(self):
        code = f"boxtrack:v1:{GROUP}:container:{ID}"
        for value in (None, "", "https://old.example/?box=42", "000123",
                      code + "\n", " " + code, code.replace("v1", "v2"),
                      code.replace("container", "item"), code.replace("-7000-", "-4000-"),
                      code.replace("-8000-", "-0000-"), code.replace("018f", "018F"),
                      code + ":extra", "x" * 101):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_label_code(value)
