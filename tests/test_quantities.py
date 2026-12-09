"""Executable tests of the actual shared exact quantity and count adapter."""
from decimal import Decimal, localcontext
import json
from pathlib import Path
import re
import unittest

from services.boxtrack_application.quantities import Quantity, total_wire, require_count
from services.boxtrack_persistence.quantity_column import CountQuantityColumn, ExactQuantityColumn
from test_measured_quantity_proposal import normalize_entry


class QuantityTests(unittest.TestCase):
    def test_proposal_oracle_and_runtime_implementation_agree(self):
        for amount, unit, expected in (
            ("0.25", "kg", "g"), ("250", "g", "g"), ("250000", "mg", "g"),
            ("1.25", "L", "mL"), ("2.5", "m", "mm"), ("1", "count", "count"),
            ("0.001", "mg", "g"), ("999999999999.999999", "g", "g"),
        ):
            value = Quantity.from_entry(amount, unit, expected_unit=expected)
            self.assertEqual(value.to_wire(), normalize_entry(amount, unit, expected))
            self.assertEqual(Quantity.from_wire(value.to_wire(), expected_unit=expected), value)
        self.assertEqual(Quantity.from_entry("0.25", "kg", expected_unit="g"),
                         Quantity.from_entry("250", "g", expected_unit="g"))

    def test_exact_conservation_and_separate_total_bounds(self):
        with localcontext() as context:
            context.prec = 4
            stock = Quantity.from_entry("1", "kg", expected_unit="g")
            used = Quantity.from_entry("250", "g", expected_unit="g")
            remaining = stock.subtract(used)
            self.assertEqual(remaining.to_wire(), {"amount": "750.000000", "unit": "g"})
            self.assertEqual(remaining.add(used), stock)
            self.assertEqual(stock.subtract(stock).to_wire(), {"amount": "0.000000", "unit": "g"})
            a = Quantity.from_entry("0.1", "g", expected_unit="g")
            b = Quantity.from_entry("0.2", "g", expected_unit="g")
            self.assertEqual(a.add(b).to_wire()["amount"], "0.300000")
            maximum = Quantity.from_wire({"amount": "999999999999.999999", "unit": "g"}, expected_unit="g")
            self.assertEqual(total_wire([maximum] * 10000, unit="g"),
                             {"amount": "9999999999999999.990000", "unit": "g"})
            with self.assertRaises(ValueError):
                maximum.add(a)
        with self.assertRaises(ValueError):
            used.subtract(stock)
        with self.assertRaises(ValueError):
            stock.subtract(Quantity.from_entry("1", "L", expected_unit="mL"))

    def test_strict_wire_and_dimension_guards(self):
        for value in ("1", "1.0", "01.000000", "1.0000000", "1e3", "1.000000\n",
                      "NaN", "-1.000000", "0.000000", 1, True, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Quantity.from_wire({"amount": value, "unit": "g"}, expected_unit="g")
        for payload in ({"amount": "1.000000", "unit": "kg"},
                        {"amount": "1.000000", "unit": "mL"},
                        {"amount": "1.000000", "unit": ["g"]},
                        {"amount": "1.000000", "unit": "g", "unknown": 0}):
            with self.assertRaises(ValueError):
                Quantity.from_wire(payload, expected_unit="g")
        for amount, unit, expected in (("0.000001", "mg", "g"), ("1.0", "count", "count"),
                                      ("2147483648", "count", "count"), ("1", "mL", "g")):
            with self.assertRaises(ValueError):
                Quantity.from_entry(amount, unit, expected_unit=expected)
        self.assertEqual(Quantity.from_wire({"amount": "0", "unit": "count"},
                                            expected_unit="count", allow_zero=True).amount, 0)

    def test_canonical_schema_patterns_match_domain_bounds(self):
        schema = json.loads((Path(__file__).resolve().parents[1] / "spec" /
                             "boxtrack-quantity-v2.schema.json").read_text())
        count, measured = [branch["properties"]["amount"]["pattern"] for branch in schema["oneOf"]]
        for unit, pattern, values in (("count", count, ["0", "1", "2147483647", "2147483648",
                                                       "9999999999", "01", "1.0", "1\n"]),
                                      ("g", measured, ["0.000000", "1.000000", "999999999999.999999",
                                                       "1000000000000.000000", "1", "0.0000001", "1.000000\n"])):
            for value in values:
                try:
                    Quantity.from_wire({"unit": unit, "amount": value}, expected_unit=unit, allow_zero=True)
                    valid = True
                except ValueError:
                    valid = False
                self.assertEqual(bool(re.search(pattern, value)), valid, (unit, value))

    def test_compatibility_singleton_ddl_never_autoincrements(self):
        from sqlalchemy.dialects import mysql, postgresql
        from sqlalchemy.schema import CreateTable
        from services.boxtrack_persistence.models import QuantityContractGate
        table = QuantityContractGate.__table__
        self.assertIs(table.c.singleton.autoincrement, False)
        for dialect in (mysql.dialect(), postgresql.dialect()):
            ddl = str(CreateTable(table).compile(dialect=dialect)).upper()
            self.assertNotIn("AUTO_INCREMENT", ddl)
            self.assertNotIn("SERIAL", ddl)
            self.assertIn("CHECK (SINGLETON = 1)", ddl)

    def test_mapped_amount_projections_are_explicit_for_every_stock_snapshot(self):
        from services.boxtrack_persistence.models import (
            Placement, RecipeComponent, ProductionInput, ProductionOutput, PackingAddition,
        )
        from services.boxtrack_persistence.quantity_column import project_storage_amount
        from services.boxtrack_application.records import placement_record
        for model in (Placement, RecipeComponent, ProductionInput, ProductionOutput, PackingAddition):
            self.assertIsInstance(model.__table__.c.quantity.type, ExactQuantityColumn)
            counted = model(quantity=Decimal("1.000000"), quantity_unit="count")
            measured = model(quantity=Decimal("1.000000"), quantity_unit="g")
            self.assertIs(type(counted.quantity), int)
            self.assertIs(type(measured.quantity), Decimal)
            measured.quantity = Decimal("0.125000")
            self.assertEqual(measured.quantity, Decimal("0.125000"))
            with self.assertRaises(ValueError):
                model(quantity=Decimal("0.125000"), quantity_unit="count").quantity
        self.assertIsInstance(ProductionInput.__table__.c.before_quantity.type, ExactQuantityColumn)
        self.assertIs(type(ProductionInput(before_quantity=Decimal("2"), quantity_unit="count").before_quantity), int)
        self.assertIs(type(ProductionInput(before_quantity=Decimal("2"), quantity_unit="mL").before_quantity), Decimal)
        self.assertEqual(project_storage_amount(Decimal("2147483648"), "count", aggregate=True), 2147483648)
        with self.assertRaises(ValueError):
            project_storage_amount(Decimal("0.125"), "count", aggregate=True)
        with self.assertRaises(ValueError):
            placement_record(Placement(quantity=Decimal("1"), quantity_unit="g"))

    def test_candidate_exact_adapter_rejects_rounding_and_does_not_infer_count(self):
        adapter = ExactQuantityColumn()
        with localcontext() as context:
            context.prec = 4
            for value in (0, 1, Decimal("1.000000"), Decimal("0.000001"),
                          Decimal("999999999999.999999")):
                bound = adapter.process_bind_param(value, None)
                self.assertIs(type(bound), Decimal)
                self.assertEqual(bound, Decimal(value))
                self.assertEqual(adapter.process_result_value(bound, None), bound)
        self.assertIs(type(adapter.process_result_value(Decimal("1.000000"), None)), Decimal)
        self.assertEqual(adapter.process_result_value(Decimal("9999999999999999.999999"), None),
                         Decimal("9999999999999999.999999"))
        for value in (True, 1.5, "1", -1, Decimal("0.0000001"), Decimal("NaN"),
                      Decimal("1000000000000.000000")):
            with self.assertRaises(ValueError):
                adapter.process_bind_param(value, None)

    def test_existing_integer_contract_and_fail_closed_database_projection(self):
        adapter = CountQuantityColumn()
        self.assertEqual(adapter.process_bind_param(3, None), Decimal(3))
        self.assertIs(type(adapter.process_result_value(Decimal("3.000000"), None)), int)
        self.assertEqual(adapter.process_result_value(Decimal("999999999999.000000"), None), 999999999999)
        for invalid in (True, 1.5, "3", Decimal("3.000000")):
            with self.assertRaises(ValueError):
                require_count(invalid)
            with self.assertRaises(ValueError):
                adapter.process_bind_param(invalid, None)
        for invalid in (Decimal("3.5"), Decimal("NaN"), 1.0):
            with self.assertRaises(ValueError):
                adapter.process_result_value(invalid, None)
