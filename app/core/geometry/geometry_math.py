import math

class Point2D:
    def __init__(self, x, y):
        self.x = x
        self.y = y
    def distance_to(self, other):
        return math.hypot(self.x - other.x, self.y - other.y)
    def __repr__(self):
        return f"P({self.x:.2f}, {self.y:.2f})"

def rotate_point(p, angle_deg, center=(0,0)):
    angle = math.radians(angle_deg)
    dx = p.x - center[0]
    dy = p.y - center[1]
    nx = dx * math.cos(angle) - dy * math.sin(angle) + center[0]
    ny = dx * math.sin(angle) + dy * math.cos(angle) + center[1]
    return Point2D(nx, ny)

def lines_intersect(l1_p1, l1_p2, l2_p1, l2_p2):
    x1, y1 = l1_p1.x, l1_p1.y
    x2, y2 = l1_p2.x, l1_p2.y
    x3, y3 = l2_p1.x, l2_p1.y
    x4, y4 = l2_p2.x, l2_p2.y
    denom = (x1-x2)*(y3-y4) - (y1-y2)*(x3-x4)
    if abs(denom) < 1e-9:
        return None
    px = ((x1*y2-y1*x2)*(x3-x4) - (x1-x2)*(x3*y4-y3*x4)) / denom
    py = ((x1*y2-y1*x2)*(y3-y4) - (x1-x2)*(x3*y4-y3*x4)) / denom
    return Point2D(px, py)
