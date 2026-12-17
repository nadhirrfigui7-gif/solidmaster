class SketchItem:
    def __init__(self, item_type, g_item, data):
        self.type = item_type
        self.g_item = g_item
        self.data = data
        self.handles = []
        self.modify_box = None
