"""Launch the local FaceLog API and its PySide6 desktop window."""

import sys

from PySide6.QtWidgets import QApplication

from frontend.main_window import MainWindow, start_backend_if_needed


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("FaceLog")
    app.setOrganizationName("FaceLog")

    backend = start_backend_if_needed()
    window = MainWindow(backend)
    screen = app.primaryScreen().availableGeometry()
    width = min(1586, screen.width() - 60)
    height = min(992, screen.height() - 90)
    window.resize(width, height)
    window.move(screen.center().x() - width // 2, screen.center().y() - height // 2)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
