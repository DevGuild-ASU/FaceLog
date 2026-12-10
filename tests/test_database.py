from datetime import datetime, timezone
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from data import database


def test_mark_is_unique_per_session(database_path):
    person_id = database.add_person("Ari")
    session_id = database.create_session("Morning")

    assert database.log_attendance(person_id, session_id)
    assert not database.log_attendance(person_id, session_id)
    with sqlite3.connect(database_path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM attendance WHERE person_id=? AND session_id=?",
            (person_id, session_id),
        ).fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO attendance (person_id, session_id) VALUES (?, ?)",
                (person_id, session_id),
            )


def test_created_timestamps_are_local_naive_values(database_path):
    person_id = database.add_person("Ari")
    session_id = database.create_session("Morning")
    assert database.log_attendance(person_id, session_id)

    with sqlite3.connect(database_path) as conn:
        values = [conn.execute(query).fetchone()[0] for query in (
            "SELECT reg_date FROM persons",
            "SELECT start_time FROM sessions",
            "SELECT timestamp FROM attendance",
        )]
    assert all(datetime.fromisoformat(value).tzinfo is None for value in values)


def test_remove_and_reactivate_keeps_attendance(database_path):
    person_id = database.add_person("Ari")
    session_id = database.create_session("Morning")
    database.log_attendance(person_id, session_id)

    assert database.remove_person(person_id)
    assert database.get_person_id_by_name("Ari") is None
    assert database.get_attendance_for_session(session_id)[0][0] == "Ari"
    assert database.add_person("Ari") == person_id
    assert database.get_person_id_by_name("Ari") == person_id


def test_rename_rejects_duplicate_name(database_path):
    first = database.add_person("Ari")
    database.add_person("Bo")

    assert not database.rename_person(first, "Bo")
    assert database.rename_person(first, "Casey")
    assert database.get_person_name_by_id(first) == "Casey"


def test_legacy_migration_backs_up_and_preserves_history(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    old_utc = "2024-01-02 03:04:05"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE persons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                reg_date DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                start_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                end_time DATETIME
            );
            CREATE TABLE attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                person_id INTEGER NOT NULL,
                session_id INTEGER NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.execute("INSERT INTO persons (name, reg_date) VALUES (?, ?)", ("Ari", old_utc))
        conn.execute("INSERT INTO sessions (name, start_time) VALUES (?, ?)", ("Morning", old_utc))
        conn.execute("INSERT INTO attendance (person_id, session_id, timestamp) VALUES (1, 1, ?)", (old_utc,))

    monkeypatch.setattr(database, "DATABASE_PATH", path)
    database.init_db()

    backup = path.with_name("legacy.db.bak")
    assert backup.exists()
    with sqlite3.connect(backup) as conn:
        assert conn.execute("SELECT reg_date FROM persons").fetchone()[0] == old_utc
    assert database.get_person_name_by_id(1) == "Ari"
    assert database.get_session_by_id(1)[1] == "Morning"
    assert database.get_attendance_for_session(1) == [("Ari", old_utc)]
    with sqlite3.connect(path) as conn:
        local_value = conn.execute("SELECT start_time FROM sessions").fetchone()[0]
        local_reg_date = conn.execute("SELECT reg_date FROM persons").fetchone()[0]
    expected = (
        datetime.fromisoformat(old_utc)
        .replace(tzinfo=timezone.utc)
        .astimezone()
        .replace(tzinfo=None)
    )
    assert datetime.fromisoformat(local_value) == expected
    assert datetime.fromisoformat(local_reg_date) == expected

    database.init_db()
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT start_time FROM sessions").fetchone()[0] == local_value
    assert list(tmp_path.glob("legacy.db*.bak")) == [backup]


def test_data_dir_environment_redirects_paths(tmp_path):
    root = Path(__file__).resolve().parents[1]
    snippet = (
        "import sys; sys.path.insert(0, 'src'); import config; "
        "print(config.DATABASE_PATH); print(config.IMAGE_DIR); "
        "print(config.EXPORT_DIR); print(config.FACE_MODEL_PATH)"
    )
    env = dict(__import__("os").environ, FACELOG_DATA_DIR=str(tmp_path))
    result = subprocess.run(
        [sys.executable, "-c", snippet], cwd=root, env=env, text=True,
        capture_output=True, check=True,
    )
    paths = result.stdout.splitlines()
    assert paths == [
        str(tmp_path / "database.db"),
        str(tmp_path / "images"),
        str(tmp_path / "exports"),
        str(tmp_path / "src" / "models" / "face_model.yml"),
    ]
