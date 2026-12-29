"""Currency codes, regions and the provisioning boundary of #251. No database.

Both-engine coverage is in integration_shared_persistence.py and the HTTP
contract in integration_local_inventory_http.py.
"""
import io
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import UUID

from sqlalchemy.engine import make_url

from services.boxtrack_application.household_settings import MANAGE_PERMISSION, HouseholdSettingsService
from services.boxtrack_application.inventory_reads import InventoryNotFound
from services.boxtrack_application.inventory_updates import InventoryPreconditionRequired
from services.boxtrack_application.write_validation import InventoryWriteForbidden
from services.boxtrack_local_auth.identity import OWNER_PERMISSIONS, LocalPrincipal, bootstrap_owner
from services.boxtrack_local_auth.provision import main
from services.boxtrack_persistence.currencies import (ACTIVE_CURRENCIES, DEFAULT_CURRENCY, currency_for_region,
                                                      is_currency_format, require_currency)
from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict
from services.boxtrack_persistence.region_currencies import CURRENCY_BY_REGION

ROOT = Path(__file__).resolve().parents[1]
MODE = {"BOXTRACK_DEPLOYMENT": "home-assistant", "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
        "BOXTRACK_LOCAL_AUTH_ENABLED": "true"}
GROUP = UUID("018f0000-0000-7000-8000-000000000001")
ACCOUNT = UUID("018f0000-0000-7000-8000-000000000002")
PASSWORD = "Fixture only currency password"
AUTH_URL = "mariadb+pymysql://local:fixture@localhost/boxtrack_local_auth"
INVENTORY_URL = "mariadb+pymysql://inventory:fixture@localhost/boxtrack_inventory"
# Lowercase, spaces, look-alikes, withdrawn, funds, metals, test codes and other types.
INVALID = ("", "cad", "Cad", " CAD", "CAD ", "CAD\n", "CA", "CADD", "ＣＡＤ", "ZZZ", "DEM", "HRK", "BGN", "ANG",
           "CHE", "XAU", "XDR", "XTS", "XXX", None, 124, True, ["CAD"], {"code": "CAD"}, b"CAD")


class CurrencyCodeTests(unittest.TestCase):
    def test_only_exact_active_codes(self):
        self.assertEqual(len(ACTIVE_CURRENCIES), 155)
        for code in ACTIVE_CURRENCIES:
            self.assertTrue(is_currency_format(code), code)
            self.assertEqual(require_currency(code), code)
        self.assertLessEqual({"CAD", "USD", "GBP", "EUR", "AUD", "NZD", "JPY", "CHF", "MXN", "XCG", "ZWG"}, ACTIVE_CURRENCIES)
        for value in INVALID:
            with self.subTest(value=value), self.assertRaises(ValueError):
                require_currency(value)

    def test_region_table(self):
        table = {"CA": "CAD", "US": "USD", "GB": "GBP", "AU": "AUD", "NZ": "NZD", "JP": "JPY", "CH": "CHF", "MX": "MXN",
                 # EU members outside the euro area, and other neighbours of it
                 "SE": "SEK", "DK": "DKK", "PL": "PLN", "CZ": "CZK", "HU": "HUF", "RO": "RON", "NO": "NOK", "IS": "ISK",
                 # Two currencies are in use; the country's own one is chosen
                 "BT": "BTN", "LS": "LSL", "NA": "NAD", "ZW": "ZWG", "HT": "HTG", "PA": "PAB",
                 # No currency of their own
                 "SV": "USD", "EC": "USD", "LI": "CHF", "GL": "DKK", "SN": "XOF", "CW": "XCG",
                 "IN": "INR", "CN": "CNY", "BR": "BRL", "ZA": "ZAR"}
        euro_area = {"AT", "BE", "BG", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT", "LU", "LV", "MT",
                     "NL", "PT", "SI", "SK"}
        self.assertEqual(len(euro_area), 21)
        table.update(dict.fromkeys(euro_area, "EUR"))
        for region, currency in table.items():
            self.assertEqual(currency_for_region(region), currency, region)
        self.assertEqual(len(CURRENCY_BY_REGION), 255)
        for region, currency in CURRENCY_BY_REGION.items():
            self.assertRegex(region, "^[A-Z]{2}$")
            self.assertIn(currency, ACTIVE_CURRENCIES, region)
        # The Canadian dollar belongs to Canada alone. Elsewhere it only means "we don't know".
        self.assertEqual([region for region, currency in CURRENCY_BY_REGION.items() if currency == "CAD"], ["CA"])
        for region in (None, "", "ZZ", "XX", "AQ", "us", "USA", "en-US", "840", 840, ["US"], b"US"):
            with self.subTest(region=region):
                self.assertEqual(currency_for_region(region), DEFAULT_CURRENCY)
        self.assertEqual(DEFAULT_CURRENCY, "CAD")

    def test_both_local_contracts_list_the_servers_codes(self):
        for name in ("boxtrack-local-reads.openapi.json", "boxtrack-local-v2.openapi.json"):
            schemas = json.loads((ROOT / "spec" / name).read_text())["components"]["schemas"]
            self.assertEqual(schemas["CurrencyCode"]["enum"], sorted(ACTIVE_CURRENCIES), name)

    def test_hosted_contract_has_no_household_settings(self):
        for path in ("spec/boxtrack-cloud-openapi.yaml", "deploy/gateway/routes/boxtrack.json"):
            self.assertNotIn("household-settings", (ROOT / path).read_text())


