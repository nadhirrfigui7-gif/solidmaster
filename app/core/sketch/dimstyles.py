"""Named dimension styles (Add/Update, Delete, Save to file, Load from file). Persisted in ~/.solidmaster/dim_styles.json"""
import json
import os
from pathlib import Path

STYLE_KEYS = ["precision", "tol_type", "tol_upper", "tol_lower", "tol_precision", "fit", "text", "text2", "parens", "uppercase", "align", "text_pos",
              "dual", "dual_units", "dual_precision", "inward", "split", "arrow_place", "arrow_style", "doc_bend", "bend_len", "doc_line", "line_style",
              "line_w", "ext_same", "doc_ext", "ext_style", "ext_w", "override_units", "units", "font_doc", "font_size"]


class DimStyleStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(os.environ.get("SOLIDMASTER_HOME", Path.home() / ".solidmaster")) / "dim_styles.json"
        self.styles = {}
        self.load()

    def load(self):
        try:
            if self.path.exists():
                self.styles = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[dim styles] load failed: {e}")

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.styles, indent=1), encoding="utf-8")
        except Exception as e:
            print(f"[dim styles] save failed: {e}")

    def names(self):
        return sorted(self.styles)

    def add_or_update(self, name, dim):
        self.styles[name] = {k: dim[k] for k in STYLE_KEYS if k in dim}
        self._save()

    def delete(self, name):
        if self.styles.pop(name, None) is not None:
            self._save()

    def props(self, name):
        return dict(self.styles.get(name, {}))

    def export_file(self, path, name=None):
        data = {name: self.styles[name]} if name else self.styles
        Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")

    def import_file(self, path):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        n = 0
        for k, v in raw.items():
            if isinstance(v, dict):
                self.styles[k] = {a: b for a, b in v.items() if a in STYLE_KEYS}
                n += 1
        self._save()
        return n
