"""Geometry Kernel Adapter — عزل محرك الهندسة."""
from app.core.math3d import Vector2, Vector3
import math


class GeometryKernel:
    """محرك هندسي بسيط — قابل للاستبدال بـ OpenCASCADE لاحقاً."""

    def sample_line(self, p1: Vector2, p2: Vector2, n: int = 2):
        return [p1 + (p2 - p1) * (i / (n - 1)) for i in range(n)]

    def sample_circle(self, center: Vector2, radius: float, n: int = 36):
        return [Vector2(center.x + radius * math.cos(2*math.pi*i/n),
                        center.y + radius * math.sin(2*math.pi*i/n)) for i in range(n)]

    def sample_arc(self, center: Vector2, radius: float, a1: float, a2: float, n: int = 24):
        return [Vector2(center.x + radius*math.cos(a1 + (a2-a1)*i/(n-1)),
                        center.y + radius*math.sin(a1 + (a2-a1)*i/(n-1))) for i in range(n)]


kernel = GeometryKernel()