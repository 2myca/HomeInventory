"""Safe connection probes and failure classification for synthetic preview only."""
import time
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

# Do not retry authorization, missing schemas, DDL or arbitrary SQL failures.
TRANSIENT_CONNECTION_CODES = frozenset({2002, 2003, 2006, 2013})
HINTS = {
    1044: "Database permission denied; check matching synthetic user grants.",
    1045: "Database authentication denied; check matching preview credentials and volume.",
    1049: "Expected database missing; check initialization of the isolated volume.",
    1142: "Database operation denied; check synthetic schema grants.",
    1146: "Expected table missing; inspect the migration stage.",
    2002: "Database socket or connection unavailable.",
    2003: "Database TCP connection unavailable; check shared network namespace.",
    2006: "Database connection closed.",
    2013: "Database connection lost.",
}


def database_code(error):
    """Only numeric driver error codes, never SQL, DSNs, parameters or messages."""
    if not isinstance(error, DBAPIError):
        return None
    args = getattr(error.orig, "args", ())
    code = args[0] if args else None
    return code if type(code) is int and 0 < code <= 65535 else None


def failure_summary(stage, error):
    code = database_code(error)
    category = "database error" if isinstance(error, DBAPIError) else type(error).__name__
    suffix = f"; MariaDB code {code}" if code is not None else ""
    hint = HINTS.get(code, "Inspect this provisioning stage; no automatic reset.")
    return f"Modern Mac provisioning failed at {stage} ({category}{suffix}). {hint}"


def check_connection(engine, *, attempts=6, delay=2, sleep=time.sleep):
    """Read-only SQL probe. Retry only known transport failures before migrations."""
    for attempt in range(attempts):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1")).scalar_one()
            return
        except DBAPIError as error:
            if database_code(error) not in TRANSIENT_CONNECTION_CODES or attempt + 1 == attempts:
                raise
            sleep(delay)


def inspect_connection(engine, name, *, report=print):
    """Check one schema independently; no DDL, mutation, grants or secret output."""
    try:
        check_connection(engine, attempts=1)
    except Exception as error:
        report(failure_summary(f"{name} connection", error))
        return False
    report(f"{name}: authenticated TCP connection OK.")
    try:
        with engine.connect() as connection:
            exists = connection.execute(text(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_name = 'alembic_version'"
            )).scalar_one()
        report(f"{name}: migration version table " + ("present." if exists else "not present (possibly first run)."))
        return True
    except Exception as error:
        report(failure_summary(f"{name} schema inspection", error))
        return False
