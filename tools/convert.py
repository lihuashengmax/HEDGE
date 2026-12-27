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
from concurrent.futures import ProcessPoolExecutor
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
    import gc; gc.collect()
    z = np.load(npz)
    has_col = 'colors' in z.files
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
    return dict(faces=int(nf0), faces_web=int(len(fd)), decimated=dec, color=bool(cold is not None), kb_web=round(Path(out_glb).stat().st_size / 1024, 1))


def norm_from_gt(gt_npz):
    v = np.load(gt_npz)['vertices'].astype(np.float64)
    lo, hi = v.min(0), v.max(0); c = (lo + hi) / 2; r = np.linalg.norm(hi - lo) / 2
    return c, 1.0 / r



# ---------------------------------------------------------------------------------------------
# Every group: id, title, ours (method key highlighted), emax (error-map range, None = no maps),
# maxf (face budget), methods [(key, label)], samples [dict(src=dir, dataset, files={key: npz name}, ref=key for
# normalisation, metrics={key: {...}} optional)].  All npz files are in the paper figure's camera frame.
# ---------------------------------------------------------------------------------------------
R = SRC / 'render'; FR = SRC / 'fig_render'; V5 = SRC / 'vis_fig5'; RV = SRC / 'repr_vis'
OURS_VARIANT = os.environ.get('OURS_VARIANT', 'Ours')   # or Ours_holefill
W1_VARIANT = os.environ.get('W1_VARIANT', 'W1')         # or W1hf

def pcr_files(d):
    names = {'Ours': f'{OURS_VARIANT}_err', 'GT': 'GT'}
    out = {}
    for k in ['Ours', 'SALS', 'PrimitiveUDF', 'UNDC', 'GeoUDF', 'LoSF-UDF', 'POCO', 'GIFS', 'CAP-UDF', 'GT']:
        p = d / (names.get(k, f'{k}_err') + '.npz')
        if p.exists(): out[k] = p
    return out

def plain_files(d, keys, prefix=''):
    out = {}
    for k in keys:
        p = d / f'{prefix}{k}.npz'
        if p.exists(): out[k] = p
    return out

def mc_files(d):
    out = {}
    for k in ['W1', 'SIR-SNC', 'SIR-SNC-32', 'V-DMC', 'SparsePCGC', 'G-PCC', 'Draco', 'GT']:
        name = 'GT' if k == 'GT' else (f'{W1_VARIANT}_err' if k == 'W1' else f'{k}_err')
        p = d / f'{name}.npz'
        if p.exists(): out[k] = p
    return out

def stats_mc(path, keys):
    st = json.loads(path.read_text())['methods']; out = {}
    for k in keys:
        x = st.get(W1_VARIANT if k == 'W1' else k)
        if x: out[k] = dict(kb=x['kb'], cd=x['cd'], fscore=x['f'], nc=x['nc'], setting=x['setting'])
    return out

# Per-shape Chamfer distance (run tools/pcr_chamfer.py first; it writes tools/pcr_cd.json)
PCR_CD = json.loads((Path(__file__).parent / 'pcr_cd.json').read_text()) if (Path(__file__).parent / 'pcr_cd.json').exists() else {}
def stats_pcr(path):
    rows = PCR_CD.get(path.parent.name, {})
    return {k: dict(cd=r['cd']) for k, r in rows.items() if k in ('Ours', 'SALS', 'PrimitiveUDF', 'UNDC', 'GeoUDF', 'LoSF-UDF', 'POCO', 'GIFS', 'CAP-UDF') or k == OURS_VARIANT}

PCR_M = [('Ours', 'HEDGE-PCR (Ours)'), ('SALS', 'SALS'), ('PrimitiveUDF', 'PrimitiveUDF'), ('UNDC', 'UNDC'), ('GeoUDF', 'GeoUDF'),
         ('LoSF-UDF', 'LoSF-UDF'), ('POCO', 'POCO'), ('GIFS', 'GIFS'), ('CAP-UDF', 'CAP-UDF'), ('GT', 'Ground Truth')]
