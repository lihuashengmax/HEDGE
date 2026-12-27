"""Noisy-input reconstruction (Fig. 11, sigma = 0.01): convert render_robust/<sample>/work/* for the project page
and add the 'noise' tab to manifest.json.  Error maps: vertex-to-GT distance in npz coordinates, jet, 0-EMAX.
CDs come from work/metrics.json (paper protocol).

    python tools/noise_convert.py          (needs numpy, trimesh, fast_simplification, scipy, point-cloud-utils, matplotlib, gltfpack)
"""
import json, os, sys, subprocess
from pathlib import Path
import numpy as np, matplotlib, point_cloud_utils as pcu

HERE = Path(__file__).resolve().parent; SITE = HERE.parent; OUT = SITE / 'assets' / 'meshes'
SRC = Path(os.environ.get('SALS_SRC', SITE.parent)); GLTFPACK = os.environ.get('GLTFPACK', 'gltfpack')
EMAX = float(os.environ.get('EMAX', 0.02))
sys.argv = [sys.argv[0], str(OUT)]
src = (HERE / 'convert.py').read_text()
exec(compile(src[:src.index('# ---------------------------------------------------------------------------------------------\n# Every group')], 'convert_head', 'exec'))
sys.path.insert(0, str(HERE)); from convert_inputs import write_points_glb, write_points_glb_q16, have_gltfpack

SAMPLES = [('abc_sals50_orig_noise010__00990546', 'ABC'), ('abc_nm_sals50_orig_noise010__00991623', 'Non-manifold ABC')]
METHODS = [('Clean', 'Clean points', 'InputClean'), ('Input', 'Noisy input (\u03c3 = 0.01)', 'Input'), ('Ours', 'HEDGE-PCR (Ours)', 'HEDGE-PCRs'),
           ('SALS', 'SALS', 'SALSs'), ('PrimitiveUDF', 'PrimitiveUDF', 'PrimitiveUDF'), ('UNDC', 'UNDC', 'UNDCs'),
           ('GeoUDF', 'GeoUDF', 'GeoUDFs'), ('GT', 'Ground Truth', 'GT')]
jet = matplotlib.colormaps['jet']; pack = have_gltfpack()

def pack_glb(raw, out):
    r = subprocess.run([GLTFPACK, '-i', raw, '-o', str(out), '-cc', '-vp', '16'], capture_output=True, text=True, shell=(os.name == 'nt'))
    os.remove(raw)
    if r.returncode: raise RuntimeError(r.stderr)

g = dict(id='noise', title='Noisy inputs (\u03c3 = 0.01)', ours='Ours', emax=EMAX, methods=[dict(key=k, label=l) for k, l, _ in METHODS], samples=[])
for i, (d, ds) in enumerate(SAMPLES):
    w = SRC / 'render_robust' / d / 'work'; key = f'noise{i:02d}'; (OUT / 'noise' / key).mkdir(parents=True, exist_ok=True)
    met = json.loads((w / 'metrics.json').read_text())['methods']
    gz = np.load(w / 'GT.npz'); gv = gz['vertices'].astype(np.float64); gf = np.ascontiguousarray(gz['faces'], np.int32)
    lo, hi = gv.min(0), gv.max(0); c = (lo + hi) / 2; sc = 1 / (np.linalg.norm(hi - lo) / 2)
    files, info = {}, {}
    for k, _, name in METHODS:
        out = OUT / 'noise' / key / f'{k}.glb'; rel = f'noise/{key}/{k}.glb'
        z = np.load(w / f'{name}.npz')
        if 'points' in z.files:                                   # point clouds
            p = (z['points'].astype(np.float64) - c) * sc
            if pack: write_points_glb(str(out) + '.raw.glb', p); pack_glb(str(out) + '.raw.glb', out)
            else: write_points_glb_q16(out, p)
            files[k] = rel; info[k] = dict(points=int(len(p)), kb_web=round(out.stat().st_size / 1024, 1)); continue
        v = (z['vertices'].astype(np.float64) - c) * sc; f = z['faces'].astype(np.int64); nf0 = len(f)
        v, f, _ = clean(v, f, None); v, f, _, dec = decimate(v, f, None, MAXF)
        col = None
        if k != 'GT':
            dist, _, _ = pcu.closest_points_on_mesh(np.ascontiguousarray(v / sc + c), gv, gf)
            col = (jet(np.clip(dist / EMAX, 0, 1))[:, :3] * 255).round().astype(np.uint8)
        write_glb(str(out) + '.raw.glb', v, f, col); pack_glb(str(out) + '.raw.glb', out)
        files[k] = rel
        info[k] = dict(faces=int(nf0), faces_web=int(len(f)), decimated=bool(dec), color=col is not None, kb_web=round(out.stat().st_size / 1024, 1))
        if name in met: info[k]['cd'] = met[name]['CD_x1e3'] / 1000
        if col is not None: print(key, k, 'mean vertex dist %.4f' % dist.mean(), flush=True)
    g['samples'].append(dict(key=key, dataset=ds, id=d.split('__')[1], cam=(-c * sc).round(4).tolist(), files=files, info=info, err=True))

man = json.loads((OUT / 'manifest.json').read_text())
man['groups'] = [x for x in man['groups'] if x['id'] != 'noise']
idx = next(i for i, x in enumerate(man['groups']) if x['id'] == 'pcr') + 1
man['groups'].insert(idx, g)
for t in man['tasks']:
    if t['id'] == 'recon' and 'noise' not in t['groups']: t['groups'].insert(t['groups'].index('pcr') + 1, 'noise')
(OUT / 'manifest.json').write_text(json.dumps(man, indent=1))
print('noise tab:', [(s['key'], list(s['files'])) for s in g['samples']])
