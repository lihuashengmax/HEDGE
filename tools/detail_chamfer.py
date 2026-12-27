"""Per-shape Chamfer distance for the two detailed statues (same definition as pcr_chamfer.py):
mean of the two point-to-surface distances, 100K area-weighted samples each way, on the full-resolution
meshes in fig_render/detail/<name>/work/*.npz, in their original coordinates.  Writes tools/detail_cd.json."""
import numpy as np, trimesh, os, json, gc
import point_cloud_utils as pcu
SRC = os.environ.get('SALS_SRC', os.path.join(os.path.dirname(__file__), '..', '..'))
def load(p):
    d = np.load(p); return np.ascontiguousarray(d['vertices'], np.float64), np.ascontiguousarray(d['faces'], np.int32)
def samp(v, f, n=100000):
    p, _ = trimesh.sample.sample_surface(trimesh.Trimesh(v, f, process=False), n, seed=0); return np.ascontiguousarray(p)
out = {}
for name in ['wukong', 'loong']:
    w = os.path.join(SRC, 'fig_render', 'detail', name, 'work')
    gv, gf = load(os.path.join(w, 'GT.npz')); P = samp(gv, gf); rows = {}
    for m in ['Ours', 'SALS', 'PrimitiveUDF', 'UNDC', 'GeoUDF']:
        p = os.path.join(w, m + '.npz')
        if m == 'SALS' and os.path.exists(os.path.join(w, 'SALS_f32.npz')): p = os.path.join(w, 'SALS_f32.npz')   # half-size copy, see shrink_npz.py
        v, f = load(p)
        a, _, _ = pcu.closest_points_on_mesh(samp(v, f), gv, gf)
        c, _, _ = pcu.closest_points_on_mesh(P, v, f)
        rows[m] = dict(acc=float(a.mean()), comp=float(c.mean()), cd=float((a.mean() + c.mean()) / 2))
        print(name, '%-13s CD %.4f  acc %.4f  comp %.4f (x1e-3)' % (m, rows[m]['cd'] * 1e3, rows[m]['acc'] * 1e3, rows[m]['comp'] * 1e3), flush=True)
        del v, f; gc.collect()
    out[name] = rows
json.dump(out, open(os.path.join(os.path.dirname(__file__), 'detail_cd.json'), 'w'), indent=1)
