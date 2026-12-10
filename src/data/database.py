"""SQLite schema and queries for FaceLog."""

from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3

from config import DATABASE_PATH


SCHEMA_VERSION = 1


@contextmanager
def get_connection():
    """Yield a transaction-scoped connection and always close it."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _backup_path():
    path = DATABASE_PATH.with_name(f"{DATABASE_PATH.name}.bak")
    if path.exists():
        path = DATABASE_PATH.with_name(
            f"{DATABASE_PATH.name}.{datetime.now():%Y%m%d%H%M%S%f}.bak"
        )
    return path


def _local_time_from_utc(value):
    if not value:
        return value
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    timestamp = timestamp.astimezone().replace(tzinfo=None)
    precision = "microseconds" if timestamp.microsecond else "seconds"
    return timestamp.isoformat(sep=" ", timespec=precision)


def _migrate_utc_timestamps(conn):
    for table, column in (("persons", "reg_date"), ("sessions", "start_time")):
        for row_id, value in conn.execute(f"SELECT id, {column} FROM {table}"):
            local_value = _local_time_from_utc(value)
            if local_value != value:
                conn.execute(
                    f"UPDATE {table} SET {column} = ? WHERE id = ?",
                    (local_value, row_id),
                )


def init_db():
    """Create or migrate the database, backing up legacy data before changes."""
    with get_connection() as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        has_existing_schema = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name IN "
            "('persons', 'sessions', 'attendance') LIMIT 1"
        ).fetchone()
        if version < SCHEMA_VERSION and has_existing_schema:
            backup = sqlite3.connect(_backup_path())
            try:
                conn.backup(backup)
            finally:
                backup.close()

        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""CREATE TABLE IF NOT EXISTS persons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            reg_date DATETIME DEFAULT (datetime('now', 'localtime')),
            removed INTEGER NOT NULL DEFAULT 0
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            start_time DATETIME DEFAULT (datetime('now', 'localtime')),
            end_time DATETIME
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER NOT NULL,
            session_id INTEGER NOT NULL,
            timestamp DATETIME DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (person_id) REFERENCES persons(id),
            FOREIGN KEY (session_id) REFERENCES sessions(id)
        )""")

        person_columns = {row[1] for row in conn.execute("PRAGMA table_info(persons)")}
        if "removed" not in person_columns:
            conn.execute("ALTER TABLE persons ADD COLUMN removed INTEGER NOT NULL DEFAULT 0")

        if version < SCHEMA_VERSION:
            _migrate_utc_timestamps(conn)
        conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS
            idx_attendance_person_session ON attendance (person_id, session_id)""")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _now():
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def add_person(name):
    """Create or reactivate a person; return their ID or None if active already."""
    name = name.strip()
    with get_connection() as conn:
        try:
            cursor = conn.execute(
                "INSERT INTO persons (name, reg_date) VALUES (?, ?)", (name, _now())
            )
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            row = conn.execute(
                "SELECT id, removed FROM persons WHERE name = ?", (name,)
            ).fetchone()
            if not row or not row[1]:
                return None
            conn.execute(
                "UPDATE persons SET removed = 0, reg_date = ? WHERE id = ?",
                (_now(), row[0]),
            )
            return row[0]


def reactivate_person(person_id):
    with get_connection() as conn:
        cursor = conn.execute("UPDATE persons SET removed = 0 WHERE id = ?", (person_id,))
        return cursor.rowcount > 0


def rename_person(person_id, name):
    """Rename an active person, returning False for a conflict or missing ID."""
    name = name.strip()
    if not name:
        return False
    try:
        with get_connection() as conn:
            cursor = conn.execute(
                "UPDATE persons SET name = ? WHERE id = ? AND removed = 0",
                (name, person_id),
            )
            return cursor.rowcount > 0
    except sqlite3.IntegrityError:
        return False


def remove_person(person_id):
    """Mark an active person as removed without changing attendance history."""
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE persons SET removed = 1 WHERE id = ? AND removed = 0", (person_id,)
        )
        return cursor.rowcount > 0


def get_person_id_by_name(name, include_removed=False):
    clause = "" if include_removed else " AND removed = 0"
    with get_connection() as conn:
        row = conn.execute(
            f"SELECT id FROM persons WHERE name = ?{clause}", (name,)
        ).fetchone()
        return row[0] if row else None


def get_person_name_by_id(person_id, include_removed=False):
    clause = "" if include_removed else " AND removed = 0"
    with get_connection() as conn:
        row = conn.execute(
            f"SELECT name FROM persons WHERE id = ?{clause}", (person_id,)
        ).fetchone()
        return row[0] if row else None


def get_all_persons(include_removed=False):
    clause = "" if include_removed else " WHERE removed = 0"
    with get_connection() as conn:
        return conn.execute(
            f"SELECT id, name FROM persons{clause} ORDER BY id"
        ).fetchall()


def create_session(name):
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO sessions (name, start_time) VALUES (?, ?)", (name, _now())
        )
        return cursor.lastrowid


def end_session(session_id):
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE sessions SET end_time = ? WHERE id = ? AND end_time IS NULL",
            (_now(), session_id),
        )
        return cursor.rowcount > 0


def log_attendance(person_id, session_id, timestamp=None):
    """Insert one mark per person and session; return whether it was inserted."""
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO attendance (person_id, session_id, timestamp) "
            "VALUES (?, ?, ?)",
            (person_id, session_id, timestamp or _now()),
        )
        return cursor.rowcount == 1


def get_attendance_for_session(session_id):
    with get_connection() as conn:
        return conn.execute("""
            SELECT p.name, a.timestamp
            FROM attendance a JOIN persons p ON a.person_id = p.id
            WHERE a.session_id = ? ORDER BY a.timestamp
        """, (session_id,)).fetchall()


def get_session_by_id(session_id):
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, name, start_time, end_time FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()


def get_all_sessions():
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, name, start_time, end_time FROM sessions "
            "ORDER BY start_time DESC"
        ).fetchall()
