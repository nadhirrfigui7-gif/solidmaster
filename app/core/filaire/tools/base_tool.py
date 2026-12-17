class BaseTool:
    """الكلاس الأساسي لكل أدوات الرسم. كل أداة ترث منه."""
    name = "Base"

    def __init__(self, overlay):
        self.overlay = overlay

    def activate(self):
        """تستدعى عند تفعيل الأداة."""
        pass

    def on_click(self, snapped_point, screen_pos):
        """تستدعى عند النقر."""
        pass

    def on_move(self, snapped_point):
        """تستدعى عند حركة الماوس."""
        pass

    def on_finish(self):
        """تستدعى عند الضغط على Enter/Esc أو تغيير الأداة."""
        pass
