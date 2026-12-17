class SketchItem:
    def __init__(self, item_type, g_item_or_data, data=None, color="#2563eb", width=2.0, style="Solid"):
        self.type = item_type
        self.color = color
        self.width = float(width)
        self.style = style
        self.handles = []
        self.modify_box = None
        self.has_dim = False
        self.status = "missing_dim"
        if data is not None:
            # Called as SketchItem(item_type, g_item, data)  [drawing tools]
            self.g_item = g_item_or_data
            self.data = dict(data)
        else:
            # Called as SketchItem(item_type, data, color, width, style)  [overlay.add_sketch_entity]
            self.data = dict(g_item_or_data)
            self.g_item = None
