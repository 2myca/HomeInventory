"""Exact storage for detail values, rejecting lossy or ambiguous binds before SQL."""
from decimal import Decimal, localcontext
import json
import re

from sqlalchemy import Numeric, String, Text, TypeDecorator
from sqlalchemy.dialects import mysql

MAX_NUMBER = Decimal("999999999999.999999")
OPTION_KEY = re.compile(r"[a-z0-9_]{1,64}", re.ASCII)
_ASCII = dict(charset="ascii", collation="ascii_bin")


def ascii_text(length=None):
    """Case-sensitive on both engines; MariaDB's default collation is not."""
    if length is None:
        return Text().with_variant(mysql.TEXT(**_ASCII), "mysql", "mariadb")
    return String(length).with_variant(mysql.VARCHAR(length, **_ASCII), "mysql", "mariadb")


def is_barcode(value) -> bool:
    """The exact barcode reads' rule, as `isStoredBarcode` in the web app: no trimming."""
    return isinstance(value, str) and 1 <= len(value) <= 64 and value.isascii() and value.isdecimal()


class ExactNumberColumn(TypeDecorator):
    """Signed decimal with at most 12 integer and 6 fraction digits; never a float."""
    impl = Numeric(18, 6)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if type(value) not in (int, Decimal):
            raise ValueError("Exact decimal number required")
        value = Decimal(value)
        if not value.is_finite() or abs(value) > MAX_NUMBER:
            raise ValueError("Number outside storage bounds")
        with localcontext() as context:
            context.prec = 50
            fixed = value.quantize(Decimal("0.000001"))
        if fixed != value:
            raise ValueError("Number loses storage precision")
        return abs(fixed) if fixed == 0 else fixed


class OptionKeySetColumn(TypeDecorator):
    """A set of option keys as canonical JSON text: sorted, unique, never empty.

    Equal sets are therefore equal strings on both engines.
    """
    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(ascii_text().dialect_impl(dialect))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str) or not all(isinstance(key, str) and OPTION_KEY.fullmatch(key) for key in value):
            raise ValueError("A set of option keys is required")
        if not value:
            raise ValueError("An empty choice is not recorded")
        return json.dumps(sorted(set(value)), separators=(",", ":"))

    def process_result_value(self, value, dialect):
        return None if value is None else tuple(json.loads(value))
