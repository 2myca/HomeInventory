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


def upgrade_local_auth(engine: Engine, *, environ=None):
    require_local_auth_engine(engine, environ=environ)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def main():
    parser = argparse.ArgumentParser(description="Explicit HA-local identity provisioning")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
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
