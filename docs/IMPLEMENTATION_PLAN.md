# FaceLog implementation plan

Goal: an improved PySide6 desktop UI backed by a FastAPI service on the same PC, with documentation, screenshots and a small test suite.

## Decisions

| Topic | Decision |
| --- | --- |
| Frontend | PySide6 desktop app, replacing Tkinter |
| Backend | FastAPI, bound to `127.0.0.1` only, no login |
| New features | Live attendance list, session history with CSV export, people management |
| Screenshots | Placeholder feed with a non-real face and sample names |

## Architecture

The frontend owns the webcam. The backend owns detection, recognition, SQLite and files.

```text
PySide6 app (src/frontend)  -- HTTP on 127.0.0.1 -->  FastAPI (src/backend)
  webcam, preview, screens                              |-- src/face  (DNN + LBPH)
                                                        `-- src/data  (SQLite)
```

- The preview runs at camera speed. About 4 frames per second go to the backend, with one request in flight at a time, from a worker thread.
- `python src/main.py` still starts everything: it launches the backend as a child process, waits for `/health`, opens the window and stops the child on exit.
- The frontend never imports `face` or `data`.

Alternatives not chosen:

- **Backend owns the webcam and streams video.** Simpler client, but harder to test without a camera.
- **FastAPI wraps only the database.** Smallest change, but vision logic stays in the UI.

### Layout

```text
src/
  main.py                  starts backend and UI
  config.py                adds host, port, FACELOG_DATA_DIR
  backend/api.py           routes
  backend/schemas.py       request and response models
  frontend/main_window.py  sidebar navigation
  frontend/api_client.py   all HTTP calls
  frontend/camera.py       webcam or demo image source
  frontend/pages/          register, attendance, history, people, about
  frontend/style.qss       theme
  face/, data/             kept, with the fixes below
