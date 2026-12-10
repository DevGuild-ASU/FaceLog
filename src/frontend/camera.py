"""Camera capture and a plate-backed preview that works without a webcam."""

from threading import Event
import time

import cv2
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from config import VIDEO_SIZE


class CameraFeed(QThread):
    frame_ready = Signal(object)
    state_changed = Signal(str)

    def __init__(self, device_index=0, parent=None):
        super().__init__(parent)
        self.device_index = device_index
        self._stopping = Event()

    def run(self):
        try:
            camera = cv2.VideoCapture(self.device_index)
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, VIDEO_SIZE[0])
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, VIDEO_SIZE[1])
        except cv2.error:
            self.state_changed.emit("Camera unavailable")
            return
        if not camera.isOpened():
            camera.release()
            self.state_changed.emit("Camera unavailable")
            return

        self._stopping.clear()
        self.state_changed.emit("Camera ready")
        while not self._stopping.is_set():
            ok, frame = camera.read()
            if ok:
                self.frame_ready.emit(frame.copy())
            else:
                self.state_changed.emit("Camera disconnected")
                break
            time.sleep(0.015)
        camera.release()

    def stop(self):
        self._stopping.set()
        self.wait(1500)


class CameraPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._frame = None
        self.image = QLabel(objectName="cameraPreview")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.caption = QLabel("SYNTHETIC PREVIEW", objectName="cameraCaption")
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption.setFixedHeight(88)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.image, 1)
        layout.addWidget(self.caption)

    def set_frame(self, frame):
        self._frame = frame
        self.caption.setText("LIVE CAMERA")
        self._show_frame()

    def clear_frame(self):
        self._frame = None
        self.image.clear()
        self.caption.setText("SYNTHETIC PREVIEW")

    def _show_frame(self):
        if self._frame is None or self.image.size().isEmpty():
            return
        rgb = cv2.cvtColor(cv2.flip(self._frame, 1), cv2.COLOR_BGR2RGB)
        height, width = rgb.shape[:2]
        source = QImage(rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(source).scaled(
            self.image.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = max(0, (pixmap.width() - self.image.width()) // 2)
        y = max(0, (pixmap.height() - self.image.height()) // 2)
        self.image.setPixmap(pixmap.copy(x, y, self.image.width(), self.image.height()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._show_frame()
