import csv
import io

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend import api, service
from data import database


class FakeFaceManager:
    boxes = [(0, 0, 24, 24)]

    def detect_faces(self, frame):
        return self.boxes

    def get_face_roi(self, frame, box):
        return frame[box[1]:box[3], box[0]:box[2]]

    def recognize_face(self, face):
        return "Ari", 35.0

    def register_person(self, name, crops):
        return database.add_person(name)

    def remove_person(self, person_id):
        return database.remove_person(person_id)


@pytest.fixture
def client(database_path, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "EXPORT_DIR", tmp_path / "exports")
    manager = FakeFaceManager()
    with TestClient(api.create_app(manager), base_url="http://127.0.0.1") as test_client:
        test_client.headers.update({api.CLIENT_HEADER: api.CLIENT_HEADER_VALUE})
        yield test_client, manager


def _png():
    ok, encoded = cv2.imencode(".png", np.zeros((24, 24, 3), dtype=np.uint8))
    assert ok
    return encoded.tobytes()


def _registration_files(count=10):
    return [
        ("frames", (f"frame-{index}.png", _png(), "image/png"))
        for index in range(count)
    ]


def test_missing_client_header_is_rejected():
    with TestClient(api.create_app(FakeFaceManager()), base_url="http://127.0.0.1") as test_client:
        assert test_client.get("/health").status_code == 403


def test_nonlocal_host_is_rejected(client):
    test_client, _ = client
    response = test_client.get("/health", headers={"Host": "example.com", api.CLIENT_HEADER: api.CLIENT_HEADER_VALUE})
    assert response.status_code == 403


def test_registration_requires_enough_samples(client):
    test_client, _ = client
    response = test_client.post(
        "/people", data={"name": "Ari"}, files=_registration_files(count=2)
    )
    assert response.status_code == 422
    assert "at least" in response.json()["detail"]


def test_registration_rejects_samples_with_multiple_faces(client):
    test_client, manager = client
    manager.boxes = [(0, 0, 12, 12), (12, 12, 24, 24)]
    response = test_client.post(
        "/people", data={"name": "Ari"}, files=_registration_files()
    )
    assert response.status_code == 422
    assert "exactly one face" in response.json()["detail"]


def test_duplicate_person_name_is_rejected(client):
    test_client, _ = client
    database.add_person("Ari")
    response = test_client.post(
        "/people", data={"name": "Ari"}, files=_registration_files()
    )
    assert response.status_code == 409


def test_session_start_stop_and_history(client):
    test_client, _ = client
    created = test_client.post("/sessions", json={"name": "Morning"})
    assert created.status_code == 201
    session = created.json()
    assert session["name"] == "Morning"
    assert session["end_time"] is None
    assert test_client.get("/sessions").json()[0]["id"] == session["id"]
    assert test_client.get(f"/sessions/{session['id']}/attendance").json() == []
    assert test_client.post(f"/sessions/{session['id']}/stop").status_code == 204
    assert test_client.post(f"/sessions/{session['id']}/stop").status_code == 409


def test_recognition_marks_once_and_exports_csv(client):
    test_client, _ = client
    person_id = database.add_person("Ari")
    session_id = database.create_session("Morning")
    frame = ("frame.png", _png(), "image/png")

    first = test_client.post("/recognize", data={"session_id": session_id}, files={"frame": frame})
    second = test_client.post("/recognize", data={"session_id": session_id}, files={"frame": frame})

    assert first.json()["faces"][0]["status"] == "marked"
    assert second.json()["faces"][0]["status"] == "already_marked"
    assert len(database.get_attendance_for_session(session_id)) == 1
    with (service.EXPORT_DIR / f"session_{session_id}.csv").open(encoding="utf-8") as file:
        rows = list(csv.reader(file))
    assert rows[2][0] == "Ari"
    assert database.get_person_name_by_id(person_id) == "Ari"


def test_export_csv_is_built_from_database(client):
    test_client, _ = client
    person_id = database.add_person("Ari")
    session_id = database.create_session("Morning")
    database.log_attendance(person_id, session_id, "2026-01-02 03:04:05")

    response = test_client.get(f"/sessions/{session_id}/export.csv")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert f'session_{session_id}.csv' in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows == [["Session", "Morning"], ["Name", "Timestamp"], ["Ari", "2026-01-02 03:04:05"]]


def test_person_rename_and_remove_keep_history(client):
    test_client, _ = client
    person_id = database.add_person("Ari")
    session_id = database.create_session("Morning")
    database.log_attendance(person_id, session_id)

    renamed = test_client.patch(f"/people/{person_id}", json={"name": "Casey"})
    removed = test_client.delete(f"/people/{person_id}")

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Casey"
    assert removed.status_code == 204
    assert test_client.get("/people").json() == []
    assert database.get_attendance_for_session(session_id)[0][0] == "Casey"
