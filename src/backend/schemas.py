from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str


class PersonResponse(BaseModel):
    id: int
    name: str


class PersonRename(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class SessionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class SessionResponse(BaseModel):
    id: int
    name: str
    start_time: str
    end_time: str | None


class AttendanceResponse(BaseModel):
    name: str
    timestamp: str


class FaceResponse(BaseModel):
    box: tuple[int, int, int, int]
    name: str | None
    confidence: float | None
    status: str


class RecognizeResponse(BaseModel):
    faces: list[FaceResponse]
