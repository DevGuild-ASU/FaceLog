"""Loopback-only HTTP API for the FaceLog desktop application."""

import csv
from contextlib import asynccontextmanager
from datetime import datetime
import io
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse, PlainTextResponse
import cv2
import numpy as np

from config import API_HOST, API_PORT, MIN_FACE_SAMPLES
from data import database
from face.face_manager import FaceManager, VISION_LOCK
from .service import mark_attendance
from .schemas import (
    AttendanceResponse,
    FaceResponse,
    HealthResponse,
    PersonRename,
    PersonResponse,
    RecognizeResponse,
    SessionCreate,
    SessionResponse,
)


CLIENT_HEADER = "X-FaceLog-Client"
CLIENT_HEADER_VALUE = "desktop"
MAX_FRAME_BYTES = 5 * 1024 * 1024


def _manager(request):
    manager = request.app.state.face_manager
    if manager is None:
        raise HTTPException(status_code=503, detail="Face recognition is unavailable.")
    return manager


def _decode_image(upload):
    payload = upload.file.read(MAX_FRAME_BYTES + 1)
    if len(payload) > MAX_FRAME_BYTES:
        raise HTTPException(status_code=413, detail="Image must be 5 MB or smaller.")
    with VISION_LOCK:
        try:
            image = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_COLOR)
        except cv2.error:
            image = None
    if image is None:
        raise HTTPException(status_code=422, detail="Upload a valid image frame.")
    return image


def create_app(face_manager=None):
    @asynccontextmanager
    async def lifespan(api):
        database.init_db()
        if api.state.face_manager is None:
            api.state.face_manager = FaceManager()
        yield

    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    api.state.face_manager = face_manager

    @api.middleware("http")
    async def local_desktop_only(request: Request, call_next):
        try:
            hostname = urlsplit(f"//{request.headers.get('host', '')}").hostname
        except ValueError:
            hostname = None
        if hostname not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse({"detail": "Local requests only."}, status_code=403)
        if request.headers.get(CLIENT_HEADER) != CLIENT_HEADER_VALUE:
            return JSONResponse({"detail": "Desktop client header required."}, status_code=403)
        return await call_next(request)

    @api.get("/health", response_model=HealthResponse)
    def health():
        return {"status": "ok"}

    @api.post("/recognize", response_model=RecognizeResponse)
    def recognize(
        request: Request,
        frame: UploadFile = File(...),
        session_id: int | None = Form(None),
    ):
        manager = _manager(request)
        image = _decode_image(frame)
        faces = []
        with VISION_LOCK:
            session = None
            if session_id is not None:
                session = database.get_session_by_id(session_id)
                if not session:
                    raise HTTPException(status_code=404, detail="Session not found.")
                if session[3] is not None:
                    raise HTTPException(status_code=409, detail="Session has already stopped.")
            for box in manager.detect_faces(image):
                roi = manager.get_face_roi(image, box)
                name, confidence = manager.recognize_face(roi)
                if not name:
                    name, state = None, "unknown"
                elif session_id is None:
                    if database.get_person_id_by_name(name):
                        state = "recognized"
                    else:
                        name, state = None, "unknown"
                else:
                    timestamp = datetime.now().isoformat(sep=" ", timespec="seconds")
                    state = mark_attendance(name, session_id, session[1], timestamp)
                    if state == "unknown":
                        name = None
                faces.append(FaceResponse(
                    box=tuple(map(int, box)),
                    name=name,
                    confidence=float(confidence) if confidence is not None else None,
                    status=state,
                ))
        return RecognizeResponse(faces=faces)

    @api.get("/people", response_model=list[PersonResponse])
    def list_people():
        return [PersonResponse(id=person_id, name=name) for person_id, name in database.get_all_persons()]

    @api.post("/people", response_model=PersonResponse, status_code=status.HTTP_201_CREATED)
    def register_person(
        request: Request,
        name: str = Form(..., min_length=1, max_length=100),
        frames: list[UploadFile] = File(...),
    ):
        name = name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Name cannot be blank.")
        if len(frames) < MIN_FACE_SAMPLES:
            raise HTTPException(
                status_code=422,
                detail=f"Capture at least {MIN_FACE_SAMPLES} face samples.",
            )
        if len(frames) > 60:
            raise HTTPException(status_code=422, detail="Submit no more than 60 face samples.")

        manager = _manager(request)
        crops = []
        with VISION_LOCK:
            for index, frame in enumerate(frames, start=1):
                image = _decode_image(frame)
                boxes = manager.detect_faces(image)
                if len(boxes) != 1:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Sample {index} must contain exactly one face.",
                    )
                crop = manager.get_face_roi(image, boxes[0])
                if crop is None:
                    raise HTTPException(status_code=422, detail=f"Sample {index} is invalid.")
                crops.append(crop)
            try:
                person_id = manager.register_person(name, crops)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
        if person_id is None:
            raise HTTPException(status_code=409, detail="That name is already registered.")
        return PersonResponse(id=person_id, name=name)

    @api.patch("/people/{person_id}", response_model=PersonResponse)
    def rename_person(person_id: int, body: PersonRename):
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Name cannot be blank.")
        if not database.get_person_name_by_id(person_id):
            raise HTTPException(status_code=404, detail="Person not found.")
        if not database.rename_person(person_id, name):
            raise HTTPException(status_code=409, detail="That name is already in use.")
        return PersonResponse(id=person_id, name=name)

    @api.delete("/people/{person_id}", status_code=status.HTTP_204_NO_CONTENT)
    def remove_person(person_id: int, request: Request):
        if not _manager(request).remove_person(person_id):
            raise HTTPException(status_code=404, detail="Person not found.")

    @api.get("/sessions", response_model=list[SessionResponse])
    def list_sessions():
        return [SessionResponse(id=row[0], name=row[1], start_time=row[2], end_time=row[3])
                for row in database.get_all_sessions()]

    @api.post("/sessions", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
    def start_session(body: SessionCreate):
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Session name cannot be blank.")
        session_id = database.create_session(name)
        row = database.get_session_by_id(session_id)
        return SessionResponse(id=row[0], name=row[1], start_time=row[2], end_time=row[3])

    @api.post("/sessions/{session_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
    def stop_session(session_id: int):
        with VISION_LOCK:
            session = database.get_session_by_id(session_id)
            if not session:
                raise HTTPException(status_code=404, detail="Session not found.")
            if not database.end_session(session_id):
                raise HTTPException(status_code=409, detail="Session has already stopped.")

    @api.get("/sessions/{session_id}/attendance", response_model=list[AttendanceResponse])
    def session_attendance(session_id: int):
        if not database.get_session_by_id(session_id):
            raise HTTPException(status_code=404, detail="Session not found.")
        return [AttendanceResponse(name=name, timestamp=timestamp)
                for name, timestamp in database.get_attendance_for_session(session_id)]

    @api.get("/sessions/{session_id}/export.csv")
    def export_session(session_id: int):
        session = database.get_session_by_id(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found.")
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["Session", session[1]])
        writer.writerow(["Name", "Timestamp"])
        writer.writerows(database.get_attendance_for_session(session_id))
        return PlainTextResponse(
            output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="session_{session_id}.csv"'},
        )

    return api


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.api:app", host=API_HOST, port=API_PORT, workers=1)
