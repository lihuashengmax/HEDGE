"""Convert the paper's visualisation meshes (npz, camera space) into meshopt-compressed GLB files
for the project page viewer, plus a manifest with per-sample camera + metrics.

  pip install numpy scipy trimesh fast-simplification
  npm install -g gltfpack
  python tools/convert.py assets/meshes            (run from the project_page folder)

Environment variables:
  SALS_SRC      folder holding render/, fig_render/, vis_fig5/   (default: parent of project_page)
  GLTFPACK      gltfpack executable                             (default: gltfpack on PATH)
  MAXF          face budget per mesh before simplification      (default: 300000)
  OURS_VARIANT  Ours | Ours_holefill                            (default: Ours)
  W1_VARIANT    W1 | W1hf                                       (default: W1)
Thumbnails are rendered separately (see README).
"""
import json, struct, subprocess, sys, os
from pathlib import Path
import numpy as np
import trimesh
from scipy.spatial import cKDTree

SRC = Path(os.environ.get('SALS_SRC', Path(__file__).resolve().parents[2]))
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
GLTFPACK = os.environ.get('GLTFPACK', 'gltfpack')
MAXF = int(os.environ.get('MAXF', 300000))


def write_glb(path, v, f, col=None):
    v = np.ascontiguousarray(v, np.float32); f = np.ascontiguousarray(f, np.uint32)
    bufs, views, acc = [], [], []
    def add(arr, target, comp, typ, norm=False, mm=False):
        off = sum(len(b) for b in bufs); data = arr.tobytes(); pad = (-len(data)) % 4
        bufs.append(data + b'\0' * pad)
        views.append(dict(buffer=0, byteOffset=off, byteLength=len(data), target=target))
        a = dict(bufferView=len(views) - 1, componentType=comp, count=int(arr.shape[0] if typ != 'SCALAR' else arr.size), type=typ)
        if norm: a['normalized'] = True
        if mm: a['min'] = arr.min(0).tolist(); a['max'] = arr.max(0).tolist()
        acc.append(a); return len(acc) - 1
    ip = add(v, 34962, 5126, 'VEC3', mm=True)
    attrs = dict(POSITION=ip)
    if col is not None:
        c = np.concatenate([col, np.full((len(col), 1), 255, np.uint8)], 1)
        attrs['COLOR_0'] = add(np.ascontiguousarray(c, np.uint8), 34962, 5121, 'VEC4', norm=True)
    ii = add(f.reshape(-1), 34963, 5125, 'SCALAR')
    blob = b''.join(bufs)
    gltf = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
                meshes=[dict(primitives=[dict(attributes=attrs, indices=ii, mode=4, material=0)])],
                materials=[dict(pbrMetallicRoughness=dict(baseColorFactor=[1, 1, 1, 1], metallicFactor=0, roughnessFactor=1))],
                buffers=[dict(byteLength=len(blob))], bufferViews=views, accessors=acc)
    js = json.dumps(gltf).encode(); js += b' ' * ((-len(js)) % 4)
    out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob))
    out += struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(blob), 0x004E4942) + blob
    Path(path).write_bytes(out)


def clean(v, f, col):
    m = trimesh.Trimesh(v, f, process=False)
    m.merge_vertices()           # triangle soups (CAP-UDF etc.)
    m.update_faces(m.nondegenerate_faces())
    m.remove_unreferenced_vertices()
    v2 = np.asarray(m.vertices); f2 = np.asarray(m.faces)
    if col is not None:
        col = col[cKDTree(v).query(v2)[1]]   # positions are unchanged, so nearest = same vertex
    return v2, f2, col


def decimate(v, f, col, maxf):
    if len(f) <= maxf: return v, f, col, False
    import fast_simplification
    vv, ff = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32), target_reduction=1 - maxf / len(f), agg=7)
    vv = np.asarray(vv, np.float64); ff = np.asarray(ff, np.int64)
    if col is not None: col = col[cKDTree(v).query(vv)[1]]
    return vv, ff, col, True


