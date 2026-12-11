"""CI-only offline logical restore into a second isolated measured project.

Neither schema is restored over the source volume. No real user data, remote
Docker context, caller-selected SQL destination or production restore command.
"""
import os
import re
import subprocess
import time
import urllib.error

from smoke_measured_mac import PASSWORD, ROOT, STATE, open_request
from rehearse_obsolete_writer import verify_fencing

GROUP = "018f0000-0000-7000-8000-000000000200"
API = "/api/boxtrack/v2/groups/" + GROUP
SCHEMAS = ("boxtrack_inventory", "boxtrack_local_auth")
# The root credential remains in the container. Do not print dump content,
# credentials, cookie values, SQL errors or command stderr.
SQL_CLIENT = """set -eu
umask 077
opts=$(mktemp)
trap 'rm -f "$opts"' EXIT
printf '[client]\\nuser=root\\npassword=%s\\nprotocol=socket\\nsocket=/run/mysqld/mysqld.sock\\n' "$(cat /run/secrets/root-password)" > "$opts"
command=$1
shift
"$command" --defaults-extra-file="$opts" "$@"
"""


def run(args, *, data=None, capture=False):
    result = subprocess.run(args, cwd=ROOT, input=data, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False)
    if result.returncode:
        # Compose commands have fixed project/file arguments; report their
        # operation only. Never log SQL data, credentials or driver errors.
        operation = args[8] if args[:2] == ["docker", "compose"] else args[1]
        raise RuntimeError("Rehearsal command failed: " + operation
                           + " (exit " + str(result.returncode) + ")")
    return result.stdout if capture else None


def compose(project):
    return ["docker", "compose", "--env-file", "/dev/null", "--project-name", project,
            "-f", "deploy/modern-mac/compose.measured.yml"]


def sql(project, command, *args, data=None):
    return run(compose(project) + ["exec", "-T", "db", "bash", "-c", SQL_CLIENT,
                                    "restore-rehearsal", command, *args],
               data=data, capture=True)


def dump(project):
    # Deterministic logical DDL and one INSERT per row, ordered by primary
    # key; includes migration tables, binary data, constraints and next IDs.
    # Both schemas are quiescent; a single transactional snapshot is used.
    return sql(project, "mariadb-dump", "--single-transaction", "--skip-comments",
               "--skip-dump-date", "--order-by-primary", "--skip-extended-insert",
               "--hex-blob", "--routines", "--events", "--triggers",
               "--databases", *SCHEMAS)


def read(request, path):
    return request(API + path)["data"]


def snapshot(request):
    stock = sorted(read(request, "/stock"), key=lambda row: row["details"]["placementId"])
    events = [read(request, "/production-events/" + row["id"])
              for row in read(request, "/production-events")]
    assert events, "No production history to restore"
    events.sort(key=lambda row: row["id"])
    for event in events:
        for row in event["outputs"]:
            assert read(request, "/stock-lots/" + row["lotId"] + "/producer") == event
    recipes = sorted(read(request, "/production-recipes"), key=lambda row: row["id"])
    revisions = [read(request, "/production-recipes/" + row["id"] +
                      "/revisions/" + str(row["version"])) for row in recipes]
    catalogue = sorted(read(request, "/catalogue-items"), key=lambda row: row["id"])
    locations = sorted(read(request, "/locations"), key=lambda row: row["id"])
    return {"stock": stock, "events": events, "recipes": recipes, "revisions": revisions,
            "catalogue": catalogue, "locations": locations}


def replay_original(request, before):
    events = [event for event in before["events"]
              if any(row["batchCode"] == "CI-BREAD" for row in event["outputs"])]
    assert len(events) == 1
    event = events[0]
    body = {"recipe": event["recipe"],
            "inputs": [{key: row[key] for key in ("placementId", "version", "quantity")}
                       for row in event["inputs"]],
            "outputs": [{key: row[key] for key in ("itemId", "quantity", "containerId",
                         "locationId", "purpose", "producedOn", "expiresOn", "batchCode")}
                        for row in event["outputs"]]}
    result = request(API + "/production-events", "POST", body, 201,
                     {"Idempotency-Key": "measured-production"})["data"]
    assert result == event, "Restored receipt did not return original event"
    assert snapshot(request) == before, "Receipt replay changed restored stock/history"


