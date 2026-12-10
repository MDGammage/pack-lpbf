"""Made-up parts for the tests, written to a temporary folder."""
import tempfile
from pathlib import Path

import numpy as np
import trimesh


def make(folder: Path | None = None) -> Path:
    folder = Path(folder or tempfile.mkdtemp(prefix="pack-lpbf-"))
    trimesh.creation.box((20, 20, 10)).export(folder / "box.stl")
    outer, inner = trimesh.creation.box((20, 20, 20)), trimesh.creation.box((6, 6, 6))
    inner.invert()
    trimesh.util.concatenate([outer, inner]).export(folder / "void.stl")          # an enclosed void
    trimesh.creation.box((20, 20, 0.2)).export(folder / "thin.stl")               # a 0.2 mm wall
    a, b = trimesh.creation.box((10, 10, 10)), trimesh.creation.box((10, 10, 10))
    b.apply_translation((5, 0, 0))
    trimesh.util.concatenate([a, b]).export(folder / "overlap.stl")              # two solids sharing 500 mm3
    trimesh.creation.box((0.8, 0.6, 0.4)).export(folder / "inch.stl")            # inches exported as mm
    m = trimesh.creation.box((20, 20, 10))
    m.update_faces(np.arange(len(m.faces)) != 0)
    m.export(folder / "open.stl")                                                 # one triangle missing
    trimesh.creation.box((10, 10, 320)).export(folder / "tall.stl")              # taller than an AM250 holds upright
    return folder
