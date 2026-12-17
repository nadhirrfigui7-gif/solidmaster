from PySide6.QtWidgets import QGraphicsScene
from PySide6.QtCore import Qt, QLineF
from PySide6.QtGui import QPen, QColor


class SketchScene(QGraphicsScene):
    def __init__(self, parent=None, grid_size=10):
        super().__init__(parent)
        self.grid_size = grid_size
        self.show_grid = True
        self.setSceneRect(-2000, -2000, 4000, 4000)

    def toggle_grid(self):
        self.show_grid = not self.show_grid
        self.update()
        return self.show_grid

    def drawBackground(self, painter, rect):
        # خلفية فاتحة هادئة بدون أسود
        painter.fillRect(rect, QColor(248, 250, 252))

        if self.show_grid:
            g = self.grid_size
            left = int(rect.left()) - (int(rect.left()) % g)
            top = int(rect.top()) - (int(rect.top()) % g)

            minor_pen = QPen(QColor(226, 232, 240), 1, Qt.SolidLine)
            painter.setPen(minor_pen)
            lines = []
            x = left
            while x <= rect.right():
                lines.append(QLineF(x, rect.top(), x, rect.bottom()))
                x += g
            y = top
            while y <= rect.bottom():
                lines.append(QLineF(rect.left(), y, rect.right(), y))
                y += g
            painter.drawLines(lines)

        # خطوط المحاور بلون أخفت من اللون الأصلي بدلاً من الأبيض
        soft_x_pen = QPen(QColor(248, 113, 113, 140), 1.5, Qt.DashLine)
        soft_y_pen = QPen(QColor(96, 165, 250, 140), 1.5, Qt.DashLine)
        painter.setPen(soft_x_pen)
        painter.drawLine(QLineF(rect.left(), 0, rect.right(), 0))
        painter.setPen(soft_y_pen)
        painter.drawLine(QLineF(0, rect.top(), 0, rect.bottom()))
