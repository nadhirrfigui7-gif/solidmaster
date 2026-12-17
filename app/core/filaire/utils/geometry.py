import math
from PySide6.QtCore import QPointF

def circle_from_3_points(p1, p2, p3):
    ax, ay = p1.x(), p1.y()
    bx, by = p2.x(), p2.y()
    cx, cy = p3.x(), p3.y()
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return (0, 0, 0)
    ux = ((ax*ax + ay*ay) * (by - cy) + (bx*bx + by*by) * (cy - ay) + (cx*cx + cy*cy) * (ay - by)) / d
    uy = ((ax*ax + ay*ay) * (cx - bx) + (bx*bx + by*by) * (ax - cx) + (cx*cx + cy*cy) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    return (ux, uy, r)

def distance(p1, p2):
    return math.hypot(p2.x() - p1.x(), p2.y() - p1.y())

def angle_deg(p1, p2):
    return math.degrees(math.atan2(p2.y() - p1.y(), p2.x() - p1.x())) % 360

def is_horizontal(p1, p2, tol=5):
    a = angle_deg(p1, p2)
    return abs(a) < tol or abs(a - 360) < tol

def is_vertical(p1, p2, tol=5):
    a = angle_deg(p1, p2)
    return abs(a - 90) < tol or abs(a - 270) < tol
