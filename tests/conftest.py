import sys
from pathlib import Path

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from data import database


@pytest.fixture
def database_path(tmp_path, monkeypatch):
    path = tmp_path / "database.db"
    monkeypatch.setattr(database, "DATABASE_PATH", path)
    database.init_db()
    return path
