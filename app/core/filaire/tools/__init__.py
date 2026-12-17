from .line import LineTool
from .circle import CircleTool
from .rectangle import RectangleTool
from .triangle import TriangleTool
from .polygon import PolygonTool
from .arc import ArcTool
from .ellipse import EllipseTool
from .oblong import OblongTool
from .text import TextTool
from .centerline import CenterlineTool
from .spline import SplineTool
from .smart_dimension import SmartDimensionTool
from .trim import TrimTool
from .fillet import FilletTool
from .chamfer import ChamferTool
from .offset import OffsetTool
from .mirror import MirrorTool
from .pattern import PatternTool
from .move import MoveTool

TOOLS = {
    "Line": LineTool,
    "Centerline": CenterlineTool,
    "Midpoint Line": LineTool,
    "Circle": CircleTool,
    "Perimeter Circle": CircleTool,
    "Diameter Circle": CircleTool,
    "Rectangle": lambda o: RectangleTool(o, "corner"),
    "Center Rectangle": lambda o: RectangleTool(o, "center"),
    "Parallelogram": lambda o: RectangleTool(o, "corner"),
    "3-Point Triangle": lambda o: TriangleTool(o, "3-point"),
    "Equilateral": lambda o: TriangleTool(o, "equilateral"),
    "Right Triangle": lambda o: TriangleTool(o, "right"),
    "Polygon": lambda o: PolygonTool(o, 6, "inscribed"),
    "Inscribed Polygon": lambda o: PolygonTool(o, 6, "inscribed"),
    "Circumscribed Polygon": lambda o: PolygonTool(o, 6, "circumscribed"),
    "3-Point Arc": lambda o: ArcTool(o, "3-point"),
    "Centerpoint Arc": lambda o: ArcTool(o, "centerpoint"),
    "Tangent Arc": lambda o: ArcTool(o, "3-point"),
    "Ellipse": EllipseTool,
    "Wide Ellipse": EllipseTool,
    "Tall Ellipse": EllipseTool,
    "Oblong": OblongTool,
    "Wide Slot": OblongTool,
    "Compact Slot": OblongTool,
    "Spline": SplineTool,
    "Smooth Spline": SplineTool,
    "Closed Spline": SplineTool,
    "Smart Dimension": lambda o: SmartDimensionTool(o, "smart"),
    "Horizontal Dimension": lambda o: SmartDimensionTool(o, "horizontal"),
    "Vertical Dimension": lambda o: SmartDimensionTool(o, "vertical"),
    "Trim": lambda o: TrimTool(o, "power"),
    "Delete Entity": lambda o: TrimTool(o, "delete"),
    "Delete All": lambda o: TrimTool(o, "delete"),
    "Fillet": FilletTool,
    "Fillet R10": FilletTool,
    "Fillet R20": FilletTool,
    "Chamfer": ChamferTool,
    "Chamfer D5": ChamferTool,
    "Chamfer D10": ChamferTool,
    "Offset": OffsetTool,
    "Offset +10": OffsetTool,
    "Offset -10": OffsetTool,
    "Mirror": MirrorTool,
    "Mirror X": MirrorTool,
    "Mirror Y": MirrorTool,
    "Pattern": lambda o: PatternTool(o, "linear"),
    "Circular Pattern": lambda o: PatternTool(o, "circular"),
    "Grid Pattern": lambda o: PatternTool(o, "linear"),
    "Move": lambda o: MoveTool(o, "move"),
    "Copy Entities": lambda o: MoveTool(o, "copy"),
    "Rotate Entities": lambda o: MoveTool(o, "rotate"),
    "Text": TextTool,
}
