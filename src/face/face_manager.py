"""OpenCV face detection, recognition, registration, and model training."""

from pathlib import Path
import shutil
import threading

import cv2
import numpy as np

from config import (
    DNN_CAFFEMODEL_PATH,
    DNN_CONFIDENCE,
    DNN_PROTOTXT_PATH,
    FACE_MODEL_PATH,
    FACE_SIZE,
    IMAGE_DIR,
    MIN_FACE_SAMPLES,
    RECOGNITION_CONFIDENCE,
)
from data import database


VISION_LOCK = threading.RLock()


class FaceManager:
    def __init__(self):
        with VISION_LOCK:
            self.face_net = cv2.dnn.readNetFromCaffe(
                str(DNN_PROTOTXT_PATH), str(DNN_CAFFEMODEL_PATH)
            )
            self.recognizer = cv2.face.LBPHFaceRecognizer_create()
            self.load_model()

    def load_model(self):
        with VISION_LOCK:
            if Path(FACE_MODEL_PATH).exists():
                self.recognizer.read(str(FACE_MODEL_PATH))
            else:
                self.recognizer = cv2.face.LBPHFaceRecognizer_create()

    def detect_faces(self, frame):
        with VISION_LOCK:
            height, width = frame.shape[:2]
            blob = cv2.dnn.blobFromImage(
                cv2.resize(frame, (300, 300)),
                1.0,
                (300, 300),
                (104.0, 177.0, 123.0),
            )
            self.face_net.setInput(blob)
            detections = self.face_net.forward()
            boxes = []
            for detection in detections[0, 0]:
                if detection[2] <= DNN_CONFIDENCE:
                    continue
                x1, y1, x2, y2 = (
                    detection[3:7] * np.array([width, height, width, height])
                ).astype("int")
                x1, y1 = max(0, x1), max(0, y1)
                x2, y2 = min(width, x2), min(height, y2)
                if x2 > x1 and y2 > y1:
                    boxes.append((x1, y1, x2, y2))
            return boxes

    def get_face_roi(self, frame, box):
        with VISION_LOCK:
            x1, y1, x2, y2 = box
            face = frame[y1:y2, x1:x2]
            if face.size == 0:
                return None
            gray = cv2.cvtColor(face, cv2.COLOR_BGR2GRAY)
            return cv2.resize(gray, FACE_SIZE)

    def recognize_face(self, face_roi):
        if face_roi is None:
            return None, None
        with VISION_LOCK:
            try:
                label, confidence = self.recognizer.predict(face_roi)
            except cv2.error:
                return None, None
            name = database.get_person_name_by_id(label)
            if confidence >= RECOGNITION_CONFIDENCE:
                return None, confidence
            return name, confidence

    def register_person(self, name, face_crops):
        """Register a person from at least MIN_FACE_SAMPLES single-face crops."""
        if len(face_crops) < MIN_FACE_SAMPLES:
            return None
        with VISION_LOCK:
            person_id = database.add_person(name)
            if person_id is None:
                return None

            person_dir = Path(IMAGE_DIR) / str(person_id)
            try:
                person_dir.mkdir(parents=True, exist_ok=True)
                for index, crop in enumerate(face_crops):
                    if crop is None or not cv2.imwrite(
                        str(person_dir / f"frame_{index}.jpg"), crop
                    ):
                        raise OSError("Could not save a captured face sample.")
                self.train_model()
            except Exception:
                database.remove_person(person_id)
                shutil.rmtree(person_dir, ignore_errors=True)
                raise
            return person_id

    def remove_person(self, person_id):
        """Remove face samples and retrain while retaining the attendance record."""
        with VISION_LOCK:
            if not database.get_person_name_by_id(person_id):
                return False
            person_dir = Path(IMAGE_DIR) / str(person_id)
            if not database.remove_person(person_id):
                return False
            try:
                self.train_model()
                if person_dir.exists():
                    shutil.rmtree(person_dir)
            except Exception:
                database.reactivate_person(person_id)
                self.train_model()
                raise
            return True

    def train_model(self):
        with VISION_LOCK:
            images, labels = [], []
            for person_id, _ in database.get_all_persons():
                person_dir = Path(IMAGE_DIR) / str(person_id)
                if not person_dir.is_dir():
                    continue
                for image_path in person_dir.iterdir():
                    if not image_path.is_file():
                        continue
                    image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
                    if image is None:
                        continue
                    images.append(cv2.resize(image, FACE_SIZE))
                    labels.append(person_id)

            if not images:
                self.recognizer = cv2.face.LBPHFaceRecognizer_create()
                Path(FACE_MODEL_PATH).unlink(missing_ok=True)
                return

            self.recognizer.train(images, np.asarray(labels))
            Path(FACE_MODEL_PATH).parent.mkdir(parents=True, exist_ok=True)
            self.recognizer.save(str(FACE_MODEL_PATH))
