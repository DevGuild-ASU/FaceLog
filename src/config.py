"""Application-wide configuration for the FaceLog desktop monolith."""

import os
from pathlib import Path


SRC_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SRC_DIR.parent

APP_TITLE = "FaceLog"
DATA_DIR = Path(os.environ.get("FACELOG_DATA_DIR", PROJECT_DIR)).expanduser().resolve()
DATABASE_PATH = DATA_DIR / "database.db"
IMAGE_DIR = DATA_DIR / "images"
EXPORT_DIR = DATA_DIR / "exports"
MODEL_DIR = DATA_DIR / "src" / "models"
FACE_MODEL_PATH = MODEL_DIR / "face_model.yml"
DNN_MODEL_DIR = SRC_DIR / "models" / "dnn"
DNN_PROTOTXT_PATH = DNN_MODEL_DIR / "deploy.prototxt"
DNN_CAFFEMODEL_PATH = DNN_MODEL_DIR / "res10_300x300_ssd_iter_140000_fp16.caffemodel"

API_HOST = "127.0.0.1"
API_PORT = 8765
MIN_FACE_SAMPLES = 10

VIDEO_SIZE = (640, 480)
FACE_SIZE = (100, 100)
DNN_CONFIDENCE = 0.7
RECOGNITION_CONFIDENCE = 70
