"""Explicit operator commands; no automatic migration or default password."""
import argparse
from getpass import getpass
import os
from pathlib import Path
import sys
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine

from .database import make_local_auth_engine, require_local_auth_engine
from .identity import bootstrap_owner
from .sessions import manage_owner_sessions


def upgrade_local_auth(engine: Engine, *, environ=None, revision: str = "head"):
    require_local_auth_engine(engine, environ=environ)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def main():
    parser = argparse.ArgumentParser(description="Explicit HA-local identity provisioning")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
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
        elif args.command in ("revoke-sessions", "disable-owner", "enable-owner"):
            enabled = {"revoke-sessions": None, "disable-owner": False, "enable-owner": True}[args.command]
            manage_owner_sessions(engine, enabled=enabled)
            print("Local sessions revoked.")
        else:
            if not sys.stdin.isatty():
                raise RuntimeError("Interactive terminal required")
            password = getpass("New local password: ")
            if password != getpass("Confirm local password: "):
                raise ValueError("Passwords do not match")
            principal = bootstrap_owner(engine, group_id=args.group_id,
                                        username=args.username, password=password)
            print(f"Local owner provisioned: account={principal.account_id}, group={principal.group_id}")
        return 0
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
