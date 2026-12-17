import os, sys, traceback
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPointF, QPoint

try:
    app = QApplication(sys.argv)
    from app.core.filaire.sketch_overlay import SketchOverlay
    ov = SketchOverlay()
    print("Overlay created OK")
    ov.set_tool("Line")
    print("Tool set to Line; current_tool =", ov.current_tool.name if ov.current_tool else None)
    ov.current_tool.on_click(QPointF(0, 0), QPoint(0, 0))
    ov.current_tool.on_click(QPointF(100, 50), QPoint(100, 50))
    print("Items after 2 clicks:", len(ov.items))
    if ov.items:
        sk = ov.items[-1]
        print("Last item type:", sk.type, "p1:", sk.data.get("p1"), "p2:", sk.data.get("p2"))
    ov.push_undo_snapshot("test")
    print("Undo stack snapshots:", len(ov._snapshots))
    print("SKETCH ENGINE SMOKE TEST PASSED")
except Exception:
    traceback.print_exc()
    sys.exit(1)