def convert(npz, out_glb, c, s, maxf=MAXF):
    z = np.load(npz)
    v = z['vertices'].astype(np.float64); f = z['faces'].astype(np.int64)
    col = (np.clip(z['colors'], 0, 1) * 255 + .5).astype(np.uint8) if 'colors' in z.files else None
    nf0 = len(f)
    v = (v - c) * s
    if col is not None and len(col) != len(z['vertices']): col = None
    vc, fc, colc = clean(v, f, col)
    vd, fd, cold, dec = decimate(vc, fc, colc, maxf)
    tmp = str(out_glb) + '.raw.glb'
    write_glb(tmp, vd, fd, cold)
    r = subprocess.run([GLTFPACK, '-i', tmp, '-o', str(out_glb), '-cc', '-vp', '16'], capture_output=True, text=True, shell=(os.name == 'nt'))
    os.remove(tmp)
    if r.returncode: raise RuntimeError(r.stderr)
    return dict(faces=int(nf0), faces_web=int(len(fd)), decimated=dec, kb_web=round(Path(out_glb).stat().st_size / 1024, 1))


def norm_from_gt(gt_npz):
    v = np.load(gt_npz)['vertices'].astype(np.float64)
    lo, hi = v.min(0), v.max(0); c = (lo + hi) / 2; r = np.linalg.norm(hi - lo) / 2
    return c, 1.0 / r


manifest = dict(groups=[])

# ---------------- Point cloud surface reconstruction ----------------
PCR_METHODS = [('Ours', 'HEDGE-PCR (Ours)'), ('SALS', 'SALS'), ('PrimitiveUDF', 'PrimitiveUDF'), ('UNDC', 'UNDC'),
               ('GeoUDF', 'GeoUDF'), ('LoSF-UDF', 'LoSF-UDF'), ('POCO', 'POCO'), ('GIFS', 'GIFS'), ('CAP-UDF', 'CAP-UDF'), ('GT', 'Ground Truth')]
PCR_SAMPLES = [
    ('ABC__00019203_1bcd132f82c84761b4e9851d_trimesh_001', 'ABC'),
    ('Non-manifold_ABC__00014452_55263057b8f440a0bb50b260_trimesh_017+00015750_bca56983eee140db9aa4c9a1_trimesh_091', 'Non-manifold ABC'),
    ('Non-manifold_ABC__00019908_f97c002abbfe448d8111d962_trimesh_003+00993520_252f32a9edf1094f9b436c94_trimesh_000', 'Non-manifold ABC'),
    ('Thingi10K__98195', 'Thingi10K'),
    ('Thingi10K__370518', 'Thingi10K'),
    ('Thin_Thingi10K__58111', 'Thin Thingi10K'),
    ('Thin_Thingi10K__579370', 'Thin Thingi10K'),
]
OURS_VARIANT = os.environ.get('OURS_VARIANT', 'Ours')   # or Ours_holefill
grp = dict(id='pcr', title='Surface reconstruction', ours='Ours', emax=0.008,
           methods=[dict(key=k, label=l) for k, l in PCR_METHODS], samples=[])
for i, (sid, ds) in enumerate(PCR_SAMPLES):
    d = SRC / 'render' / sid / 'work'
    c, s = norm_from_gt(d / 'GT.npz')
    stats = json.loads((SRC / 'render' / sid / 'stats.json').read_text())
    key = f'pcr{i:02d}'; od = OUT / 'pcr' / key; od.mkdir(parents=True, exist_ok=True)
    smp = dict(key=key, dataset=ds, id=sid.split('__', 1)[1], cam=(-c * s).round(4).tolist(), files={}, info={})
    for m, _ in PCR_METHODS:
        src = d / ('GT.npz' if m == 'GT' else (f'{OURS_VARIANT}_err.npz' if m == 'Ours' else f'{m}_err.npz'))
        info = convert(src, od / f'{m}.glb', c, s)
        if m in stats: info['err_mean'] = stats[m]['vertex_dist_mean']
        smp['files'][m] = f'pcr/{key}/{m}.glb'; smp['info'][m] = info
        print(key, m, info, flush=True)
    grp['samples'].append(smp)
manifest['groups'].append(grp)

