# FaceLog

FaceLog is an offline desktop attendance app for teachers. Register students from a webcam, start a class session, and mark each recognized student present once. The PySide6 interface talks to a FastAPI child process bound to this computer; SQLite, face samples, the recognition model, and CSV exports remain local.

## Features

- Register a student with 10 single-face samples and visible progress.
- Take attendance with one mark per student per session and live status feedback.
- Review session history and attendance details, then export any session to a chosen CSV path.
- Search the active roster, rename a student, or remove them from face recognition while preserving past attendance.
- Open the app without a webcam. Preview, history, and people management remain available; face capture and recognition show a clear camera state until a webcam is connected.

## Architecture

```text
PySide6 desktop UI (src/frontend)
        | HTTP on 127.0.0.1 with a desktop-client header
FastAPI child process (src/backend)
        |-- OpenCV DNN + LBPH (src/face)
        `-- SQLite and local CSV (src/data)
```

The frontend owns camera capture and sends about four frames per second to the local API from a worker thread. The backend owns face detection and recognition, registration, SQLite, and CSV generation. The frontend does not import the face or data modules.

## Project layout

```text
src/
├── main.py                    # Starts the local API and desktop window
├── config.py                  # Local paths and shared vision settings
├── frontend/
│   ├── main_window.py          # Attendance, registration, history, and people screens
│   ├── api_client.py           # Loopback API calls
│   ├── camera.py               # Webcam feed and synthetic no-camera preview
│   └── style.css               # PySide6 visual theme
├── backend/                    # Local FastAPI routes and workflow service
├── face/                       # DNN detection, face samples, and LBPH model
├── data/                       # SQLite schema and queries
└── models/dnn/                 # Bundled detector files
```

Generated data stays in the project root by default:

- `database.db` stores people, sessions, and attendance.
- `images/` stores face samples used to train recognition.
- `exports/` stores a CSV for each attendance session.
- `src/models/face_model.yml` stores the trained LBPH model.

Set `FACELOG_DATA_DIR` to use a different local data folder, such as for a temporary demo. The detector files stay bundled with the app.

## Setup

Prerequisites: Python 3.10+ and Windows for the supplied virtual-environment commands. A webcam is needed for face capture and recognition, but not to open the app or use its history and people screens.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\main.py
```

`opencv-contrib-python` is required for OpenCV's LBPH face recognizer. `opencv-contrib-python` is kept below version 5 because the bundled detector uses OpenCV's Caffe loader.

## Take attendance

1. Open **Register** and enter a student name.
2. Select **Capture and register**. Keep exactly one face in view and turn slightly between samples until all 10 are saved.
3. Open **Attendance**, enter a class or group name, and select **Start session**.
4. Present each registered student to the webcam. A marked status appears in the live list; later detections do not create another mark.
5. Select **Stop session** when class is finished.

The attendance CSV is written to `exports/session_<id>.csv` as each student is marked. To save a copy elsewhere, open **History**, select the session, and choose **Export CSV**.

## Manage the roster and history

- **People** searches the active roster and lets you rename a student or remove them from recognition. Removal deletes their face samples and retrains the model; it keeps their past attendance in history.
- **History** shows each session, its dates, and marked students. Select a session to review its attendance details.

## Development

Compile the app and local API modules:

```powershell
.\.venv\Scripts\python.exe -m py_compile src\main.py src\config.py src\frontend\api_client.py src\frontend\camera.py src\frontend\main_window.py src\backend\api.py src\backend\schemas.py src\backend\service.py src\face\face_manager.py src\data\database.py
```

Install development dependencies and run the webcam-free data and API checks with:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Real recognition still needs a webcam. The app itself starts without one and presents the synthetic camera placeholder until a camera is available.

## Reset local data

This command removes the local database, captured images, CSV exports, and trained recognition model. Use it only when you intentionally want a clean start:

```powershell
.\.venv\Scripts\python.exe src\wipe_db_script.py
```
