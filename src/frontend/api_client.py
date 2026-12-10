"""Small synchronous client for the loopback API, called from worker threads."""

import cv2
import httpx

from config import API_HOST, API_PORT


CLIENT_HEADER = {"X-FaceLog-Client": "desktop"}
API_URL = f"http://{API_HOST}:{API_PORT}"


class ApiError(RuntimeError):
    pass


class ApiClient:
    def __init__(self, timeout=5):
        self._http = httpx.Client(base_url=API_URL, headers=CLIENT_HEADER, timeout=timeout)

    def _request(self, method, path, **kwargs):
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise ApiError("The local service could not be reached.") from error
        if response.is_error:
            try:
                detail = response.json().get("detail")
            except (ValueError, AttributeError):
                detail = None
            raise ApiError(detail or f"Local service returned {response.status_code}.")
        return response

    @staticmethod
    def _encode(frame):
        ok, encoded = cv2.imencode(".jpg", frame)
        if not ok:
            raise ApiError("The camera frame could not be encoded.")
        return encoded.tobytes()

    def health(self):
        return self._request("GET", "/health").json()

    def people(self):
        return self._request("GET", "/people").json()

    def sessions(self):
        return self._request("GET", "/sessions").json()

    def start_session(self, name):
        return self._request("POST", "/sessions", json={"name": name}).json()

    def stop_session(self, session_id):
        self._request("POST", f"/sessions/{session_id}/stop")

    def attendance(self, session_id):
        return self._request("GET", f"/sessions/{session_id}/attendance").json()

    def recognize(self, frame, session_id=None):
        data = {"session_id": str(session_id)} if session_id is not None else None
        files = {"frame": ("frame.jpg", self._encode(frame), "image/jpeg")}
        return self._request("POST", "/recognize", data=data, files=files).json()

    def register_person(self, name, frames):
        files = [
            ("frames", (f"sample-{index:02}.jpg", self._encode(frame), "image/jpeg"))
            for index, frame in enumerate(frames, start=1)
        ]
        return self._request("POST", "/people", data={"name": name}, files=files, timeout=30).json()

    def rename_person(self, person_id, name):
        return self._request("PATCH", f"/people/{person_id}", json={"name": name}).json()

    def remove_person(self, person_id):
        self._request("DELETE", f"/people/{person_id}", timeout=30)

    def export_session(self, session_id, path):
        response = self._request("GET", f"/sessions/{session_id}/export.csv")
        with open(path, "wb") as output:
            output.write(response.content)

    def close(self):
        self._http.close()
