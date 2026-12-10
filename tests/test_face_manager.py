import numpy as np

import face.face_manager as face_manager
from data import database


class FakeRecognizer:
    def __init__(self):
        self.labels = None

    def train(self, images, labels):
        self.labels = labels.tolist()

    def save(self, path):
        from pathlib import Path

        Path(path).write_text("trained", encoding="utf-8")


def test_removal_retrains_and_deletes_only_removed_samples(tmp_path, database_path, monkeypatch):
    first_id = database.add_person("Ari")
    remaining_id = database.add_person("Bo")
    first_dir = tmp_path / "images" / str(first_id)
    remaining_dir = tmp_path / "images" / str(remaining_id)
    first_dir.mkdir(parents=True)
    remaining_dir.mkdir(parents=True)
    (first_dir / "frame.jpg").write_bytes(b"face")
    (remaining_dir / "frame.jpg").write_bytes(b"face")
    model_path = tmp_path / "src" / "models" / "face_model.yml"
    monkeypatch.setattr(face_manager, "IMAGE_DIR", tmp_path / "images")
    monkeypatch.setattr(face_manager, "FACE_MODEL_PATH", model_path)
    monkeypatch.setattr(
        face_manager.cv2,
        "imread",
        lambda *_args: np.zeros((100, 100), dtype=np.uint8),
    )
    manager = face_manager.FaceManager.__new__(face_manager.FaceManager)
    recognizer = FakeRecognizer()
    manager.recognizer = recognizer
    database.log_attendance(first_id, database.create_session("Morning"))

    assert manager.remove_person(first_id)

    assert not first_dir.exists()
    assert remaining_dir.exists()
    assert model_path.read_text(encoding="utf-8") == "trained"
    assert recognizer.labels == [remaining_id]
    assert database.get_person_name_by_id(first_id) is None
    assert database.get_person_name_by_id(first_id, include_removed=True) == "Ari"


def test_removing_last_person_resets_model_and_keeps_database_row(
    tmp_path, database_path, monkeypatch
):
    person_id = database.add_person("Ari")
    person_dir = tmp_path / "images" / str(person_id)
    person_dir.mkdir(parents=True)
    (person_dir / "frame.jpg").write_bytes(b"face")
    model_path = tmp_path / "src" / "models" / "face_model.yml"
    model_path.parent.mkdir(parents=True)
    model_path.write_text("old model", encoding="utf-8")
    monkeypatch.setattr(face_manager, "IMAGE_DIR", tmp_path / "images")
    monkeypatch.setattr(face_manager, "FACE_MODEL_PATH", model_path)
    manager = face_manager.FaceManager.__new__(face_manager.FaceManager)
    manager.recognizer = FakeRecognizer()

    assert manager.remove_person(person_id)

    assert not person_dir.exists()
    assert not model_path.exists()
    assert database.get_all_persons() == []
    assert database.get_all_persons(include_removed=True) == [(person_id, "Ari")]


def test_real_detector_model_loads_without_a_webcam(tmp_path, monkeypatch):
    monkeypatch.setattr(face_manager, "FACE_MODEL_PATH", tmp_path / "missing.yml")

    manager = face_manager.FaceManager()

    assert manager.face_net is not None
