import sys
import ctypes
from pathlib import Path
from PySide6.QtWidgets import QApplication
from app.ui.main_window import MainWindow

if __name__ == "__main__":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("solidmaster.caocfao.1.0")
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setApplicationName("SolidMaster CAO/CFAO")

    qss_path = Path(__file__).parent / "ui" / "dark.qss"
    if qss_path.exists():
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))

    window = MainWindow()
    window.show()
    sys.exit(app.exec())
