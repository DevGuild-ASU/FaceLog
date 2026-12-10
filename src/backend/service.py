"""Attendance persistence shared by the local API and the current desktop UI."""

import csv
from datetime import datetime

from config import EXPORT_DIR
from data import database


def mark_attendance(name, session_id, session_name, timestamp=None):
    person_id = database.get_person_id_by_name(name)
    if person_id is None:
        return "unknown"
    timestamp = timestamp or datetime.now().isoformat(sep=" ", timespec="seconds")
    if not database.log_attendance(person_id, session_id, timestamp):
        return "already_marked"

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = EXPORT_DIR / f"session_{session_id}.csv"
    empty = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        if empty:
            writer.writerow(["Session", session_name])
            writer.writerow(["Name", "Timestamp"])
        writer.writerow([name, timestamp])
    return "marked"
