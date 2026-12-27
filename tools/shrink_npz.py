"""Write a half-size copy of the SALS results for the two statues, so they can be added to the project page.

The original SALS.npz files (float64 vertices, int64 faces) are 518-546 MB, too large to hand over.  This saves
float32 vertices and int32 faces (about half the size, geometry unchanged at float32 precision) as SALS_f32.npz
next to each original.  Run from project_page:

    python tools/shrink_npz.py
"""
import os
from pathlib import Path
import numpy as np

SRC = Path(os.environ.get('SALS_SRC', Path(__file__).resolve().parent.parent.parent))
for name in ['wukong', 'loong']:
    src = SRC / 'fig_render' / 'detail' / name / 'work' / 'SALS.npz'
    if not src.exists():
        print('missing', src); continue
    z = np.load(src)
    out = src.with_name('SALS_f32.npz')
    np.savez(out, vertices=z['vertices'].astype(np.float32), faces=z['faces'].astype(np.int32))
    print(name, f"{src.stat().st_size / 2**20:.0f} MB -> {out.stat().st_size / 2**20:.0f} MB", flush=True)
