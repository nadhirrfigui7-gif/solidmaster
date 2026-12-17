"""Wires the professional Smart Dimension into the existing MainWindow (class-level wrappers; one hook line at the end of main_window.py)."""
import math
import traceback
from PySide6.QtCore import QTimer


def _safe(fn):
    code = getattr(fn, "__code__", None)
    n = None if code is None or (code.co_flags & 0x04) else code.co_argcount

    def wrap(*a, **k):
        try:
            return fn(*(a if n is None else a[:n]), **k)
        except Exception:
            traceback.print_exc()
    wrap.__name__ = getattr(fn, "__name__", "wrapped")
    return wrap


def _px_per_mm(win):
    v = win.viewport.view
    d = float(v.opts.get("distance", 180.0))
    fov = math.radians(float(v.opts.get("fov", 60.0)))
    return max(0.05, v.height() / (2.0 * d * math.tan(fov / 2.0)))


def _sync_overlay_scale(self):
    self.sketch_overlay.set_scale(_px_per_mm(self))


def _on_overlay_zoom(self, factor):
    v = self.viewport.view
    v.setCameraPosition(distance=max(8.0, min(5000.0, float(v.opts.get("distance", 180.0)) * float(factor))))
    v.update()
    self._sync_overlay_scale()


def _open_dimension_ui(self, did, x, y):
    self.dimension_panel.load(did)
    self.left_stack.setCurrentWidget(self.dimension_panel)
    self.modify_dimension.open(did, x, y)


def _perform_undo(self):
    if not self.active_sketch_plane:
        if self.undo_stack.canUndo():
            self.undo_stack.undo()
        return
    self.modify_dimension.hide()
    if self.sketch_overlay.undo_last_snapshot():
        if self.undo_stack.canUndo():
            self.undo_stack.undo()
        if self.history_list.count() > 0:
            self.history_list.takeItem(self.history_list.count() - 1)
        self._refresh_shaded_contours()
        if self.dimension_panel.did is not None and self.sketch_manager.find_dimension(self.dimension_panel.did) is None:
            self.dimension_panel.show_idle()
        else:
            self.dimension_panel.load(self.dimension_panel.did) if self.dimension_panel.did is not None else None


def _on_history_recorded(self, label):
    from app.ui.main_window import SimpleUndoCommand
    self.history_list.addItem(label)
    self.history_list.scrollToBottom()
    self.undo_stack.push(SimpleUndoCommand(label))        # sketch undo is done by _perform_undo: no double undo
    self._refresh_shaded_contours()


def apply_overrides(MainWindow):
    from PySide6.QtCore import Qt
    from app.ui.dimension_panel import make_dimension_icon
    MW = MainWindow
    for fn in (_sync_overlay_scale, _on_overlay_zoom, _open_dimension_ui, _perform_undo, _on_history_recorded):
        setattr(MW, fn.__name__, _safe(fn))

    orig_dim = MW._prompt_direct_dimension

    def _prompt_direct_dimension(self):
        if self.active_sketch_plane:
            self.start_drawing("Smart Dimension")
        else:
            orig_dim(self)
    MW._prompt_direct_dimension = _safe(_prompt_direct_dimension)

    orig_start = MW.start_sketch

    def start_sketch(self, plane_name):
        self.sketch_manager.reset()
        self.sketch_manager.sketch_label = f"Sketch{len(self.sketches) + 1}"
        self.sketch_overlay.clear_selection()
        orig_start(self, plane_name)
        self._sync_overlay_scale()
    MW.start_sketch = _safe(start_sketch)

    orig_exit = MW.exit_sketch

    def exit_sketch(self):
        was, idx = bool(self.active_sketch_plane), self.current_sketch_index
        self.modify_dimension.hide()
        self.dimension_panel.commit()
        orig_exit(self)
        if was and 0 <= idx < len(self.sketches):
            self.sketches[idx]["state"] = self.sketch_manager.export_state()
            self.sketch_overlay.clear_selection()
        self.dimension_panel.show_idle()
        if self.left_stack.currentWidget() is self.dimension_panel:
            self._switch_left_tab(0)
    MW.exit_sketch = _safe(exit_sketch)

    orig_edit = MW.edit_sketch

    def edit_sketch(self, idx):
        if not (0 <= idx < len(self.sketches)):
            return
        self.sketch_manager.reset()
        orig_edit(self, idx)
        st = self.sketches[idx].get("state")
        if st:
            self.sketch_manager.import_state(st)
        self.sketch_manager.sketch_label = f"Sketch{idx + 1}"
        self.sketch_overlay.rebuild_sketch()
        self._sync_overlay_scale()
    MW.edit_sketch = _safe(edit_sketch)

    orig_act = MW._on_tool_activated

    def _on_tool_activated(self, tool_name):
        if tool_name and "Dimension" in str(tool_name):
            self._tool_active = True
            self._refresh_transient_tabs_visibility()
            self.left_stack.setCurrentWidget(self.dimension_panel)
            self.dimension_panel.show_idle()
        else:
            orig_act(self, tool_name)
    MW._on_tool_activated = _safe(_on_tool_activated)

    orig_deact = MW._on_tool_deactivated

    def _on_tool_deactivated(self):
        orig_deact(self)
        self.modify_dimension.hide()
        if self.left_stack.currentWidget() is self.dimension_panel and self.sketch_overlay.selected_dim is None:
            self._switch_left_tab(0)
    MW._on_tool_deactivated = _safe(_on_tool_deactivated)

    orig_sk = MW._build_sketch_tab

    def _build_sketch_tab(self):
        orig_sk(self)
        if self._tool_buttons:
            self._tool_buttons[0].setIcon(make_dimension_icon())      # first registered tool = the Smart Dimension drop-down
            self._tool_buttons[0].setToolTip("Smart Dimension")
    MW._build_sketch_tab = _safe(_build_sketch_tab)

    orig_filter = MW.eventFilter

    def eventFilter(self, obj, event):
        r = orig_filter(self, obj, event)
        try:
            if obj is self.viewport.view and event.type() == 14:
                QTimer.singleShot(0, self._sync_overlay_scale)
        except Exception:
            pass
        return r
    MW.eventFilter = eventFilter

    orig_init = MW.__init__

    def __init__(self, *a, **k):
        orig_init(self, *a, **k)
        try:
            _post_init(self)
        except Exception:
            traceback.print_exc()
    MW.__init__ = __init__


def _post_init(win):
    from app.ui.dimension_panel import DimensionPanel, ModifyDimensionPopup
    win.dimension_panel = DimensionPanel(win)
    win.left_stack.addWidget(win.dimension_panel)
    win.modify_dimension = ModifyDimensionPopup(win, win.sketch_overlay)
    ov = win.sketch_overlay
    ov.dimensionEdit.connect(win._open_dimension_ui)
    ov.dimensionSelected.connect(win.dimension_panel.on_selected)
    ov.zoomRequested.connect(win._on_overlay_zoom)
    win._sync_overlay_scale()
