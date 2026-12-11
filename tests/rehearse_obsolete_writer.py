"""Model an obsolete inventory writer with direct SQL, not today's gate.

Called only in the fresh CI restore project, before its app is started.
The temporary account has the same inventory-schema grant as a legacy
runtime. No actual historical image or production credentials are used.
"""
import os
import re
import secrets
import select
import subprocess
import time

# Keep the password in a private client option file in the disposable
# DB container. Send the password and SQL via stdin, never argv or logs.
LEGACY_CLIENT = """set -eu
umask 077
IFS= read -r password
opts=$(mktemp)
trap 'rm -f "$opts"' EXIT
printf '[client]\\nuser=boxtrack_obsolete_ci\\npassword=%s\\nprotocol=tcp\\nhost=127.0.0.1\\n' "$password" > "$opts"
unset password
mariadb --defaults-extra-file="$opts" --batch --skip-column-names --unbuffered --skip-reconnect boxtrack_inventory
"""
ACCOUNT = "'boxtrack_obsolete_ci'@'127.0.0.1'"
GROUP = "018f0000000070008000000000000200"
FLOUR = "018f0000000070008000000000000205"


def line(process):
    # stdout is unbuffered. Fail explicitly rather than hang if the
    # connection or its SQL statement unexpectedly fails.
    if not select.select([process.stdout], [], [], 15)[0]:
        raise RuntimeError("Obsolete writer did not return a SQL result")
    value = process.stdout.readline().decode("ascii").strip()
    if not value:
        raise RuntimeError("Obsolete writer returned no SQL result")
    return value


def send(process, statement):
    process.stdin.write(statement.encode("ascii") + b"\n")
    process.stdin.flush()


def verify_fencing(project, compose, sql, dump, baseline):
    if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("CI") != "true"
            or not re.fullmatch(r"boxtrack-measured-[a-f0-9]{16}-restore", project)):
        raise RuntimeError("Disposable restored measured project only")
    secret = secrets.token_hex(32)

    def admin(statement):
        return sql(project, "mariadb", "--batch", "--skip-column-names",
                   data=statement.encode("ascii")).decode("ascii").strip()

    args = compose(project) + ["exec", "-T", "db", "bash", "-c", LEGACY_CLIENT]

    def fresh():
        return subprocess.run(args, input=(secret + "\nSELECT 1;\n").encode("ascii"),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)

    def denied(result, codes):
        # A real server auth rejection, not an arbitrary nonzero exit.
        assert result.returncode != 0
        assert any(re.search(rb"ERROR " + str(code).encode() + rb"\b", result.stderr)
                   for code in codes), "Expected explicit database authentication denial"

    assert admin("SELECT COUNT(*) FROM mysql.user WHERE User='boxtrack_obsolete_ci';") == "0"
    admin("CREATE USER " + ACCOUNT + " IDENTIFIED BY '" + secret + "'; "
          "GRANT ALL PRIVILEGES ON boxtrack_inventory.* TO " + ACCOUNT + ";")
    process = None
    try:
        control = fresh()
        assert control.returncode == 0 and control.stdout.strip() == b"1"
        process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, bufsize=0)
        send(process, secret)
        send(process, "SELECT CONNECTION_ID();")
        connection_id = line(process)
        assert connection_id.isdecimal()
        assert admin("SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE ID="
                     + connection_id + " AND USER='boxtrack_obsolete_ci';") == "1"
        # The admission marker alone cannot stop an obsolete DB client.
        # Demonstrate a real uncommitted measured-row change; never commit.
        send(process, "START TRANSACTION; UPDATE placements SET quantity=quantity+1 "
             "WHERE group_id='" + GROUP + "' AND id='" + FLOUR + "' AND quantity_unit='g'; "
             "SELECT ROW_COUNT();")
        assert line(process) == "1", "Obsolete writer must demonstrate actual write capability"
        print("Verified pre-admission SQL writer could change measured stock inside a transaction.", flush=True)

        # Locking prevents a new login, but does not end existing sessions.
        admin("ALTER USER " + ACCOUNT + " ACCOUNT LOCK;")
        denied(fresh(), (4151, 1045))
        send(process, "SELECT CONNECTION_ID();")
        assert line(process) == connection_id
        print("Verified locked account rejects reconnect but existing session remains live.", flush=True)

        admin("KILL CONNECTION " + connection_id + ";")
        # The open writer may still be holding a socket locally. Try to
        # commit using that connection (automatic reconnect is disabled).
        try:
            send(process, "COMMIT;")
        except BrokenPipeError:
            pass
        _, error = process.communicate(timeout=20)
        assert process.returncode != 0, "Terminated obsolete writer unexpectedly succeeded"
        assert re.search(rb"ERROR (2006|2013)\b", error), "Expected explicit connection loss"
        for _ in range(30):
            if admin("SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE USER='boxtrack_obsolete_ci';") == "0":
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Obsolete writer sessions remain")
        admin("DROP USER " + ACCOUNT + ";")
        denied(fresh(), (1045,))
        # Account/privilege DDL lives outside the backed-up schemas; the
        # killed transaction must roll back without changing any domain row.
        assert dump(project) == baseline, "Fencing changed restored database state"
        print("Verified old sessions terminated, transaction rolled back, credential removed and complete logical state unchanged.", flush=True)
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.communicate(timeout=10)
        admin("DROP USER IF EXISTS " + ACCOUNT + ";")
