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
    args = parser.parse_args()
    engine = None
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
            principal = bootstrap_owner(engine, group_id=args.group_id,
                                        username=args.username, password=_prompt_password())
            print(f"Local owner provisioned: account={principal.account_id}, group={principal.group_id}")
        return 0
    except PasswordInputError as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception:
        # Database errors/config values must not print secrets in operator logs.
        print("Local identity operation failed. Check mode, database, migration, "
              "existing owner and input; no fallback.", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