def ready(request):
    for _ in range(60):
        try:
            assert request("/healthz") == {"status": "ready", "mode": "synthetic-measured-mac"}
            return
        except (urllib.error.URLError, OSError, AssertionError):
            time.sleep(2)
    raise RuntimeError("Restored app did not become ready over trusted TLS")


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("CI") != "true":
        raise RuntimeError("Disposable GitHub runner only")
    if not os.environ.get("DOCKER_HOST", "unix://local").startswith("unix://"):
        raise RuntimeError("Refusing remote Docker host")
    context = run(["docker", "context", "show"], capture=True).decode().strip()
    endpoint = run(["docker", "context", "inspect", context, "--format",
                    "{{.Endpoints.docker.Host}}"], capture=True).decode().strip()
    if not endpoint.startswith("unix://"):
        raise RuntimeError("Refusing remote Docker context")
    if ((ROOT / ".local").is_symlink() or STATE.is_symlink() or
            (ROOT / ".local/boxtrack-modern").exists()):
        raise RuntimeError("Refusing non-isolated state")
    for name in ("project-id", "root-password", "inventory-password", "auth-password",
                 "tls.crt", "tls.key", "ca.crt", "initialized"):
        path = STATE / name
        if not path.is_file() or path.is_symlink():
            raise RuntimeError("Measured fixture state missing or symlinked")
    identity = (STATE / "project-id").read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{16}", identity):
        raise RuntimeError("Invalid measured project identity")
    source = "boxtrack-measured-" + identity
    target = source + "-restore"
    source_volume = source + "_modern-db"
    target_volume = target + "_modern-db"
    volumes = run(["docker", "volume", "ls", "--format", "{{.Name}}"], capture=True).decode().splitlines()
    if source_volume not in volumes or target_volume in volumes:
        raise RuntimeError("Source volume missing or restore destination already exists")
    if run(compose(target) + ["ps", "-aq"], capture=True).strip():
        raise RuntimeError("Restore project already exists")
    request = open_request()
    ready(request)
    owner = request("/api/local-auth/v1/login", "POST", {"username": "owner", "password": PASSWORD})
    assert owner["groupId"] == GROUP
    before = snapshot(request)
    assert any(row["details"]["quantity"]["unit"] == "g" for row in before["stock"])
    print("Captured authorized stock, production, revisions and producer readbacks.", flush=True)

    # Stop writers before backup across both schemas. Keep the source volume
    # intact and release the loopback port before starting the second project.
    run(compose(source) + ["stop", "app"])
    backup = dump(source)
    assert backup and all(schema.encode() in backup for schema in SCHEMAS)
    run(compose(source) + ["stop", "db"])
    print("Captured offline logical backup; source volume retained.", flush=True)
    try:
        run(compose(target) + ["up", "-d", "--wait", "--wait-timeout", "180", "db"])
        sql(target, "mariadb", data=backup)
        run(compose(target) + ["exec", "-T", "db", "bash", "-s", "--", "prepare"],
            data=(ROOT / "deploy/modern-mac/init-auth.sh").read_bytes())
        # Exact SQL comparison BEFORE app startup, session refresh or migration.
        restored = dump(target)
        if backup != restored:
            # Show only non-sensitive structural progress, never dump contents.
            raise AssertionError("Restored logical schema/row dump differs")
        print("Verified identical schema and ordered row dump for both databases.", flush=True)
        verify_fencing(target, compose, sql, dump, restored)

        # Use the same current build, but no bootstrap, migrations or reseed.
        run(compose(target) + ["build", "app"])
        run(compose(target) + ["run", "--rm", "--no-deps", "-T", "app",
                               "python", "-m", "tools.modern_mac.provision", "status"])
        run(compose(target) + ["up", "-d", "--no-build", "app"])
        ready(request)
        # The session token issued before backup remains valid in the restored
        # synthetic identity store; never expose it in logs.
        restored_owner = request("/api/local-auth/v1/session")
        assert restored_owner["groupId"] == GROUP and restored_owner["accountId"] == owner["accountId"]
        assert snapshot(request) == before, "Restored API readback differs"
        replay_original(request, before)
        # Current gated v1 API must reject both reads and writes after restore.
        legacy = "/api/boxtrack/v1/groups/" + GROUP
        request(legacy + "/catalogue-items", expected=503)
        request(legacy + "/catalogue-items", "POST", {"name": "Denied legacy writer"},
                503, {"Idempotency-Key": "restore-deny-legacy"})
        request("/api/boxtrack/v2/groups/018f0000-0000-7000-8000-000000000100/catalogue-items",
                expected=404)
        assert snapshot(request) == before
        # Fresh password login proves restored credentials, not just a copied
        # session. No owner reset or synthetic reseeding.
        fresh = open_request()
        fresh_owner = fresh("/api/local-auth/v1/login", "POST", {"username": "owner", "password": PASSWORD})
        assert fresh_owner["groupId"] == GROUP and fresh_owner["accountId"] == owner["accountId"]
        assert snapshot(fresh) == before
        print("Verified restored authentication, canonical stock, lineage, receipt replay and gated v1 denial.", flush=True)
    finally:
        # Never use -v, volume rm, or touch the source volume. Both are
        # disposable runner volumes; workflow teardown stops source too.
        run(compose(target) + ["down"])
    print("Restore rehearsal complete; both database volumes retained for runner lifetime.", flush=True)


if __name__ == "__main__":
    main()
