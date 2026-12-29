"""Explicit operator commands; no automatic migration or default password."""
import argparse
from getpass import GetPassWarning, getpass
import os
from pathlib import Path
import sys
import warnings
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine

from services.boxtrack_persistence.currencies import require_currency
from services.boxtrack_persistence.database import make_engine
from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict
from .administration import owner_status, reset_owner_password
from .database import make_local_auth_engine, require_local_auth_engine
from .identity import bootstrap_owner, validate_password
from .sessions import manage_owner_sessions


def upgrade_local_auth(engine: Engine, *, environ=None, revision: str = "head"):
    require_local_auth_engine(engine, environ=environ)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


class PasswordInputError(ValueError):
    """Expected operator input rejection, with only fixed public messages."""

    def __init__(self, reason):
        messages = {
            "mismatch": "Passwords do not match.",
            "invalid": "Password must contain 15 to 128 characters, with no invalid Unicode or NUL characters.",
        }
        super().__init__(messages[reason])


class CurrencyInputError(ValueError):
    """Expected operator input rejection, with only fixed public messages."""

    def __init__(self, reason):
        messages = {
            "invalid": "Currency must be an active ISO 4217 code in capitals, such as CAD.",
            "database": "--currency also needs BOXTRACK_INVENTORY_DATABASE_URL.",
            "conflict": "This household already has another default currency. No owner was created. "
                        "Run it again without --currency to keep that one.",
        }
        super().__init__(messages[reason])


def _currency_store(currency):
    """The inventory database for an explicit currency, checked before any password prompt."""
    try:
        require_currency(currency)
    except ValueError:
        raise CurrencyInputError("invalid") from None
    url = os.environ.get("BOXTRACK_INVENTORY_DATABASE_URL")
    if not url:
        raise CurrencyInputError("database")
    return make_engine(url)


def _prompt_password():
    if not sys.stdin.isatty():
        raise RuntimeError("Interactive terminal required")
    # getpass may otherwise fall back to echoing the secret.
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        password = getpass("New local password: ")
        confirmation = getpass("Confirm local password: ")
    if password != confirmation:
        raise PasswordInputError("mismatch")
    try:
        return validate_password(password)
    except ValueError:
        raise PasswordInputError("invalid") from None


def main():
    parser = argparse.ArgumentParser(description="Explicit HA-local identity provisioning")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    sub.add_parser("owner-status")
    reset = sub.add_parser("reset-password")
    reset.add_argument("--account-id", required=True, type=UUID)
    sub.add_parser("revoke-sessions")
    sub.add_parser("disable-owner")
    sub.add_parser("enable-owner")
    owner = sub.add_parser("bootstrap-owner")
    owner.add_argument("--group-id", required=True, type=UUID)
    owner.add_argument("--username", required=True)
    owner.add_argument("--currency", help="Default currency for new money entries, such as USD. Default: CAD")
    args = parser.parse_args()
    engine = inventory = None
    try:
        engine = make_local_auth_engine(os.environ["BOXTRACK_LOCAL_AUTH_DATABASE_URL"])
        if args.command == "migrate":
            upgrade_local_auth(engine)
            print("Local auth schema upgraded.")
        elif args.command == "owner-status":
            status = owner_status(engine)
            principal = status.principal
            print(f"Local owner: account={principal.account_id}, group={principal.group_id}, "
                  f"username={principal.username}, enabled={status.enabled}")
        elif args.command == "reset-password":
            status = reset_owner_password(engine, account_id=args.account_id, password=_prompt_password())
            print(f"Password reset; all local sessions revoked. Owner enabled={status.enabled}.")
        elif args.command in ("revoke-sessions", "disable-owner", "enable-owner"):
            enabled = {"revoke-sessions": None, "disable-owner": False, "enable-owner": True}[args.command]
            manage_owner_sessions(engine, enabled=enabled)
            print("Local sessions revoked.")
        else:
            if args.currency is not None:
                inventory = _currency_store(args.currency)
            principal = bootstrap_owner(engine, group_id=args.group_id, username=args.username,
                                        password=_prompt_password(), currency=args.currency,
                                        inventory_engine=inventory)
            print(f"Local owner provisioned: account={principal.account_id}, group={principal.group_id}")
        return 0
    except HouseholdSettingsConflict:
        print(str(CurrencyInputError("conflict")), file=sys.stderr)
        return 1
    except (PasswordInputError, CurrencyInputError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception:
        # Database errors/config values must not print secrets in operator logs.
        print("Local identity operation failed. Check mode, database, migration, "
              "existing owner and input; no fallback.", file=sys.stderr)
        return 1
    finally:
        for opened in (engine, inventory):
            if opened is not None:
                opened.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
