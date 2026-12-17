from PySide6.QtWidgets import QGraphicsTextItem, QInputDialog
from PySide6.QtGui import QColor, QFont
from ..sketch_item import SketchItem
from .base_tool import BaseTool

class TextTool(BaseTool):
    name = "Text"
    def __init__(self, overlay):
        super().__init__(overlay)

    def activate(self):
        pass

    def on_click(self, snapped, screen_pos):
        text, ok = QInputDialog.getText(self.overlay, "Text", "Enter text:")
        if ok and text:
            t = QGraphicsTextItem(text)
            t.setDefaultTextColor(QColor(0, 80, 180))
            t.setPos(snapped)
            t.setFont(QFont("Arial", 14))
            self.overlay.scene().addItem(t)
            sk = SketchItem("Text", t, {"pos": snapped, "text": text})
            self.overlay.items.append(sk)
        self.overlay.finish_current_tool()

    def on_move(self, snapped):
        pass

    def on_finish(self):
        pass
