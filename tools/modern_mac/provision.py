"""Offline operator steps for the synthetic Mac project; no web bootstrap."""
import argparse
import sys

from services.boxtrack_local_auth.administration import OwnerNotFound, owner_status, reset_owner_password
from services.boxtrack_local_auth.identity import bootstrap_owner
from services.boxtrack_local_auth.provision import _prompt_password, upgrade_local_auth
from services.boxtrack_persistence.migrate import upgrade

from .fixture import GROUP, seed_once
from .diagnostics import check_connection, failure_summary, inspect_connection
from .runtime import check_ready, engines


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["prepare", "bootstrap", "status", "reset-password", "diagnose"])
    parser.add_argument("--existing", action="store_true", help="Require persisted installation")
    args = parser.parse_args()
    auth = inventory = None
    stage = 'database configuration'
    try:
        auth, inventory = engines()
        if args.command == "diagnose":
            auth_ok = inspect_connection(auth, "Authentication database")
            inventory_ok = inspect_connection(inventory, "Inventory database")
            return 0 if auth_ok and inventory_ok else 1
        if args.command == "prepare":
            stage = "authentication database connection"
            check_connection(auth)
            stage = "inventory database connection"
            check_connection(inventory)
            stage = "authentication schema migration"
            upgrade_local_auth(auth)
            stage = "inventory schema migration"
            upgrade(inventory)
            stage = "owner verification"
            try:
                owner = owner_status(auth)
            except OwnerNotFound:
                owner = None
            if owner is None and args.existing:
                raise RuntimeError("Existing installation owner missing")
            if owner is not None and owner.principal.group_id != GROUP:
                raise RuntimeError("Not the synthetic household")
            stage = 'synthetic inventory initialization'
            seed_once(inventory, allow_new=owner is None and not args.existing)
            if owner is None:
                print("Synthetic fixture prepared; explicit owner provisioning required.")
                return 3
            stage = 'readiness verification'
            check_ready(auth, inventory)
            print("Existing synthetic inventory and owner verified.")
        elif args.command == "bootstrap":
            stage = "interactive owner bootstrap"
            try:
                owner_status(auth)
            except OwnerNotFound:
                seed_once(inventory, allow_new=False)
                principal = bootstrap_owner(auth, group_id=GROUP, username="owner",
                                            password=_prompt_password())
                print(f"Local preview owner created: {principal.username}")
            else:
                raise RuntimeError("Owner already exists; use reset-password")
        elif args.command == "status":
            stage = "owner and inventory status"
            owner = check_ready(auth, inventory)
            print(f"Username: {owner.principal.username}; enabled: {owner.enabled}")
        else:
            stage = "interactive password recovery"
            owner = check_ready(auth, inventory)
            reset_owner_password(auth, account_id=owner.principal.account_id,
                                 password=_prompt_password())
            print("Preview password changed; all preview sessions revoked.")
        return 0
    except Exception as error:
        # No exception messages/URLs/credentials from database drivers.
        print(failure_summary(stage, error), file=sys.stderr)
        return 1
    finally:
        if auth is not None:
            auth.dispose()
        if inventory is not None:
            inventory.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
