"""STL import (binary + ASCII) -> Mesh"""
import re
import numpy as np
from app.core.features.meshing import Mesh


def load_stl(path):
    data = open(path, "rb").read()
    if len(data) >= 84:
        n = int(np.frombuffer(data[80:84], dtype="<u4")[0])
        if 84 + n * 50 == len(data):
            dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
            tri = np.frombuffer(data[84:], dtype=dt)["v"].reshape(-1, 3)
            return _weld(tri)
    txt = data.decode("utf-8", errors="ignore")
    vs = re.findall(r"vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", txt)
    if not vs:
        raise ValueError("not a valid STL file")
    return _weld(np.asarray(vs, dtype=np.float32))


def _weld(tri):
    tri = np.asarray(tri, dtype=np.float32).reshape(-1, 3)
    uniq, inv = np.unique(np.round(tri, 5), axis=0, return_inverse=True)
    return Mesh(uniq, inv.reshape(-1, 3))
