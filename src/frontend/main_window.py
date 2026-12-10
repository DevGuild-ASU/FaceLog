"""PySide6 screens for classroom attendance and roster management."""

from datetime import datetime
from pathlib import Path
import subprocess
import sys
import time

from PySide6.QtCore import QRunnable, Qt, QThreadPool, Signal, QObject, QSize, QTimer
from PySide6.QtGui import QCloseEvent, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizeGrip,
    QStackedWidget,
    QStyle,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QFileDialog,
    QInputDialog,
)

from config import PROJECT_DIR, SRC_DIR
from .api_client import ApiClient, ApiError
from .camera import CameraFeed, CameraPreview


PAGE_NAMES = ("Register", "Attendance", "History", "People", "About")


class TaskSignals(QObject):
    finished = Signal(int, object, object)


class ApiTask(QRunnable):
    def __init__(self, task_id, function):
        super().__init__()
        self.task_id = task_id
        self.function = function
        self.signals = TaskSignals()

    def run(self):
        try:
            result = self.function()
            self.signals.finished.emit(self.task_id, result, None)
        except Exception as error:
            self.signals.finished.emit(self.task_id, None, error)


class FaceLogMark(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 34)
        self.setAccessibleName("FaceLog mark")

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(Qt.GlobalColor.white, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(4, 4, 10, 10, 90 * 16, 90 * 16)
        painter.drawArc(22, 4, 10, 10, 0, 90 * 16)
        painter.drawArc(4, 20, 10, 10, 180 * 16, 90 * 16)
        painter.drawArc(22, 20, 10, 10, 270 * 16, 90 * 16)
        painter.drawEllipse(14, 5, 8, 8)
        painter.drawArc(11, 15, 14, 12, 20 * 16, 140 * 16)
        painter.end()


class TitleBar(QFrame):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setObjectName("titleBar")
        self.setFixedHeight(55)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 18, 0)
        layout.setSpacing(12)

        mark = FaceLogMark(self)
        mark.setObjectName("brandMark")
        wordmark = QLabel("FaceLog", self)
        wordmark.setObjectName("titleWordmark")
        layout.addWidget(mark)
        layout.addWidget(wordmark)
        layout.addStretch(1)

        self.service_state = QLabel("LOCAL SERVICE · CONNECTING", self)
        self.service_state.setObjectName("serviceState")
        layout.addWidget(self.service_state)
        layout.addSpacing(28)

        style = self.style()
        buttons = (
            (QStyle.StandardPixmap.SP_TitleBarMinButton, "Minimize", window.showMinimized),
            (QStyle.StandardPixmap.SP_TitleBarMaxButton, "Maximize", self._toggle_maximize),
            (QStyle.StandardPixmap.SP_TitleBarCloseButton, "Close", window.close),
        )
        for icon_kind, name, action in buttons:
            button = QToolButton(self)
            button.setObjectName("windowControl")
            button.setIcon(style.standardIcon(icon_kind))
            button.setIconSize(QSize(16, 16))
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.clicked.connect(action)
            layout.addWidget(button)

    def _toggle_maximize(self):
        self.window.showNormal() if self.window.isMaximized() else self.window.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.window.windowHandle():
            self.window.windowHandle().startSystemMove()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, backend_process=None):
        super().__init__()
        self.backend_process = backend_process
        self.client = ApiClient()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.pending_tasks = {}
        self.camera_notice_texts = []
        self.next_task_id = 0
        self.health_in_flight = False
        self.vision_in_flight = False
        self.backend_ready = False
        self.camera_ready = False
        self.camera_state = "Camera unavailable"
        self.latest_frame = None
        self.people = []
        self.sessions = []
        self.active_session = None
        self.session_stopping = False
        self.present_names = set()
        self.registration_active = False
        self.registration_busy = False
        self.registration_name = ""
        self.registration_samples = []
        self.registration_deadline = 0
        self.selected_history_session = None
        self.closing = False
        self.long_operation_in_flight = False
        self.close_when_idle = False

        self.setWindowTitle("FaceLog")
        self.setObjectName("mainWindow")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setMinimumSize(1080, 700)
        self.resize(1586, 992)

        self._build_ui()
        self._load_stylesheet()
        self._set_service_state("LOCAL SERVICE · CONNECTING", "connecting")
        self._set_camera_state("Camera unavailable")

        self.camera = CameraFeed(parent=self)
        self.camera.frame_ready.connect(self._on_camera_frame)
        self.camera.state_changed.connect(self._set_camera_state)
        self.camera.start()

        self.health_timer = self.startTimer(2500)
        self.vision_timer = self.startTimer(250)
        self._check_health()

    def _build_ui(self):
        frame = QWidget(self)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        self.title_bar = TitleBar(self)
        frame_layout.addWidget(self.title_bar)

        self.alert = QLabel(objectName="alertBanner")
        self.alert.setWordWrap(True)
        self.alert.hide()
        frame_layout.addWidget(self.alert)

        body = QWidget(frame)
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self.sidebar = self._build_sidebar()
        body_layout.addWidget(self.sidebar)

        self.pages = QStackedWidget(body)
        self.pages.setObjectName("pageStack")
        self._build_attendance_page()
        self._build_register_page()
        self._build_history_page()
        self._build_people_page()
        self._build_about_page()
        body_layout.addWidget(self.pages, 1)
        frame_layout.addWidget(body, 1)

        self.setCentralWidget(frame)
        self.size_grip = QSizeGrip(self)
        self.size_grip.resize(18, 18)
        self.size_grip.setObjectName("sizeGrip")
        self.size_grip.raise_()
        self._show_page("Attendance")

    def _build_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(211)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 20, 0, 0)
        layout.setSpacing(0)
        brand = QLabel("FaceLog")
        brand.setObjectName("sidebarBrand")
        brand.setContentsMargins(20, 0, 0, 35)
        layout.addWidget(brand)

        self.nav_buttons = {}
        for index, name in enumerate(PAGE_NAMES):
            button = QToolButton(sidebar)
            button.setObjectName("navButton")
            button.setText(name)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setIcon(self._nav_icon(index))
            button.setIconSize(QSize(26, 26))
            button.setCheckable(True)
            button.setAccessibleName(name)
            button.setMinimumHeight(62)
            button.clicked.connect(lambda checked=False, page=name: self._show_page(page))
            layout.addWidget(button)
            self.nav_buttons[name] = button
        layout.addStretch(1)
        return sidebar

    def _nav_icon(self, index):
        icon = QIcon()
        for color, mode, state in (
            ("#dce8e9", QIcon.Mode.Normal, QIcon.State.Off),
            ("#083858", QIcon.Mode.Selected, QIcon.State.On),
        ):
            pixmap = QPixmap(24, 24)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(color), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if index == 0:  # book
                painter.drawLine(12, 5, 12, 20)
                painter.drawLine(12, 7, 5, 5)
                painter.drawLine(12, 7, 19, 5)
                painter.drawLine(5, 5, 5, 19)
                painter.drawLine(19, 5, 19, 19)
                painter.drawLine(5, 19, 12, 21)
                painter.drawLine(19, 19, 12, 21)
            elif index in (1, 3):  # people
                painter.drawEllipse(8, 3, 8, 8)
                painter.drawArc(3, 12, 18, 12, 0, 180 * 16)
                if index == 1:
                    painter.drawEllipse(1, 7, 6, 6)
                    painter.drawEllipse(17, 7, 6, 6)
                    painter.drawArc(0, 14, 8, 8, 0, 180 * 16)
                    painter.drawArc(16, 14, 8, 8, 0, 180 * 16)
            elif index == 2:  # history clock
                painter.drawEllipse(3, 3, 18, 18)
                painter.drawLine(12, 6, 12, 12)
                painter.drawLine(12, 12, 17, 15)
            else:  # information mark
                painter.drawEllipse(3, 3, 18, 18)
                painter.drawEllipse(11, 7, 2, 2)
                painter.drawLine(12, 11, 12, 17)
            painter.end()
            icon.addPixmap(pixmap, mode, state)
        return icon

    def _content_page(self, title=None, subtitle=None):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)
        if title:
            heading = QLabel(title)
            heading.setObjectName("pageHeading")
            layout.addWidget(heading)
        if subtitle:
            description = QLabel(subtitle)
            description.setObjectName("pageDescription")
            description.setWordWrap(True)
            layout.addWidget(description)
        self.pages.addWidget(page)
        return page, layout

    def _camera_page_layout(self, title=None, subtitle=None):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(14, 22, 8, 26)
        layout.setSpacing(14)
        preview = CameraPreview()
        preview.setObjectName("cameraPanel")
        preview.setMinimumSize(380, 420)
        layout.addWidget(preview, 49)
        self.camera_views.append(preview)

        column = QWidget()
        column.setMinimumWidth(420)
        controls = QVBoxLayout(column)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(14)
        if title:
            heading = QLabel(title)
            heading.setObjectName("pageHeading")
            controls.addWidget(heading)
        if subtitle:
            description = QLabel(subtitle)
            description.setObjectName("pageDescription")
            description.setWordWrap(True)
            controls.addWidget(description)
        layout.addWidget(column, 50)
        self.pages.addWidget(page)
        return page, controls

    def _build_attendance_page(self):
        self.camera_views = []
        self.attendance_page, controls = self._camera_page_layout()
        controls.setSpacing(20)

        self.session_controls = QFrame()
        self.session_controls.setObjectName("sessionControlFrame")
        self.session_controls.setFixedHeight(76)
        session_row = QHBoxLayout(self.session_controls)
        session_row.setContentsMargins(12, 4, 12, 4)
        session_row.setSpacing(20)
        self.session_badge = QFrame()
        self.session_badge.setObjectName("sessionBadgeIdle")
        badge_layout = QHBoxLayout(self.session_badge)
        badge_layout.setContentsMargins(14, 8, 14, 8)
        badge_layout.setSpacing(12)
        self.session_dot = QLabel()
        self.session_dot.setObjectName("sessionDot")
        self.session_dot.setFixedSize(22, 22)
        self.session_status = QLabel("No session active")
        self.session_status.setObjectName("sessionStatusText")
        badge_layout.addWidget(self.session_dot)
        badge_layout.addWidget(self.session_status, 1)
        session_row.addWidget(self.session_badge, 1)
        self.session_entry = QLineEdit()
        self.session_entry.setObjectName("sessionNameInput")
        self.session_entry.setPlaceholderText("Class or group name")
        self.session_entry.setAccessibleName("Session name")
        self.session_entry.returnPressed.connect(self._start_session)
        session_row.addWidget(self.session_entry, 2)
        self.start_session_button = QPushButton("Start session")
        self.start_session_button.setObjectName("primaryButton")
        self.start_session_button.clicked.connect(self._start_session)
        session_row.addWidget(self.start_session_button)
        self.stop_session_button = QPushButton("Stop session")
        self.stop_session_button.setObjectName("outlineButton")
        self.stop_session_button.setMinimumWidth(226)
        self.stop_session_button.clicked.connect(self._stop_session)
        self.stop_session_button.hide()
        session_row.addWidget(self.stop_session_button)
        controls.addWidget(self.session_controls)

        header = QWidget()
        header.setObjectName("tableHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 0, 18, 0)
        name_header = QLabel("Name")
        status_header = QLabel("Status")
        name_header.setObjectName("tableHeaderText")
        status_header.setObjectName("tableHeaderText")
        header_layout.addWidget(name_header, 2)
        header_layout.addWidget(status_header, 1)
        header.setFixedHeight(57)
        roster_panel = QWidget()
        roster_layout = QVBoxLayout(roster_panel)
        roster_layout.setContentsMargins(0, 0, 0, 0)
        roster_layout.setSpacing(0)
        roster_layout.addWidget(header)
        self.roster_stack = QStackedWidget()
        self.attendance_table = self._create_table(("Name", "Status"), rows=14)
        self.attendance_table.setHorizontalHeaderLabels(("", ""))
        self.attendance_table.horizontalHeader().setVisible(False)
        self.attendance_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.attendance_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.attendance_table.setColumnWidth(1, 238)
        self.attendance_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.roster_stack.addWidget(self.attendance_table)
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(24, 32, 24, 32)
        empty_layout.addStretch(1)
        empty_title = QLabel("No students registered yet")
        empty_title.setObjectName("emptyTitle")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_help = QLabel("Register a student before taking attendance.")
        empty_help.setObjectName("emptyDescription")
        empty_help.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_help.setWordWrap(True)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_help)
        self.register_first_button = QPushButton("Register a student")
        self.register_first_button.setObjectName("primaryButton")
        self.register_first_button.clicked.connect(lambda: self._show_page("Register"))
        empty_layout.addWidget(self.register_first_button, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch(1)
        self.roster_stack.addWidget(empty)
        roster_layout.addWidget(self.roster_stack, 1)
        controls.addWidget(roster_panel, 1)

        self.attendance_notice = self._camera_notice()
        controls.addWidget(self.attendance_notice)

    def _build_register_page(self):
        self.register_page, controls = self._camera_page_layout(
            "Register a student",
            "Capture 10 clear samples with one face in view. The name is locked while samples are collected.",
        )
        self.register_name_input = QLineEdit()
        self.register_name_input.setObjectName("formInput")
        self.register_name_input.setPlaceholderText("Student name")
        self.register_name_input.setAccessibleName("Student name")
        controls.addWidget(self.register_name_input)

        self.capture_button = QPushButton("Capture and register")
        self.capture_button.setObjectName("primaryButton")
        self.capture_button.clicked.connect(self._start_registration)
        controls.addWidget(self.capture_button)

        self.registration_progress = QProgressBar()
        self.registration_progress.setRange(0, 10)
        self.registration_progress.setValue(0)
        self.registration_progress.setTextVisible(True)
        self.registration_progress.setFormat("%v of 10 samples")
        controls.addWidget(self.registration_progress)

        self.registration_status = QLabel("Ready to register.")
        self.registration_status.setObjectName("formStatus")
        self.registration_status.setWordWrap(True)
        controls.addWidget(self.registration_status)
        controls.addStretch(1)
        self.register_notice = self._camera_notice()
        controls.addWidget(self.register_notice)

    def _build_history_page(self):
        page, layout = self._content_page(
            "Session history", "Choose a session to review attendance or save its CSV file."
        )
        split = QHBoxLayout()
        split.setSpacing(14)
        self.history_table = self._create_table(("Session", "Started", "Ended"), rows=12)
        self.history_table.setColumnWidth(0, 220)
        self.history_table.itemSelectionChanged.connect(self._history_selection_changed)
        split.addWidget(self.history_table, 3)

        detail = QWidget()
        detail.setObjectName("detailPanel")
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(20, 18, 20, 18)
        detail_layout.setSpacing(14)
        self.history_detail_title = QLabel("Select a session")
        self.history_detail_title.setObjectName("sectionHeading")
        detail_layout.addWidget(self.history_detail_title)
        self.history_detail_meta = QLabel("Attendance details will appear here.")
        self.history_detail_meta.setObjectName("pageDescription")
        detail_layout.addWidget(self.history_detail_meta)
        self.history_attendance_table = self._create_table(("Name", "Time"), rows=10)
        detail_layout.addWidget(self.history_attendance_table, 1)
        self.export_button = QPushButton("Export CSV…")
        self.export_button.setObjectName("primaryButton")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_history)
        detail_layout.addWidget(self.export_button, 0, Qt.AlignmentFlag.AlignRight)
        split.addWidget(detail, 4)
        layout.addLayout(split, 1)
        self.history_page = page

    def _build_people_page(self):
        page, layout = self._content_page(
            "People", "Search the active roster, update a name, or remove someone from recognition."
        )
        self.people_search = QLineEdit()
        self.people_search.setObjectName("formInput")
        self.people_search.setPlaceholderText("Search students")
        self.people_search.setAccessibleName("Search students")
        self.people_search.textChanged.connect(self._populate_people_table)
        layout.addWidget(self.people_search)

        self.people_table = self._create_table(("Name", "ID"), rows=12)
        self.people_table.setColumnWidth(0, 480)
        layout.addWidget(self.people_table, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.rename_button = QPushButton("Rename")
        self.rename_button.setObjectName("outlineButton")
        self.rename_button.clicked.connect(self._rename_person)
        self.remove_button = QPushButton("Remove")
        self.remove_button.setObjectName("dangerButton")
        self.remove_button.clicked.connect(self._remove_person)
        actions.addWidget(self.rename_button)
        actions.addWidget(self.remove_button)
        layout.addLayout(actions)
        self.people_page = page

    def _build_about_page(self):
        page, layout = self._content_page("About FaceLog")
        panel = QFrame()
        panel.setObjectName("detailPanel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(26, 24, 26, 24)
        panel_layout.setSpacing(12)
        for text, object_name in (
            ("Offline classroom attendance", "sectionHeading"),
            ("FaceLog runs on this computer. Camera frames, face samples, and attendance records stay in the local data folder.", "pageDescription"),
            ("The desktop interface sends frames to a loopback service on this PC. The service handles face detection, recognition, SQLite, and CSV exports.", "pageDescription"),
        ):
            label = QLabel(text)
            label.setObjectName(object_name)
            label.setWordWrap(True)
            panel_layout.addWidget(label)
        panel_layout.addStretch(1)
        layout.addWidget(panel, 1)
        self.about_page = page

    def _camera_notice(self):
        frame = QFrame()
        frame.setObjectName("cameraNotice")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(9, 4, 9, 4)
        notice = QLabel("Camera unavailable. Connect a webcam to capture and recognize faces.")
        notice.setWordWrap(True)
        self.camera_notice_texts.append(notice)
        layout.addWidget(notice, 1)
        retry = QPushButton("Retry")
        retry.setObjectName("smallButton")
        retry.clicked.connect(self._restart_camera)
        layout.addWidget(retry)
        frame.setVisible(False)
        return frame

    def _create_table(self, headers, rows=0):
        table = QTableWidget(rows, len(headers))
        table.setObjectName("dataTable")
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(headers)):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
            table.setColumnWidth(column, 160 if len(headers) == 2 else 140)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setShowGrid(True)
        table.setAlternatingRowColors(False)
        table.setWordWrap(False)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.verticalHeader().setDefaultSectionSize(57)
        table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        return table

    def _load_stylesheet(self):
        path = Path(__file__).with_name("style.css")
        stylesheet = path.read_text(encoding="utf-8")
        stylesheet = stylesheet.replace(
            "../../assets/plates/camera-preview.png",
            str((PROJECT_DIR / "assets" / "plates" / "camera-preview.png")).replace("\\", "/"),
        )
        QApplication.instance().setStyleSheet(stylesheet)

    def _show_page(self, name):
        page = self.attendance_page if name == "Attendance" else {
            "Register": self.register_page,
            "History": self.history_page,
            "People": self.people_page,
            "About": self.about_page,
        }[name]
        self.pages.setCurrentWidget(page)
        for nav_name, button in self.nav_buttons.items():
            button.setChecked(nav_name == name)
        if name == "History":
            self._refresh_history()
        elif name == "People":
            self._populate_people_table()

    def _run_api(self, function, on_success=None, on_error=None):
        if self.closing:
            return
        self.next_task_id += 1
        task_id = self.next_task_id
        task = ApiTask(task_id, function)
        task.signals.finished.connect(self._task_finished)
        self.pending_tasks[task_id] = (task, on_success, on_error)
        self.pool.start(task)

    def _task_finished(self, task_id, result, error):
        pending = self.pending_tasks.pop(task_id, None)
        if pending is None:
            return
        _, on_success, on_error = pending
        if error is not None:
            if on_error:
                on_error(error)
            else:
                self._show_error(error)
        elif on_success:
            on_success(result)

    def _check_health(self):
        if self.health_in_flight:
            return
        self.health_in_flight = True

        def healthy(_result):
            self.health_in_flight = False
            was_ready = self.backend_ready
            self.backend_ready = True
            self._set_service_state("LOCAL SERVICE · READY", "ready")
            if hasattr(self, "capture_button"):
                self.capture_button.setEnabled(self.camera_ready and not self.registration_busy)
            if not was_ready:
                self.alert.hide()
                self._load_initial_data()

        def unavailable(error):
            self.health_in_flight = False
            self.backend_ready = False
            self._set_service_state("LOCAL SERVICE · OFFLINE", "offline")
            if hasattr(self, "capture_button"):
                self.capture_button.setEnabled(False)
            self._sync_session_controls()
            if self.registration_active:
                self._cancel_registration("The local service disconnected. Reconnect and try registering again.")
            self.alert.setText("The local service is unavailable. FaceLog will keep checking; camera preview and local navigation remain available.")
            self.alert.show()

        self._run_api(self.client.health, healthy, unavailable)

    def _load_initial_data(self):
        def loaded(data):
            self.people, self.sessions = data
            active = next((session for session in self.sessions if session["end_time"] is None), None)
            if active:
                self.active_session = active
                self._load_session_attendance(active["id"])
            self._populate_people_table()
            self._populate_history_table()
            self._refresh_roster()
            self._sync_session_controls()

        self._run_api(lambda: (self.client.people(), self.client.sessions()), loaded)

    def _set_service_state(self, text, state):
        self.title_bar.service_state.setText(text)
        self.title_bar.service_state.setVisible(state != "ready")
        self.title_bar.service_state.setProperty("state", state)
        self.title_bar.service_state.style().unpolish(self.title_bar.service_state)
        self.title_bar.service_state.style().polish(self.title_bar.service_state)

    def _set_camera_state(self, state):
        self.camera_state = state
        self.camera_ready = state == "Camera ready"
        if not self.camera_ready and self.registration_active and hasattr(self, "capture_button"):
            self._cancel_registration("The camera disconnected. Reconnect it and try registering again.")
        for preview in self.camera_views:
            if not self.camera_ready:
                preview.clear_frame()
        notice = not self.camera_ready
        if hasattr(self, "attendance_notice"):
            self.attendance_notice.setVisible(notice)
        if hasattr(self, "register_notice"):
            self.register_notice.setVisible(notice)
        if hasattr(self, "capture_button"):
            self.capture_button.setEnabled(self.camera_ready and self.backend_ready and not self.registration_busy)
        text = (
            "Camera ready. Keep one face centered and in good light."
            if self.camera_ready
            else "Camera unavailable. Connect a webcam to capture and recognize faces."
        )
        for notice in self.camera_notice_texts:
            notice.setText(text)

    def _restart_camera(self):
        if self.camera.isRunning():
            self.camera.stop()
        self.camera = CameraFeed(parent=self)
        self.camera.frame_ready.connect(self._on_camera_frame)
        self.camera.state_changed.connect(self._set_camera_state)
        self.camera.start()

    def _on_camera_frame(self, frame):
        self.latest_frame = frame
        self.camera_ready = True
        for preview in self.camera_views:
            preview.set_frame(frame)
        if hasattr(self, "capture_button"):
            self.capture_button.setEnabled(self.backend_ready and not self.registration_busy)

    def timerEvent(self, event):
        if event.timerId() == self.health_timer:
            self._check_health()
        elif event.timerId() == self.vision_timer:
            self._recognition_tick()
        else:
            super().timerEvent(event)

    def _recognition_tick(self):
        if (self.vision_in_flight or self.registration_busy or self.session_stopping
                or not self.backend_ready or not self.camera_ready
                or self.latest_frame is None):
            return
        if not self.registration_active and not self.active_session:
            return
        self.vision_in_flight = True
        frame = self.latest_frame.copy()
        session_id = self.active_session["id"] if self.active_session and not self.registration_active else None
        self._run_api(
            lambda: self.client.recognize(frame, session_id),
            lambda result: self._recognition_complete(frame, result),
            self._recognition_failed,
        )

    def _recognition_complete(self, frame, result):
        self.vision_in_flight = False
        faces = result.get("faces", [])
        if self.registration_active:
            if len(faces) == 1:
                self.registration_samples.append(frame)
                self.registration_progress.setValue(len(self.registration_samples))
                self.registration_status.setText(
                    f"One face captured. {len(self.registration_samples)} of 10 samples. Turn slightly between samples."
                )
                if len(self.registration_samples) == 10:
                    self._submit_registration()
            elif len(faces) > 1:
                self.registration_status.setText("More than one face is in view. Keep only one person in frame.")
            else:
                self.registration_status.setText("No face detected. Face the camera and check the lighting.")
            if self.registration_active and time.monotonic() > self.registration_deadline:
                self._cancel_registration("Could not collect 10 clear samples. Check lighting and try again.")
            return

        if any(face.get("status") == "marked" for face in faces):
            self._load_session_attendance(self.active_session["id"])

    def _recognition_failed(self, error):
        self.vision_in_flight = False
        if str(error) == "The local service could not be reached.":
            self.backend_ready = False
        if self.registration_active:
            message = (
                "The local service disconnected. Reconnect and try registering again."
                if str(error) == "The local service could not be reached."
                else str(error)
            )
            self._cancel_registration(message)
        else:
            self._show_error(error)

    def _start_registration(self):
        name = self.register_name_input.text().strip()
        if not name:
            self.registration_status.setText("Enter a student name first.")
            self.register_name_input.setFocus()
            return
        if not self.camera_ready:
            self.registration_status.setText("Connect a camera before capturing face samples.")
            return
        if not self.backend_ready:
            self.registration_status.setText("Waiting for the local service to reconnect.")
            return
        self.registration_name = name
        self.registration_samples = []
        self.registration_deadline = time.monotonic() + 25
        self.registration_active = True
        self.registration_busy = False
        self.register_name_input.setEnabled(False)
        self.capture_button.setEnabled(False)
        self.registration_progress.setValue(0)
        self.registration_status.setText("Keep one face in view and turn slightly between samples.")

    def _submit_registration(self):
        if not self.registration_active or self.registration_busy:
            return
        self.registration_active = False
        self.registration_busy = True
        self.long_operation_in_flight = True
        self.registration_status.setText(f"Saving {self.registration_name} and training recognition…")
        self.capture_button.setText("Saving…")
        name = self.registration_name
        frames = list(self.registration_samples)
        self._run_api(
            lambda: self.client.register_person(name, frames),
            self._registration_succeeded,
            self._registration_failed,
        )

    def _registration_succeeded(self, person):
        self.registration_busy = False
        self.long_operation_in_flight = False
        self._finish_registration_controls()
        self.registration_status.setText(f"{person['name']} is registered and ready for attendance.")
        self.register_name_input.clear()
        self.registration_progress.setValue(10)
        self._refresh_people()
        self._close_if_requested()

    def _registration_failed(self, error):
        self.registration_busy = False
        self.long_operation_in_flight = False
        self._finish_registration_controls()
        self.registration_status.setText(str(error))
        self._close_if_requested()

    def _cancel_registration(self, message):
        self.registration_active = False
        self.registration_busy = False
        self._finish_registration_controls()
        self.registration_status.setText(message)

    def _finish_registration_controls(self):
        self.register_name_input.setEnabled(True)
        self.capture_button.setText("Capture and register")
        self.capture_button.setEnabled(self.camera_ready and self.backend_ready)

    def _start_session(self):
        if self.active_session:
            return
        if not self.people:
            self.session_status.setText("Register a student first")
            self._show_page("Register")
            return
        if not self.backend_ready:
            self.session_status.setText("Waiting for the local service")
            return
        name = self.session_entry.text().strip()
        if not name:
            self.session_status.setText("Enter a class or group name")
            self.session_entry.setFocus()
            return
        self.start_session_button.setEnabled(False)
        self._run_api(
            lambda: self.client.start_session(name),
            self._session_started,
            lambda error: (self._sync_session_controls(), self._show_error(error)),
        )

    def _session_started(self, session):
        self.active_session = session
        self.session_entry.clear()
        self.start_session_button.setEnabled(True)
        self.present_names.clear()
        self._sync_session_controls()
        self._refresh_roster()
        self._load_session_attendance(session["id"])
        self._refresh_history()

    def _stop_session(self):
        if not self.active_session:
            return
        self.session_stopping = True
        self.stop_session_button.setEnabled(False)
        session_id = self.active_session["id"]

        def stopped(_result):
            self.session_stopping = False
            self.active_session = None
            self.present_names.clear()
            self.stop_session_button.setEnabled(True)
            self._sync_session_controls()
            self._refresh_roster()
            self._refresh_history()

        def failed(error):
            self.session_stopping = False
            self._sync_session_controls()
            self._show_error(error)

        self._run_api(
            lambda: self.client.stop_session(session_id),
            stopped,
            failed,
        )

    def _sync_session_controls(self):
        active = self.active_session is not None
        self.session_status.setText("Session active" if active else "No session active")
        self.session_badge.setObjectName("sessionBadgeActive" if active else "sessionBadgeIdle")
        self.session_badge.style().unpolish(self.session_badge)
        self.session_badge.style().polish(self.session_badge)
        self.session_dot.setProperty("active", active)
        self.session_dot.style().unpolish(self.session_dot)
        self.session_dot.style().polish(self.session_dot)
        self.session_entry.setVisible(not active)
        self.start_session_button.setVisible(not active)
        self.start_session_button.setEnabled(self.backend_ready and bool(self.people))
        self.stop_session_button.setVisible(active)
        self.stop_session_button.setEnabled(self.backend_ready)
        if active:
            self.session_status.setToolTip(self.active_session["name"])
            self.session_status.setAccessibleName(f"Active session: {self.active_session['name']}")
        else:
            self.session_status.setAccessibleName("No active session")

    def _load_session_attendance(self, session_id):
        self._run_api(
            lambda: self.client.attendance(session_id),
            lambda rows: self._attendance_loaded(session_id, rows),
        )

    def _attendance_loaded(self, session_id, rows):
        if not self.active_session or self.active_session["id"] != session_id:
            return
        self.present_names = {row["name"] for row in rows}
        self._refresh_roster()

    def _refresh_people(self):
        self._run_api(self.client.people, self._people_loaded)

    def _people_loaded(self, people):
        self.people = people
        self._populate_people_table()
        self._refresh_roster()
        self._sync_session_controls()
        if self.active_session:
            self._load_session_attendance(self.active_session["id"])

    def _refresh_roster(self):
        self.roster_stack.setCurrentIndex(1 if not self.people else 0)
        row_count = max(14, len(self.people))
        self.attendance_table.setRowCount(row_count)
        for row in range(row_count):
            if row < len(self.people):
                person = self.people[row]
                name = person["name"]
                status = "Marked present" if name in self.present_names else "Ready"
                display_name = f"{name}    DEMO DATA" if person.get("demo") else name
                self._set_table_item(self.attendance_table, row, 0, display_name)
                self._set_table_item(self.attendance_table, row, 1, status)
                self.attendance_table.item(row, 0).setToolTip(name)
                item = self.attendance_table.item(row, 1)
                item.setData(Qt.ItemDataRole.UserRole, status)
            else:
                self._set_table_item(self.attendance_table, row, 0, "")
                self._set_table_item(self.attendance_table, row, 1, "")
        self.attendance_table.verticalHeader().setDefaultSectionSize(57)

    def _populate_people_table(self):
        if not hasattr(self, "people_table"):
            return
        query = self.people_search.text().strip().casefold()
        people = [person for person in self.people if query in person["name"].casefold()]
        self.people_table.clearSpans()
        if not people:
            self.people_table.setRowCount(1)
            self.people_table.setSpan(0, 0, 1, 2)
            message = "No students match this search." if query else "No students registered yet. Use Register to add your class."
            self._set_table_item(self.people_table, 0, 0, message)
            return
        self.people_table.setRowCount(max(12, len(people)))
        for row in range(self.people_table.rowCount()):
            if row < len(people):
                self._set_table_item(self.people_table, row, 0, people[row]["name"])
                self._set_table_item(self.people_table, row, 1, str(people[row]["id"]))
                for column in range(2):
                    self.people_table.item(row, column).setData(Qt.ItemDataRole.UserRole, people[row]["id"])
            else:
                self._set_table_item(self.people_table, row, 0, "")
                self._set_table_item(self.people_table, row, 1, "")

    def _populate_history_table(self):
        if not hasattr(self, "history_table"):
            return
        self.history_table.clearSpans()
        if not self.sessions:
            self.history_table.setRowCount(1)
            self.history_table.setSpan(0, 0, 1, 3)
            self._set_table_item(self.history_table, 0, 0, "No sessions yet. Start an attendance session to see it here.")
            return
        self.history_table.setRowCount(max(12, len(self.sessions)))
        for row in range(self.history_table.rowCount()):
            if row < len(self.sessions):
                session = self.sessions[row]
                values = (
                    session["name"],
                    self._format_time(session["start_time"]),
                    "Active" if session["end_time"] is None else self._format_time(session["end_time"]),
                )
                for column, value in enumerate(values):
                    self._set_table_item(self.history_table, row, column, value)
                    self.history_table.item(row, column).setData(Qt.ItemDataRole.UserRole, session["id"])
            else:
                for column in range(3):
                    self._set_table_item(self.history_table, row, column, "")

    def _refresh_history(self):
        if not self.backend_ready:
            return
        self._run_api(self.client.sessions, self._sessions_loaded)

    def _sessions_loaded(self, sessions):
        self.sessions = sessions
        self._populate_history_table()

    def _history_selection_changed(self):
        selected = self.history_table.selectedItems()
        if not selected:
            self.selected_history_session = None
            self.export_button.setEnabled(False)
            self.history_detail_title.setText("Select a session")
            self.history_detail_meta.setText("Attendance details will appear here.")
            return
        session_id = selected[0].data(Qt.ItemDataRole.UserRole)
        if session_id is None:
            self.selected_history_session = None
            self.export_button.setEnabled(False)
            return
        session = next((item for item in self.sessions if item["id"] == session_id), None)
        if not session:
            return
        self.selected_history_session = session
        self.history_detail_title.setText(session["name"])
        self.history_detail_meta.setText(
            f"Started {self._format_time(session['start_time'])} · "
            f"{'In progress' if session['end_time'] is None else 'Ended ' + self._format_time(session['end_time'])}"
        )
        self.export_button.setEnabled(True)
        self._run_api(
            lambda: self.client.attendance(session_id),
            self._history_attendance_loaded,
        )

    def _history_attendance_loaded(self, rows):
        table = self.history_attendance_table
        table.clearSpans()
        if not rows:
            table.setRowCount(1)
            table.setSpan(0, 0, 1, 2)
            self._set_table_item(table, 0, 0, "No students were marked in this session.")
            return
        table.setRowCount(max(10, len(rows)))
        for row in range(table.rowCount()):
            if row < len(rows):
                self._set_table_item(table, row, 0, rows[row]["name"])
                self._set_table_item(table, row, 1, self._format_time(rows[row]["timestamp"]))
            else:
                self._set_table_item(table, row, 0, "")
                self._set_table_item(table, row, 1, "")

    def _export_history(self):
        if not self.selected_history_session:
            return
        session = self.selected_history_session
        suggested = f"session_{session['id']}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Export attendance", suggested, "CSV files (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        self.export_button.setEnabled(False)

        def exported(_result):
            self.export_button.setEnabled(True)
            self.history_detail_meta.setText(f"CSV saved to {path}")

        def failed(error):
            self.export_button.setEnabled(True)
            self._show_error(error)

        self._run_api(lambda: self.client.export_session(session["id"], path), exported, failed)

    def _rename_person(self):
        person = self._selected_person()
        if not person:
            return
        name, accepted = QInputDialog.getText(self, "Rename student", "Student name", text=person["name"])
        name = name.strip()
        if not accepted or not name:
            return
        self._run_api(
            lambda: self.client.rename_person(person["id"], name),
            lambda _result: self._refresh_people(),
            self._show_error,
        )

    def _remove_person(self):
        person = self._selected_person()
        if not person:
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Remove student")
        dialog.setText(
            f"Remove {person['name']} from face recognition? Their past attendance stays in session history."
        )
        remove_action = dialog.addButton("Remove", QMessageBox.ButtonRole.DestructiveRole)
        cancel_action = dialog.addButton(QMessageBox.StandardButton.Cancel)
        dialog.setDefaultButton(cancel_action)
        dialog.exec()
        if dialog.clickedButton() is not remove_action:
            return
        self.remove_button.setEnabled(False)

        def removed(_result):
            self.remove_button.setEnabled(True)
            self.long_operation_in_flight = False
            self._refresh_people()
            self._close_if_requested()

        def failed(error):
            self.remove_button.setEnabled(True)
            self.long_operation_in_flight = False
            self._show_error(error)
            self._close_if_requested()

        self.long_operation_in_flight = True
        self._run_api(lambda: self.client.remove_person(person["id"]), removed, failed)

    def _selected_person(self):
        selected = self.people_table.selectedItems()
        if not selected:
            QMessageBox.information(self, "Choose a student", "Select a student from the roster first.")
            return None
        person_id = selected[0].data(Qt.ItemDataRole.UserRole)
        return next((person for person in self.people if person["id"] == person_id), None)

    def _set_table_item(self, table, row, column, text):
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        if table is self.attendance_table and column == 1:
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            if text == "Marked present":
                item.setForeground(QColor("#f8ab46"))
                font = item.font()
                font.setBold(True)
                item.setFont(font)
        table.setItem(row, column, item)

    @staticmethod
    def _format_time(value):
        if not value:
            return "—"
        try:
            return datetime.fromisoformat(value).strftime("%b %d, %Y  %I:%M %p")
        except ValueError:
            return value

    def _show_error(self, error):
        message = str(error) if isinstance(error, Exception) else "The requested action could not be completed."
        if isinstance(error, ApiError) and message == "The local service could not be reached.":
            self.backend_ready = False
            self._set_service_state("LOCAL SERVICE · OFFLINE", "offline")
            if hasattr(self, "capture_button"):
                self.capture_button.setEnabled(False)
            self.alert.setText("The local service is unavailable. FaceLog will keep checking.")
            self.alert.show()
            self._sync_session_controls()
        else:
            self.alert.setText(message)
            self.alert.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "size_grip"):
            self.size_grip.move(self.width() - self.size_grip.width(), self.height() - self.size_grip.height())

    def _close_if_requested(self):
        if self.close_when_idle:
            self.close_when_idle = False
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event: QCloseEvent):
        if self.long_operation_in_flight:
            self.close_when_idle = True
            self.alert.setText("Finishing the current local operation before closing.")
            self.alert.show()
            event.ignore()
            return
        self.closing = True
        self.killTimer(self.health_timer)
        self.killTimer(self.vision_timer)
        if self.camera.isRunning():
            self.camera.stop()
        for task, _on_success, _on_error in self.pending_tasks.values():
            try:
                task.signals.finished.disconnect(self._task_finished)
            except (RuntimeError, TypeError):
                pass
        self.pool.waitForDone(6000)
        self.pending_tasks.clear()
        if self.active_session:
            try:
                self.client.stop_session(self.active_session["id"])
            except ApiError:
                pass
        self.client.close()
        if self.backend_process and self.backend_process.poll() is None:
            self.backend_process.terminate()
            try:
                self.backend_process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.backend_process.kill()
        event.accept()


def start_backend_if_needed():
    client = ApiClient(timeout=0.4)
    try:
        client.health()
        client.close()
        return None
    except ApiError:
        client.close()
    return subprocess.Popen(
        [sys.executable, "-m", "backend.api"],
        cwd=SRC_DIR,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