MC_M = [('W1', 'HEDGE-MC (Ours)'), ('SIR-SNC', 'SIR-SNC'), ('SIR-SNC-32', 'SIR-SNC-32'), ('V-DMC', 'V-DMC'), ('SparsePCGC', 'SparsePCGC'),
        ('G-PCC', 'G-PCC'), ('Draco', 'Draco'), ('GT', 'Ground Truth')]

groups = []

# 1. point cloud surface reconstruction (Fig. pcr_1)
g = dict(id='pcr', title='ABC & Thingi10K', ours='Ours', emax=0.008, maxf=MAXF, methods=PCR_M, samples=[])
for sid, ds in [('ABC__00019203_1bcd132f82c84761b4e9851d_trimesh_001', 'ABC'),
                ('Non-manifold_ABC__00014452_55263057b8f440a0bb50b260_trimesh_017+00015750_bca56983eee140db9aa4c9a1_trimesh_091', 'Non-manifold ABC'),
                ('Non-manifold_ABC__00019908_f97c002abbfe448d8111d962_trimesh_003+00993520_252f32a9edf1094f9b436c94_trimesh_000', 'Non-manifold ABC'),
                ('Thingi10K__98195', 'Thingi10K'), ('Thingi10K__370518', 'Thingi10K'),
                ('Thin_Thingi10K__58111', 'Thin Thingi10K'), ('Thin_Thingi10K__579370', 'Thin Thingi10K')]:
    g['samples'].append(dict(id=sid.split('__', 1)[1], dataset=ds, files=pcr_files(R / sid / 'work'), metrics=stats_pcr(R / sid / 'stats.json')))
groups.append(g)

# 2. garments & indoor scenes (Fig. pcr_2)
GEN_M = [('Ours', 'HEDGE-PCR (Ours)'), ('SALS', 'SALS'), ('PrimitiveUDF', 'PrimitiveUDF'), ('UNDC', 'UNDC'), ('GeoUDF', 'GeoUDF'), ('GT', 'Ground Truth')]
g = dict(id='gen', title='Garments & indoor scenes', ours='Ours', emax=None, maxf=MAXF, methods=GEN_M, samples=[])
for sid, ds in [('cloth__76-5', 'DeepFashion3D'), ('cloth__567-1', 'DeepFashion3D'),
                ('rooms__rooms_04_00000219', 'Synthetic Rooms'), ('rooms__rooms_05_00000622', 'Synthetic Rooms'), ('rooms__rooms_04_00000165', 'Synthetic Rooms'),
                ('rooms__rooms_05_00000567', 'Synthetic Rooms'), ('rooms__rooms_06_00000409', 'Synthetic Rooms')]:
    g['samples'].append(dict(id=sid.split('__', 1)[1], dataset=ds, files=plain_files(FR / sid / 'work', [k for k, _ in GEN_M])))
groups.append(g)

# 3. detailed shapes (Fig. pcr_4) and the Waymo scene (Fig. pcr_3)
# GT last: Waymo has none, so the other views keep the same positions as for the statues
DET_M = [('Ours', 'HEDGE-PCR (Ours)'), ('SALS', 'SALS'), ('PrimitiveUDF', 'PrimitiveUDF'), ('UNDC', 'UNDC'), ('GeoUDF', 'GeoUDF'),
         ('GT', 'Ground Truth')]
g = dict(id='detail', title='Detailed shapes & LiDAR', ours='Ours', emax=None, maxf=1000000, methods=DET_M, samples=[])
for sid, ds, label in [('detail/wukong', 'Detailed', 'Wukong'), ('detail/loong', 'Detailed', 'Loong'), ('waymo__banner_L45', 'Waymo', 'Waymo')]:
    files = plain_files(FR / sid / 'work', [k for k, _ in DET_M] + ['OursAug'])
    ref = files.get('Ours')   # normalisation always from Ours.npz (input points use the same frame)
    if 'OursAug' in files: files['Ours'] = files.pop('OursAug')   # Waymo: the paper figure uses the noise-augmented model as "Ours"
    g['samples'].append(dict(id=sid.split('/')[-1], dataset=ds, label=label, files=files, ref=ref))
groups.append(g)

