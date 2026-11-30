"""SQLite schema and connection helper.

Owner: Muddabir Masood (branch muddabir/scenario-manager-integration).
Sprint 3 adds real timestamps, lab state, SSH info, validation results and a
submissions table. Older Sprint 2 databases are upgraded in place.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "dne.db"


def db_path() -> Path:
    return Path(os.environ.get("DNE_DB_PATH", str(DEFAULT_DB_PATH)))


@contextmanager
def connect():
    conn = sqlite3.connect(db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        with conn:  # commit on success, roll back on error
            yield conn
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS scenarios (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    problem_description TEXT NOT NULL,
    fault_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY,
    scenario_id INTEGER NOT NULL,
    student_name TEXT NOT NULL,
    status TEXT NOT NULL,
    due_date TEXT,
    FOREIGN KEY (scenario_id) REFERENCES scenarios(id)
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    assignment_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    last_activity TEXT,
    elapsed TEXT,
    ssh_host TEXT,
    ssh_port INTEGER,
    validation_status TEXT,
    FOREIGN KEY (assignment_id) REFERENCES assignments(id)
);

CREATE TABLE IF NOT EXISTS progress_events (
    id INTEGER PRIMARY KEY,
    attempt_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (attempt_id) REFERENCES attempts(id)
);

CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY,
    attempt_id INTEGER NOT NULL,
    root_cause TEXT NOT NULL,
    fix_applied TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    FOREIGN KEY (attempt_id) REFERENCES attempts(id)
);
"""

# Columns added in Sprint 3 (name, SQL type/default). Added to older databases too.
NEW_COLUMNS = {
    "assignments": [("created_at", "TEXT")],
    "attempts": [
        ("created_at", "TEXT"),
        ("started_at", "TEXT"),
        ("last_activity_at", "TEXT"),
        ("completed_at", "TEXT"),
        ("lab_state", "TEXT NOT NULL DEFAULT 'not_created'"),
        ("ssh_user", "TEXT"),
        ("ssh_password", "TEXT"),
        ("validation_message", "TEXT"),
        ("validation_details", "TEXT"),
        ("validation_checked_at", "TEXT"),
        ("validation_count", "INTEGER NOT NULL DEFAULT 0"),
    ],
    "progress_events": [("created_at", "TEXT")],
}

DNS_SCENARIO = (
    1,
    "DNS Resolution Failure",
    "Beginner",
    "Users can reach the internal web server by IP address, but web.dne.local does not resolve.",
    "dns_client_misconfiguration",
)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    for table, columns in NEW_COLUMNS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, decl in columns:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        _ensure_columns(conn)
        if conn.execute("SELECT COUNT(*) AS n FROM scenarios").fetchone()["n"] == 0:
            conn.execute(
                "INSERT INTO scenarios (id, title, difficulty, problem_description, fault_type) VALUES (?, ?, ?, ?, ?)",
                DNS_SCENARIO,
            )
        # Optional demo assignment (no fake attempt): DNE_SEED_DEMO=1
        if os.environ.get("DNE_SEED_DEMO") == "1":
            if conn.execute("SELECT COUNT(*) AS n FROM assignments").fetchone()["n"] == 0:
                conn.execute(
                    "INSERT INTO assignments (scenario_id, student_name, status, due_date) VALUES (1, 'Demo Student', 'assigned', 'Sprint 3 Demo')"
                )