tests/
scripts/capture_screenshots.py
docs/
```

### API

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Startup check |
| `POST /recognize` | One frame in; face boxes, names and status out. Marks attendance when a session ID is given |
| `GET /people`, `POST /people` | List; register from a name and captured frames |
| `PATCH /people/{id}`, `DELETE /people/{id}` | Rename; remove |
| `GET /sessions`, `POST /sessions` | List; start |
| `POST /sessions/{id}/stop` | Stop |
| `GET /sessions/{id}/attendance` | Live list and history detail |
| `GET /sessions/{id}/export.csv` | CSV built from the database |

The backend keeps writing `exports/session_<id>.csv` as people are marked, as it does today.

## Problems in the current code to fix on the way

1. **The trained face model is not ignored by git.** `.gitignore` lists `models/face_model.yml`, but the file is at `src/models/face_model.yml`. It holds biometric data.
2. **A fresh install is likely to break face detection.** `requirements.txt` allows OpenCV 5, which [removed the Caffe loader](https://github.com/opencv/opencv/wiki/OpenCV-4-to-5-migration) this app uses. Pin `>=4.8,<5`.
3. **Timestamps mix UTC and local time.** Session start and registration dates are UTC; attendance and session end are local. A history screen would show this.
4. **Registration can mix people.** Every face in view is added to the samples. Require exactly one face per sample.
5. **The name is read when capture ends,** so editing the field mid-capture changes who is registered.
6. **SQLite connections are never closed.** `with` only commits.
7. **The About screen claims background threading** that does not exist.

## Rules for the new features

- **Removing a person** asks for confirmation, deletes their face images, retrains the model and keeps their past attendance. The record is marked removed; registering the same name again reactivates it.
- **Removing the last person** must also delete the model file and reset the recognizer. Today's training code would leave the old model active.
- **Renaming** needs no retraining, because the model uses numeric IDs. Existing CSV files keep the old name.
- **One mark per session** is enforced by a unique index, not only by a check before insert.
- **Concurrency:** one lock around OpenCV calls and model training; one server worker.
- **Local requests:** accept only the local host name and require a custom client header, so a web page open in a browser cannot post to the API.

## Phases

Each phase is one commit or pull request and leaves the app runnable.

### Phase 0: safe baseline

**Status: done (2026-12-10).** Checked on Python 3.14.6 with OpenCV 4.14.0 and PySide6 6.12.1; the webcam run was confirmed by hand.

- Fix `.gitignore` and the OpenCV pin.
- Create `.venv`; confirm that the dependencies, including PySide6, install on Python 3.14.
- Run the current app once with a webcam to have something to compare against.

Done when: the current app runs and `git status` stays clean after registering a person.

### Phase 1: data and face layer
**Status: done (2026-12-10).** Database migration, data-path override, person lifecycle, and face-model changes are covered by the database and face-manager tests.

- `FACELOG_DATA_DIR` moves the database, images, exports and model for tests and demo mode. Defaults do not change.
- Close connections, add the unique index and removed-person column.
- Store local time everywhere. A one-time migration converts old UTC values, after copying `database.db` to a backup.
- Add rename, remove and retrain functions.

Done when: database tests pass and an existing database opens with its history intact.

### Phase 2: FastAPI backend
**Status: done (2026-12-10).** The loopback API runs from `src` with `python -m backend.api`; its HTTP checks use a fake face manager and need no webcam. Phase 3 now launches it as a child of the PySide6 desktop app.

- Add the routes and schemas above and move the attendance and CSV logic out of the UI.
- Add `fastapi`, `uvicorn`, `python-multipart` and `httpx`.

Done when: API tests pass without a webcam.

### Phase 3: PySide6 app with current features

**Status: implementation complete (2026-12-10); end-to-end webcam verification remains pending.** The app opens with the synthetic preview when no camera is attached, keeps Register available before Attendance, and reports when the camera or local service is unavailable.

- Sidebar layout; large video panel with a side panel for controls.
- Register: capture progress bar and clear success or failure messages.
- Attendance: session controls and the live list of people marked present.
- Show clear states for no camera, backend unreachable and nobody registered, with a direct Register action for an empty roster.
- Remove the Tkinter screens and `Pillow`; the frontend uses Qt image types for its preview.

Done when: register, take attendance and the CSV file work end to end.

### Phase 4: history and people

**Status: implementation complete (2026-12-10).** History can review and export a selected session; People can search, rename, and remove with confirmation. Past attendance is retained on removal.

- History: session table, attendance detail, export to a chosen file.
- People: table with search, rename and remove.

### Phase 5: documentation and screenshots
- `README.md`: overview, one screenshot, setup, links.
- `docs/user-guide.md`: each workflow with screenshots, plus troubleshooting.
- `docs/architecture.md` and `docs/api.md`.
- `AGENTS.md`: replace the "no APIs" and Tkinter rules, and allow deletion only through the confirmed remove action.
- `scripts/capture_screenshots.py` runs demo mode in a temporary data folder and saves each screen to `docs/images/` with Qt's own window grab.

Screenshots: register ready, capture in progress, active session with the live list, history, people, remove confirmation.

## Testing

About 10 to 12 `pytest` tests in `requirements-dev.txt`, all using a temporary data folder:

| Area | Checks |
| --- | --- |
| Database | One mark per session, time handling, remove and reactivate |
| API | Session start and stop, CSV export, duplicate name, too few samples, missing client header |
| Recognition flow | Marked, then already marked (with a fake face manager) |
| Removal | Images gone; last removal also removes the model |
| Smoke | The real detector loads, which catches an OpenCV 5 upgrade |

The UI and real recognition accuracy are checked by hand with a webcam.

## Open items and risks

- **Demo face image.** Phase 5 needs a synthetic face with clear usage rights that the detector accepts. You supply one, or we agree on a source then. If neither works, use blurred webcam shots.
- **Install size** grows noticeably with PySide6.
- **Not included:** authentication, network access, packaging as an `.exe`, anti-spoofing (a photo can still pass as a person) and recognition accuracy tuning.