class HouseholdSettingsPermissionTests(unittest.TestCase):
    def setUp(self):
        self.engine, self.access, self.permission = Mock(), Mock(return_value=True), Mock(return_value=True)
        self.service = HouseholdSettingsService(self.engine, check_access=self.access, check_permission=self.permission)
        self.scope = {"account_id": ACCOUNT, "group_id": GROUP}

    def test_a_change_asks_for_the_owner_permission_before_anything_else(self):
        self.assertEqual(MANAGE_PERMISSION, "boxtrack.household.manage")
        self.assertIn(MANAGE_PERMISSION, OWNER_PERMISSIONS)
        with patch("services.boxtrack_application.household_settings.inventory_session") as transaction:
            for answer in (False, None, 1, "yes"):  # only an explicit True permits it
                self.permission.return_value = answer
                with self.assertRaises(InventoryWriteForbidden):
                    self.service.update({"not": "validated"}, **self.scope)
                self.permission.assert_called_with(ACCOUNT, GROUP, "boxtrack.household.manage")
            self.access.return_value = False
            with self.assertRaises(InventoryNotFound):
                self.service.update({"defaultCurrency": "USD"}, **self.scope, expected_version=1, idempotency_key="k")
            with self.assertRaises(InventoryNotFound):
                self.service.get(**self.scope)
            transaction.assert_not_called()

    def test_invalid_requests_never_reach_the_database(self):
        valid = {**self.scope, "expected_version": 1, "idempotency_key": "k"}
        with patch("services.boxtrack_application.household_settings.inventory_session") as transaction:
            with self.assertRaises(InventoryPreconditionRequired):
                self.service.update({"defaultCurrency": "USD"}, **self.scope, idempotency_key="k")
            for payload in (*({"defaultCurrency": value} for value in INVALID), {}, None, [], "USD",
                            {"defaultCurrency": "USD", "region": "US"}, {"defaultCurrency": "USD", "groupId": str(GROUP)}):
                with self.subTest(payload=payload), self.assertRaises(ValueError):
                    self.service.update(payload, **valid)
            for change in ({"expected_version": 0}, {"expected_version": "1"}, {"idempotency_key": None}, {"idempotency_key": " "}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.service.update({"defaultCurrency": "USD"}, **{**valid, **change})
            transaction.assert_not_called()


class ProvisioningCurrencyTests(unittest.TestCase):
    def test_owner_bootstrap_checks_the_currency_before_hashing_or_writing(self):
        auth = Mock(url=make_url(AUTH_URL))
        good = Mock(url=make_url(INVENTORY_URL))
        others = [Mock(url=make_url(url)) for url in (AUTH_URL, "mariadb+pymysql://x:x@localhost/box_inventory",
                                                     "postgresql+psycopg://x:x@localhost/boxtrack_inventory")]
        with patch("services.boxtrack_local_auth.identity.generate_password_hash") as kdf, \
                patch("services.boxtrack_local_auth.identity.Session") as session, \
                patch("services.boxtrack_local_auth.identity.inventory_session") as inventory:
            for currency, engine in (*((value, good) for value in INVALID if value is not None),
                                     *(("USD", engine) for engine in (None, *others))):
                with self.subTest(currency=currency), self.assertRaises(ValueError):
                    bootstrap_owner(auth, group_id=GROUP, username="owner", password=PASSWORD, environ=MODE,
                                    currency=currency, inventory_engine=engine)
            for unused in (kdf, session, inventory):
                unused.assert_not_called()

    def run_cli(self, *arguments, environ=None, **bootstrap):
        """Exit code, output, and the mocks of the prompt, the owner and the inventory engine."""
        settings = {"BOXTRACK_LOCAL_AUTH_DATABASE_URL": AUTH_URL, **(environ or {})}
        base = "services.boxtrack_local_auth.provision."
        with patch("sys.argv", ["provision", "bootstrap-owner", "--group-id", str(GROUP), "--username", "owner", *arguments]), \
                patch.dict("os.environ", settings), \
                patch(base + "make_local_auth_engine"), patch(base + "make_engine") as engine, \
                patch(base + "_prompt_password", return_value=PASSWORD) as prompt, \
                patch(base + "bootstrap_owner", **(bootstrap or {"return_value": LocalPrincipal(ACCOUNT, GROUP, "owner")})) as owner, \
                patch("sys.stdout", new_callable=io.StringIO) as stdout, patch("sys.stderr", new_callable=io.StringIO) as stderr:
            code = main()
        output = stdout.getvalue() + stderr.getvalue()
        self.assertNotIn(PASSWORD, output)
        self.assertNotIn("fixture@", output)
        return code, output, prompt, owner, engine

    def test_cli_without_a_currency_needs_no_inventory_database(self):
        code, _, _, owner, engine = self.run_cli()
        self.assertEqual(code, 0)
        engine.assert_not_called()
        self.assertEqual((owner.call_args.kwargs["currency"], owner.call_args.kwargs["inventory_engine"]), (None, None))

    def test_cli_with_a_currency(self):
        code, _, _, owner, engine = self.run_cli("--currency", "USD", environ={"BOXTRACK_INVENTORY_DATABASE_URL": INVENTORY_URL})
        self.assertEqual(code, 0)
        engine.assert_called_once_with(INVENTORY_URL)
        self.assertEqual((owner.call_args.kwargs["currency"], owner.call_args.kwargs["inventory_engine"]), ("USD", engine.return_value))
        engine.return_value.dispose.assert_called_once()

    def test_cli_refuses_bad_input_before_the_password_prompt(self):
        environ = {"BOXTRACK_INVENTORY_DATABASE_URL": INVENTORY_URL}
        for currency, settings, message in (("usd", environ, "in capitals"), ("ZZZ", environ, "ISO 4217"), ("", environ, "ISO 4217"),
                                            ("USD", {"BOXTRACK_INVENTORY_DATABASE_URL": ""}, "BOXTRACK_INVENTORY_DATABASE_URL")):
            with self.subTest(currency=currency):
                code, output, prompt, owner, engine = self.run_cli("--currency", currency, environ=settings)
                self.assertEqual(code, 1)
                self.assertIn(message, output)
                for unused in (prompt, owner, engine):
                    unused.assert_not_called()

    def test_cli_explains_a_household_that_already_has_another_currency(self):
        code, output, *_ = self.run_cli("--currency", "USD", environ={"BOXTRACK_INVENTORY_DATABASE_URL": INVENTORY_URL},
                                        side_effect=HouseholdSettingsConflict("private detail"))
        self.assertEqual(code, 1)
        self.assertIn("No owner was created", output)
        self.assertNotIn("private detail", output)


if __name__ == "__main__":
    unittest.main()