# ---------------- Generalisation (DeepFashion3D / Synthetic Rooms) ----------------
GEN_METHODS = [('Ours', 'HEDGE-PCR (Ours)'), ('SALS', 'SALS'), ('PrimitiveUDF', 'PrimitiveUDF'), ('UNDC', 'UNDC'), ('GeoUDF', 'GeoUDF'), ('GT', 'Ground Truth')]
GEN_SAMPLES = [('cloth__76-5', 'DeepFashion3D'), ('cloth__567-1', 'DeepFashion3D'),
               ('rooms__rooms_04_00000219', 'Synthetic Rooms'), ('rooms__rooms_05_00000622', 'Synthetic Rooms')]
grp = dict(id='gen', title='Garments & indoor scenes', ours='Ours',
           methods=[dict(key=k, label=l) for k, l in GEN_METHODS], samples=[])
for i, (sid, ds) in enumerate(GEN_SAMPLES):
    d = SRC / 'fig_render' / sid / 'work'
    ref = d / 'GT.npz' if (d / 'GT.npz').exists() else d / 'Ours.npz'
    c, s = norm_from_gt(ref)
    key = f'gen{i:02d}'; od = OUT / 'gen' / key; od.mkdir(parents=True, exist_ok=True)
    smp = dict(key=key, dataset=ds, id=sid.split('__', 1)[1], cam=(-c * s).round(4).tolist(), files={}, info={})
    for m, _ in GEN_METHODS:
        src = d / f'{m}.npz'
        if not src.exists(): continue
        info = convert(src, od / f'{m}.glb', c, s)
        smp['files'][m] = f'gen/{key}/{m}.glb'; smp['info'][m] = info
        print(key, m, info, flush=True)
    grp['samples'].append(smp)
manifest['groups'].append(grp)

# ---------------- Mesh compression ----------------
MC_METHODS = [('W1', 'HEDGE-MC (Ours)'), ('SIR-SNC-32', 'SIR-SNC'), ('V-DMC', 'V-DMC'), ('SparsePCGC', 'SparsePCGC'),
              ('G-PCC', 'G-PCC'), ('Draco', 'Draco'), ('GT', 'Ground Truth')]
MC_SAMPLES = [('RWTT__RWT071__dragon', 'RWTT'), ('AOM__candle_stick_C0-L5_deq_tri', 'AOM'),
              ('AOM__orbiter_space_shutter_C0-L5_deq_tri', 'AOM'),
              ('Objaverse__objaverse_4e4d4126ca826066678d4ef5a81cf1125100c5d25cf171169b2ae0441ddee532', 'Objaverse'),
              ('ScanNet__scene0063_00', 'ScanNet'), ('ScanNet__scene0526_01', 'ScanNet')]
W1_VARIANT = os.environ.get('W1_VARIANT', 'W1')   # or W1hf
grp = dict(id='mc', title='Mesh compression', ours='W1', emax=0.01,
           methods=[dict(key=k, label=l) for k, l in MC_METHODS], samples=[])
for i, (sid, ds) in enumerate(MC_SAMPLES):
    base = SRC / 'vis_fig5' / 'render_view' / sid; d = base / 'work'
    c, s = norm_from_gt(d / 'GT.npz')
    stats = json.loads((base / 'stats.json').read_text())['methods']
    key = f'mc{i:02d}'; od = OUT / 'mc' / key; od.mkdir(parents=True, exist_ok=True)
    smp = dict(key=key, dataset=ds, id=sid.split('__', 1)[1], cam=(-c * s).round(4).tolist(), files={}, info={})
    for m, _ in MC_METHODS:
        src = d / ('GT.npz' if m == 'GT' else (f'{W1_VARIANT}_err.npz' if m == 'W1' else f'{m}_err.npz'))
        info = convert(src, od / f'{m}.glb', c, s)
        st = stats.get(W1_VARIANT if m == 'W1' else m)
        if st: info.update(kb=st['kb'], cd=st['cd'], fscore=st['f'], nc=st['nc'], setting=st['setting'])
        smp['files'][m] = f'mc/{key}/{m}.glb'; smp['info'][m] = info
        print(key, m, info, flush=True)
    grp['samples'].append(smp)
manifest['groups'].append(grp)

(OUT / 'manifest.json').write_text(json.dumps(manifest, indent=1))
tot = sum(p.stat().st_size for p in OUT.rglob('*.glb')) / 1e6
print(f'TOTAL {tot:.1f} MB')
