"""The settings registry (#274): every setting is declared here, and nowhere else.

A type says what a setting may hold, at which levels, and where the settings
screen shows it. `migrate.upgrade` copies the declarations into `setting_types`,
so a new setting needs an entry in SettingKey and in SETTING_TYPES, and no
migration. No database access here.

Not settings: warranty policies, workspaces and stores are household data with
tables of their own.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite
from typing import Any, NamedTuple

from .currencies import DEFAULT_CURRENCY, is_currency_format, require_currency


class SettingKey(StrEnum):
    """The only way to name a setting in code, so a typo is an AttributeError.
    Both local OpenAPI files list the same keys; a unit test compares them."""
    HOUSEHOLD_CURRENCY = "household.currency"
    LOOKUP_ONLINE = "lookup.online"


class Level(StrEnum):
    """Least specific first; the order is the order of resolution. The device
    level belongs to the client and never reaches the server."""
    GLOBAL = "global"
    HOUSEHOLD = "household"
    USER = "user"


VALUE_TYPES = ("bool", "string", "enum", "number", "currency")
# What a type may say about its values, by value type.
CONSTRAINTS = {"bool": set(), "string": {"maxLength"}, "enum": {"values"}, "number": {"min", "max"}, "currency": set()}
MAX_STRING = 200


@dataclass(frozen=True)
class SettingType:
    key: str
    value_type: str
    default: Any
    levels: tuple[Level, ...]
    tab: str
    group: str
    order: int
    label_key: str
    description_key: str
    constraints: Mapping[str, Any] = field(default_factory=dict)
    lockable: bool = False

    def __post_init__(self):
        if self.value_type not in VALUE_TYPES or not set(self.constraints) <= CONSTRAINTS[self.value_type]:
            raise ValueError(f"{self.key}: unknown value type or constraint")
        if self.value_type == "enum" and not self.constraints.get("values"):
            raise ValueError(f"{self.key}: an enum lists its values")
        if not self.levels or self.levels != tuple(level for level in Level if level in self.levels):
            raise ValueError(f"{self.key}: levels are listed once each, least specific first")
        if self.lockable and len(self.levels) < 2:
            raise ValueError(f"{self.key}: a lock needs a level below it")
        self.require(self.default)

    def is_readable(self, value) -> bool:
        """Whether a stored value still has the form of this type.

        Looser than `require` for a currency: a code that was active when it was
        saved stays readable after ISO 4217 withdraws it.
        """
        limits = self.constraints
        if self.value_type == "bool":
            return type(value) is bool
        if self.value_type == "number":
            return (type(value) in (int, float) and isfinite(value)
                    and limits.get("min", value) <= value <= limits.get("max", value))
        if not isinstance(value, str):
            return False
        if self.value_type == "currency":
            return is_currency_format(value)
        if self.value_type == "enum":
            return value in limits["values"]
        return (0 < len(value) <= limits.get("maxLength", MAX_STRING) and value == value.strip()
                and value.isprintable())

    def require(self, value):
        """A value that may be saved now, exactly as given, or ValueError."""
        if not self.is_readable(value):
            raise ValueError("The value does not fit the setting")
        return require_currency(value) if self.value_type == "currency" else value

    def can_lock_at(self, level: Level) -> bool:
        """At the most specific level there is nothing below to lock."""
        return self.lockable and level in self.levels[:-1]


SETTING_TYPES: Mapping[SettingKey, SettingType] = {setting.key: setting for setting in (
    # Prefills new money entries. It says nothing about an amount that is already recorded (#251).
    SettingType(SettingKey.HOUSEHOLD_CURRENCY, "currency", DEFAULT_CURRENCY, (Level.GLOBAL, Level.HOUSEHOLD),
                tab="household", group="money", order=10,
                label_key="settings.household.currency.label",
                description_key="settings.household.currency.description"),
    # Whether a barcode may be looked up at an online provider (#237).
    SettingType(SettingKey.LOOKUP_ONLINE, "bool", True, (Level.GLOBAL, Level.HOUSEHOLD), lockable=True,
                tab="household", group="barcodes", order=20,
                label_key="settings.lookup.online.label",
                description_key="settings.lookup.online.description"),
)}


def setting_type(key: SettingKey) -> SettingType:
    """Refuses plain text, also when it happens to be a key: see SettingKey."""
    if not isinstance(key, SettingKey):
        raise TypeError("Use a SettingKey")
    return SETTING_TYPES[key]


FIRST_VERSION = 1


class StoredValue(NamedTuple):
    """One setting at one level. The defaults are what a missing row reads as.

    `value` None: this level says nothing. A row without a value is what a reset
    leaves behind, so that its version goes on and an old If-Match stays old.
    """
    value: Any = None
    locked: bool = False
    version: int = FIRST_VERSION


# What a stored JSON null reads as. It is no value of any type, and not "says nothing" either.
JSON_NULL = object()


class Effective(NamedTuple):
    value: Any
    source: Level | None  # None: the type's default
    locked: bool


class UnreadableSetting(RuntimeError):
    """A stored value does not fit its type, or a lock has none. Never replaced by
    a default: that could, for example, turn online lookups back on."""


def _require_usable(setting: SettingType, stored: Mapping[Level, StoredValue]) -> None:
    """All levels of the type, also below a lock. The database refuses a lock
    without a value and a JSON null; this is for when it did not."""
    for level in setting.levels:
        value, locked, _ = stored.get(level, StoredValue())
        if locked if value is None else not setting.is_readable(value):
            raise UnreadableSetting(f"Unreadable stored value of {setting.key}")


def _lock(setting: SettingType, level: Level, stored: StoredValue) -> bool:
    return stored.locked and setting.can_lock_at(level)


def is_locked_above(setting: SettingType, stored: Mapping[Level, StoredValue], level: Level) -> bool:
    """Whether a less specific level forbids a value at this one."""
    _require_usable(setting, stored)
    for higher in Level:
        if higher is level:
            return False
        if _lock(setting, higher, stored.get(higher, StoredValue())):
            return True
    raise ValueError("Unknown level")


def resolve(setting: SettingType, stored: Mapping[Level, StoredValue]) -> Effective:
    """Global, household, user: the most specific level with a value wins, up to
    the first locked one. A value at a level that the type does not allow is ignored."""
    _require_usable(setting, stored)
    result = Effective(setting.default, None, False)
    for level in setting.levels:
        row = stored.get(level, StoredValue())
        if row.value is None:
            continue
        result = Effective(row.value, level, _lock(setting, level, row))
        if result.locked:
            break
    return result
