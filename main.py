import sys
import ctypes
from pathlib import Path

from PySide6.QtWidgets import QApplication
from app.ui.main_window import MainWindow


def _set_app_id():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("solidmaster.caocfao.1.0")
    except Exception:
        pass


def main():
    _set_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName("SolidMaster CAO/CFAO")

    qss = Path(__file__).parent / "app" / "ui" / "dark.qss"
    if qss.exists():
        app.setStyleSheet(qss.read_text(encoding="utf-8"))

    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()