"""The settings registry (#274) without a database: declarations, values, resolution, and that code uses only what is declared.

Both-engine coverage is in integration_shared_persistence.py and the HTTP
contract in integration_local_inventory_http.py.
"""
import ast
from itertools import product
import json
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.household_settings import HouseholdSettingsService
from services.boxtrack_application.inventory_reads import InventoryNotFound
from services.boxtrack_application.settings import INSTANCE_PERMISSION, MANAGE_PERMISSION, SettingsService
from services.boxtrack_local_auth.identity import OWNER_PERMISSIONS
from services.boxtrack_persistence.household_settings import DOCUMENT
from services.boxtrack_persistence.setting_types import (JSON_NULL, SETTING_TYPES, VALUE_TYPES, Level, SettingKey, SettingType, StoredValue,
                                                         UnreadableSetting, is_locked_above, resolve, setting_type)

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ("boxtrack-local-reads.openapi.json", "boxtrack-local-v2.openapi.json")
GLOBAL, HOUSEHOLD, USER = Level


def declare(value_type="string", default="a", levels=tuple(Level), **options):
    return SettingType("fixture.setting", value_type, default, levels, "household", "group", 1, "label", "description", **options)


class DeclarationTests(unittest.TestCase):
    def test_every_key_is_declared_once_and_well_formed(self):
        self.assertEqual(set(SETTING_TYPES), set(SettingKey))
        self.assertEqual({str(key): (setting.levels, setting.lockable, setting.default) for key, setting in SETTING_TYPES.items()},
                         {"household.currency": ((GLOBAL, HOUSEHOLD), False, "CAD"), "lookup.online": ((GLOBAL, HOUSEHOLD), True, True)})
        texts = [text for setting in SETTING_TYPES.values() for text in (setting.label_key, setting.description_key)]
        self.assertEqual(len(set(texts)), len(texts))
        for key, setting in SETTING_TYPES.items():
            self.assertRegex(key, r"^[a-z]+(\.[a-z]+)+$")
            self.assertEqual(setting.key, key)
            self.assertLessEqual(len(key), 64)
        self.assertLessEqual(set(DOCUMENT.values()), set(SETTING_TYPES))

    def test_a_wrong_declaration_does_not_load(self):
        declare(lockable=True)
        for options in (dict(value_type="colour"), dict(constraints={"min": 1}), dict(value_type="enum"), dict(value_type="enum", constraints={"values": []}),
                        dict(levels=()), dict(levels=(HOUSEHOLD, GLOBAL)), dict(levels=(GLOBAL, GLOBAL)), dict(levels=(HOUSEHOLD,), lockable=True),
                        dict(default=None), dict(default=1), dict(value_type="currency", default="cad"), dict(value_type="currency", default="BGN")):
            with self.subTest(options=options), self.assertRaises(ValueError):
                declare(**options)

    def test_code_uses_only_declared_keys(self):
        """Every use names a member of SettingKey that exists. Plain text is refused, also when it is spelled right."""
        functions = {"get_setting", "setting_type", "lock_setting"}
        def problems(source):
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "SettingKey" and node.attr.isupper():
                    if node.attr not in SettingKey.__members__:
                        yield node.lineno, node.attr
                if isinstance(node, ast.Call):
                    name = getattr(node.func, "id", getattr(node.func, "attr", None))
                    texts = [argument.value for argument in node.args if isinstance(argument, ast.Constant) and isinstance(argument.value, str)]
                    if name in functions and texts or name == "SettingKey" and set(texts) - set(SettingKey):
                        yield node.lineno, texts
        uses = 0
        for path in [*(ROOT / "services").rglob("*.py"), *(ROOT / "tools").rglob("*.py")]:
            source = path.read_text()
            uses += source.count("SettingKey.")
            self.assertEqual(list(problems(source)), [], path)
        self.assertGreater(uses, 5)  # it does look at the right files
        for wrong in ("SettingKey.LOOKUP_OFFLINE", "SettingKey('lookup.offline')", "get_setting('lookup.online', context)", "x.lock_setting(s, 'a', b)"):
            self.assertTrue(list(problems(wrong)), wrong)
        for text in ("lookup.online", "lookup.offline", None):
            with self.assertRaises(TypeError):
                setting_type(text)

    def test_both_local_contracts_list_the_declared_keys_and_the_hosted_one_none(self):
        for name in CONTRACTS:
            schemas = json.loads((ROOT / "spec" / name).read_text())["components"]["schemas"]
            self.assertEqual(schemas["SettingKey"]["enum"], sorted(SettingKey), name)
            self.assertEqual(schemas["SettingLevel"]["enum"], list(Level), name)
            self.assertEqual(schemas["Setting"]["properties"]["valueType"]["enum"], list(VALUE_TYPES), name)
        for path in ("spec/boxtrack-cloud-openapi.yaml", "deploy/gateway/routes/boxtrack.json"):
            self.assertNotRegex((ROOT / path).read_text(), r"/settings\b")

    def test_the_migration_creates_the_types_that_its_values_need(self):
        source = (ROOT / "services/boxtrack_persistence/migrations/versions/0042_settings_registry.py").read_text()
        self.assertEqual(set(re.findall(r'dict\(key="([^"]+)"', source)), {"household.currency", "lookup.online"})


