import os, sys, traceback
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PySide6.QtWidgets import QApplication

try:
    app = QApplication(sys.argv)
    from app.ui.main_window import MainWindow
    w = MainWindow()
    print("MainWindow instantiated OK")
    w.close()
    app.quit()
except Exception:
    traceback.print_exc()
    sys.exit(1)