# 4. mesh compression (Figs. meshcom_2 / meshcom_4, ShapeNet and the Objaverse-XL pair of meshcom_3)
SN_METRICS = {  # read off renders_final4/panel.png (size KB / CD x1e-3)
    'sn_lamp': {'Draco': (41.35, 6.40), 'G-PCC': (12.76, 4.50), 'SparsePCGC': (21.99, 3.68), 'SIR-SNC': (13.19, 3.07), 'SIR-SNC-32': (12.47, 3.19), 'V-DMC': (15.83, 3.81), 'W1': (12.28, 2.90)},
    'sn_faucet': {'Draco': (13.99, 10.06), 'G-PCC': (3.79, 3.11), 'SparsePCGC': (3.31, 4.70), 'SIR-SNC': (3.36, 2.61), 'SIR-SNC-32': (4.33, 2.82), 'V-DMC': (3.97, 43.43), 'W1': (3.12, 2.25)},
    'sn_chandelier': {'Draco': (47.41, 7.38), 'G-PCC': (44.15, 4.63), 'SparsePCGC': (35.97, 4.41), 'SIR-SNC': (24.54, 3.34), 'SIR-SNC-32': (24.88, 3.38), 'V-DMC': (22.33, 3.87), 'W1': (20.25, 3.13)},
    'sn_airplane': {'Draco': (93.17, 6.16), 'G-PCC': (18.50, 4.49), 'SparsePCGC': (21.24, 4.30), 'SIR-SNC': (10.27, 3.57), 'SIR-SNC-32': (10.74, 3.38), 'V-DMC': (13.51, 30.30), 'W1': (9.85, 2.92)},
    'plant': {'G-PCC': (65.38, 5.04), 'SparsePCGC': (72.47, 5.04), 'SIR-SNC': (51.93, 4.27), 'SIR-SNC-32': (43.35, 4.22), 'W1': (46.36, 4.07)},
    'mech': {'G-PCC': (35.23, 5.15), 'SparsePCGC': (77.50, 4.71), 'SIR-SNC': (40.91, 4.30), 'SIR-SNC-32': (35.58, 4.27), 'W1': (34.62, 4.10)},
}
g = dict(id='mc', title='Decompressed meshes', ours='W1', emax=0.01, maxf=MAXF, methods=MC_M, samples=[])
for base in ['render_view', 'render']:
    for d in sorted((V5 / base).iterdir()):
        if not (d / 'work').is_dir(): continue
        ds, sid = d.name.split('__', 1)
        files = mc_files(d / 'work')
        if 'W1' not in files or any(x['id'] == sid for x in g['samples']): continue   # render_view wins over render
        g['samples'].append(dict(id=sid, dataset=ds, files=files, metrics=stats_mc(d / 'stats.json', files)))
order = {'AOM': 0, 'ScanNet': 1, 'RWTT': 2, 'Objaverse': 3}
g['samples'].sort(key=lambda x: order.get(x['dataset'], 9))
for sn in ['sn_airplane', 'sn_chandelier', 'sn_faucet', 'sn_lamp']:
    d = RV / 'renders_final4' / sn / 'work'
    files = {('W1' if k == 'Ours' else k): p for k, p in plain_files(d, ['Ours', 'SIR-SNC', 'SIR-SNC-32', 'V-DMC', 'SparsePCGC', 'G-PCC', 'Draco'], 'cmp_').items()}
    files['GT'] = d / 'GT.npz'
    g['samples'].append(dict(id=sn, dataset='ShapeNet', files=files, metrics={k: dict(kb=a, cd=b) for k, (a, b) in SN_METRICS[sn].items()}))
for key in ['plant', 'mech']:
    d = RV / 'renders_cmp' / key / 'work'
    files = {('W1' if k == 'Ours' else k): p for k, p in plain_files(d, ['Ours', 'SIR-SNC', 'SIR-SNC-32', 'V-DMC', 'SparsePCGC', 'G-PCC'], 'cmp_').items()}
    files['GT'] = RV / 'renders_v2' / key / 'work' / 'GT.npz'
    g['samples'].append(dict(id=key, dataset='Objaverse-XL', files=files, metrics={k: dict(kb=a, cd=b) for k, (a, b) in SN_METRICS[key].items()}))