class ValueTests(unittest.TestCase):
    def test_values_by_type(self):
        everything = (True, False, 0, 1, 1.5, "", "a", "CAD", "BGN", "usd", " a", "a\nb", "x" * 201, None, [], ["a"], {}, float("nan"), float("inf"))
        for setting, accepted in ((declare("bool", True), [True, False]), (declare("number", 1), [0, 1, 1.5]),
                                  (declare("number", 1, constraints={"min": 1, "max": 1.2}), [1]),
                                  (declare("enum", "a", constraints={"values": ["a", "b"]}), ["a"]),
                                  (declare("string", "a"), ["a", "CAD", "BGN", "usd"]), (declare("string", "a", constraints={"maxLength": 1}), ["a"]),
                                  (declare("currency", "CAD"), ["CAD"])):
            with self.subTest(setting=setting.value_type, constraints=setting.constraints):
                taken = []
                for value in everything:
                    try:
                        taken.append(setting.require(value))
                    except ValueError:
                        pass
                self.assertEqual([(type(value), value) for value in taken], [(type(value), value) for value in accepted])
        # Saved while it was active, and withdrawn since: still readable, no longer to be chosen.
        self.assertTrue(declare("currency", "CAD").is_readable("BGN"))


class ResolutionTests(unittest.TestCase):
    def test_the_most_specific_level_wins_up_to_the_first_lock(self):
        """Every combination of no row, a reset, a value and a locked value, against the rule written out."""
        states = {"none": None, "reset": StoredValue(None, False, 3), "set": 1, "locked": 2}
        for lockable, combination in product((True, False), product(states, repeat=3)):
            setting = declare(default="default", lockable=lockable)
            stored = {level: states[state] if state in ("none", "reset") else StoredValue(str(level), state == "locked", 2)
                      for level, state in zip(Level, combination) if state != "none"}
            chosen = [level for level, state in zip(Level, combination) if state in ("set", "locked")]
            locks = [level for level, state in zip(Level, combination) if state == "locked" and lockable and level is not USER]
            winner = locks[0] if locks else chosen[-1] if chosen else None
            with self.subTest(lockable=lockable, combination=combination):
                self.assertEqual(resolve(setting, stored), (str(winner) if winner else "default", winner, bool(locks)))
                self.assertEqual([is_locked_above(setting, stored, level) for level in Level],
                                 [any(tuple(Level).index(lock) < position for lock in locks) for position in range(3)])

    def test_levels_the_type_does_not_have_are_ignored(self):
        """Also what was saved before the declaration changed."""
        stored = {level: StoredValue(str(level), level is not USER, 2) for level in Level}
        self.assertEqual(resolve(declare(levels=(HOUSEHOLD,)), stored), ("household", HOUSEHOLD, False))
        self.assertEqual(resolve(declare(levels=(USER,)), stored), ("user", USER, False))
        self.assertFalse(is_locked_above(declare(levels=(HOUSEHOLD, USER)), stored, USER))
        self.assertTrue(is_locked_above(declare(levels=(HOUSEHOLD, USER), lockable=True), stored, USER))

    def test_an_unreadable_value_is_an_error_and_never_the_default(self):
        with self.assertRaises(UnreadableSetting) as caught:
            resolve(SETTING_TYPES[SettingKey.LOOKUP_ONLINE], {HOUSEHOLD: StoredValue("off", False, 2)})
        self.assertNotIn("off", str(caught.exception))  # it may be personal, and errors are logged

    def test_a_lock_without_a_usable_value_is_an_error_everywhere(self):
        """Wherever it is, for reading and for changing, also below another lock."""
        good = {level: StoredValue(str(level), level is not USER, 2) for level in Level}
        for level, broken in product(Level, (StoredValue(None, True, 2), StoredValue(JSON_NULL, True, 2), StoredValue(JSON_NULL, False, 2), StoredValue(1, False, 2))):
            for stored in ({level: broken}, {**good, level: broken}):
                for lockable in (True, False):
                    with self.subTest(level=level, broken=broken, lockable=lockable):
                        setting = declare(lockable=lockable)
                        for call in (lambda: resolve(setting, stored), lambda: is_locked_above(setting, stored, USER), lambda: is_locked_above(setting, stored, GLOBAL)):
                            with self.assertRaises(UnreadableSetting):
                                call()
        resolve(declare(levels=(HOUSEHOLD,)), {GLOBAL: StoredValue(None, True, 2)})  # not a level of this type


class PermissionTests(unittest.TestCase):
    ACCOUNT, GROUP = (UUID(f"018f0000-0000-7000-8000-00000000000{n}") for n in (1, 2))

    def test_the_local_owner_administers_the_instance_with_a_permission_of_its_own(self):
        self.assertEqual((INSTANCE_PERMISSION, MANAGE_PERMISSION), ("boxtrack.instance.manage", "boxtrack.household.manage"))
        self.assertLessEqual({INSTANCE_PERMISSION, MANAGE_PERMISSION}, OWNER_PERMISSIONS)

    def test_access_and_permission_come_before_the_request_and_the_database(self):
        access, permission = Mock(return_value=True), Mock(return_value=False)
        service = SettingsService(Mock(), check_access=access, check_permission=permission)
        scope = {"account_id": self.ACCOUNT, "group_id": self.GROUP}
        with patch("services.boxtrack_application.settings.inventory_session") as transaction:
            for level, wanted in ((GLOBAL, INSTANCE_PERMISSION), (HOUSEHOLD, MANAGE_PERMISSION)):
                with self.assertRaises(PermissionError):
                    service.update(SettingKey.LOOKUP_ONLINE, level, "not validated", **scope)
                permission.assert_called_with(self.ACCOUNT, self.GROUP, wanted)
            access.return_value = False
            for call in (lambda: service.update(SettingKey.LOOKUP_ONLINE, USER, {}, **scope), lambda: service.list(**scope)):
                with self.assertRaises(InventoryNotFound):
                    call()
            transaction.assert_not_called()

    def test_checks_are_required(self):
        for service in (SettingsService, HouseholdSettingsService):
            with self.assertRaises(TypeError):
                service(Mock(), check_access=None, check_permission=lambda *_: True)


if __name__ == "__main__":
    unittest.main()
