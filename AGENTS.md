# FaceLog Contributor Guide

## Purpose

FaceLog is an offline desktop attendance application. The PySide6 interface starts a local FastAPI child process on the same computer. The frontend captures camera frames; the local service runs OpenCV detection and recognition and stores attendance in SQLite. The API accepts loopback requests only and is not a remote service.

## Architecture

Keep the application runnable through `src/main.py` while preserving these simple boundaries:

| Area | Location | Responsibility |
| --- | --- | --- |
| Entry point | `src/main.py` | Starts the local API process and the desktop window. |
| Configuration | `src/config.py` | Central source for local paths, API port, and vision constants. |
| UI and workflow | `src/frontend/` | PySide6 screens, camera capture, and HTTP client. |
| Local API | `src/backend/` | Loopback routes and attendance/CSV workflow. |
| Face processing | `src/face/` | DNN detection, face crops, LBPH recognition, and model training. |
| Local storage | `src/data/` | SQLite schema and query functions only. |
| Assets | `src/models/` and `assets/` | Bundled detector, generated LBPH model, and UI artwork. |

Dependencies flow inward: `frontend` calls `backend` over the local API; `backend` may call `face` and `data`; `face` may call `data`. The frontend must not import `face` or `data`. Neither `face` nor `data` imports the UI or API. Put shared paths and constants in `config.py`.

## Development rules

- Favor the smallest direct change that supports a user workflow. Do not add repositories, dependency injection, ORMs, or plugin systems.
- Keep database access in `data/database.py`; use parameterized SQL and context-managed connections.
- Keep OpenCV model behavior in `face/face_manager.py`; UI code should not know model file details.
- Keep Qt widget changes on the main thread. Camera capture and API calls run outside it and return through Qt signals.
- Bind the API to `127.0.0.1` only and retain the desktop-client request header check.
- Generated data belongs at the project root by default: `database.db`, `images/`, `exports/`, and `src/models/face_model.yml`. `FACELOG_DATA_DIR` may move those generated files for a temporary local run.
- Never delete local data as part of ordinary attendance or app shutdown. The confirmed People removal action may delete that person's face samples and retrain the model while preserving attendance history. `src/wipe_db_script.py` remains an explicit full reset tool.

## Run and verify

Use the repository virtual environment on Windows:

```powershell
.\.venv\Scripts\python.exe src\main.py
.\.venv\Scripts\python.exe -m py_compile src\main.py src\config.py src\frontend\api_client.py src\frontend\camera.py src\frontend\main_window.py src\backend\api.py src\backend\schemas.py src\backend\service.py src\face\face_manager.py src\data\database.py
```

The app opens without a camera and shows the synthetic preview; registration and live recognition require a webcam. Manual end-to-end verification is: register one person, start a session, present the registered face, and confirm a single attendance row is written to `exports/session_<id>.csv`. Check history export and People rename/remove separately; removal must leave past attendance visible.
