class ToolManager:
    """سجل (Registry) لكل الأدوات."""
    def __init__(self):
        self._tools = {}

    def register(self, name, tool_class):
        self._tools[name] = tool_class

    def get(self, name):
        return self._tools.get(name)

    def list_tools(self):
        return list(self._tools.keys())