groups.append(g)

# 5. representation fidelity (Fig. meshcom_3, left)
REP_M = [('DV-Edge_R512', 'DV-Edge, R=512'), ('DV-Edge_R768', 'DV-Edge, R=768'), ('TSDF_R512', 'TSDF, R=512'), ('Point-Poisson', 'Points + Poisson'), ('GT', 'Ground Truth')]
rep_metrics = json.loads((RV / 'metrics.json').read_text())
g = dict(id='repr', title='Representation fidelity', ours='DV-Edge_R512', emax=None, maxf=1000000, methods=REP_M, samples=[])
for key in ['plant', 'mech']:
    mt = {k: dict(cd=v['chamfer_l1'] * 1e3, scd=v['surface_chamfer_l1'] * 1e3, nc=v['normal_consistency']) for k, v in rep_metrics[key].items() if isinstance(v, dict) and k in dict(REP_M)}
    g['samples'].append(dict(id=rep_metrics[key]['id'], dataset='Objaverse-XL', files=plain_files(RV / 'renders_v2' / key / 'work', [k for k, _ in REP_M]), metrics=mt))
groups.append(g)

# ---------------------------------------------------------------------------------------------
ONLY = os.environ.get('ONLY')   # e.g. ONLY=mc,repr to rebuild some groups and keep the rest of the manifest
old = json.loads((OUT / 'manifest.json').read_text()) if (OUT / 'manifest.json').exists() else dict(groups=[])
old_by_id = {x['id']: x for x in old['groups']}
manifest = dict(tasks=[dict(id='recon', title='Point cloud reconstruction', groups=['pcr', 'gen', 'detail']),
                       dict(id='comp', title='Mesh compression', groups=['mc', 'repr'])], groups=[])
for g in groups:
    if ONLY and g['id'] not in ONLY.split(',') and g['id'] in old_by_id:
        manifest['groups'].append(old_by_id[g['id']]); continue
    out = dict(id=g['id'], title=g['title'], ours=g['ours'], emax=g['emax'], methods=[dict(key=k, label=l) for k, l in g['methods']], samples=[])
    for i, smp in enumerate(g['samples']):
        key = f"{g['id']}{i:02d}"; od = OUT / g['id'] / key; od.mkdir(parents=True, exist_ok=True)
        ref = smp['files'].get('GT') or smp.pop('ref', None) or smp['files'].get(g['ours']) or next(iter(smp['files'].values()))
        c, s = norm_from_gt(ref)
        ent = dict(key=key, dataset=smp['dataset'], id=smp['id'], cam=(-c * s).round(4).tolist(), files={}, info={})
        if smp.get('label'): ent['label'] = smp['label']
        for m, _ in g['methods']:
            if m not in smp['files']: continue
            side = od / f'{m}.json'
            if (od / f'{m}.glb').exists() and side.exists() and os.environ.get('RESUME'):
                info = json.loads(side.read_text())
            else:   # one child process per mesh keeps peak memory to a single mesh
                with ProcessPoolExecutor(1) as ex:
                    info = ex.submit(convert, smp['files'][m], od / f'{m}.glb', c, s, g['maxf']).result()
                side.write_text(json.dumps(info))
            info.update(smp.get('metrics', {}).get(m, {}))
            ent['files'][m] = f"{g['id']}/{key}/{m}.glb"; ent['info'][m] = info
            print(key, m, {k: info[k] for k in ('faces', 'faces_web', 'kb_web')}, flush=True)
        ent['err'] = any(i.get('color') for i in ent['info'].values())
        out['samples'].append(ent)
    manifest['groups'].append(out)
    (OUT / 'manifest.json').write_text(json.dumps(manifest, indent=1))

(OUT / 'manifest.json').write_text(json.dumps(manifest, indent=1))
print('Next: tools/convert_inputs.py (input point clouds), then tools/mc_layout.py (compression tabs as in Figs. 13-15).')
tot = sum(p.stat().st_size for p in OUT.rglob('*.glb')) / 1e6
print(f'TOTAL {tot:.1f} MB')
