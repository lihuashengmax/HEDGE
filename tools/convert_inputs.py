"""Add the input point clouds to the project page viewer.

The figure pipeline stores each input point cloud as Input.npz: a mesh made of one small sphere per point
(vertices, faces).  This script recovers the point centres, normalises them exactly like the meshes of the
same sample (centre/scale from GT.npz, see convert.py), writes a meshopt-compressed point-cloud GLB per
sample and registers it in manifest.json as method "Input".

    python tools/convert_inputs.py                      # all samples whose Input.npz exists
    SALS_SRC=C:/.../tpami_vis python tools/convert_inputs.py

Needs numpy.  gltfpack is used when it is installed (smaller files); without it the script writes a
16-bit quantised GLB itself.  Samples that already have an Input.glb are skipped (FORCE=1 redoes them).  Input.npz files of the detailed statues and the Waymo scene
are about 1.2 GB each; that is fine locally, the script reads one at a time.
"""
import json, os, struct, subprocess, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
SITE = HERE.parent
SRC = Path(os.environ.get('SALS_SRC', SITE.parent))
GLTFPACK = os.environ.get('GLTFPACK', 'gltfpack')
MAN = SITE / 'assets' / 'meshes' / 'manifest.json'

# sample key prefix -> folder holding work/Input.npz and work/GT.npz
def source_dir(group, s):
    if group == 'pcr':
        hits = [p for p in (SRC / 'render').glob('*__' + s['id']) if p.is_dir()]
        return hits[0] / 'work' if hits else None
    if group == 'gen':
        pre = 'cloth__' if s['dataset'] == 'DeepFashion3D' else 'rooms__'
        return SRC / 'fig_render' / (pre + s['id']) / 'work'
    if group == 'detail':
        name = {'Wukong': 'detail/wukong', 'Loong': 'detail/loong'}.get(s.get('label') or s['id'], None)
        if name is None and 'waymo' in s['id'].lower(): name = 'waymo__banner_L45'
        if name is None: name = 'detail/' + s['id'].lower()
        return SRC / 'fig_render' / name / 'work'
    return None


def sphere_centres(v, f):
    """Each point is drawn as a closed sphere with the same vertex count; the faces of sphere i only use
    vertices [i*k, (i+1)*k).  Find k from the first face that starts a new sphere."""
    fmin = f.min(1)
    run_max = np.maximum.accumulate(f.max(1))
    j = np.argmax(fmin[1:] > run_max[:-1]) + 1
    k = int(run_max[j - 1] + 1)
    assert len(v) % k == 0, (len(v), k)
    return v.reshape(-1, k, 3).mean(1)


def norm_from(gt_npz):
    v = np.load(gt_npz)['vertices'].astype(np.float64)
    lo, hi = v.min(0), v.max(0)
    return (lo + hi) / 2, 1.0 / (np.linalg.norm(hi - lo) / 2)


def write_points_glb(path, p):
    p = np.ascontiguousarray(p, np.float32); data = p.tobytes()
    gltf = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)],
                meshes=[dict(primitives=[dict(attributes=dict(POSITION=0), mode=0)])],
                buffers=[dict(byteLength=len(data))],
                bufferViews=[dict(buffer=0, byteOffset=0, byteLength=len(data), target=34962)],
                accessors=[dict(bufferView=0, componentType=5126, count=len(p), type='VEC3', min=p.min(0).tolist(), max=p.max(0).tolist())])
    js = json.dumps(gltf).encode(); js += b' ' * ((-len(js)) % 4)
    out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(data))
    out += struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(data), 0x004E4942) + data
    Path(path).write_bytes(out)


def write_points_glb_q16(path, p):
    """16-bit quantised positions (KHR_mesh_quantization), no external tools needed."""
    lo = p.min(0); hi = p.max(0); ext = np.maximum(hi - lo, 1e-9)
    q = np.round((p - lo) / ext * 65535).astype(np.uint16)
    q4 = np.zeros((len(q), 4), np.uint16); q4[:, :3] = q          # 8-byte stride keeps attributes 4-byte aligned
    data = q4.tobytes()
    gltf = dict(asset=dict(version='2.0'), extensionsUsed=['KHR_mesh_quantization'], extensionsRequired=['KHR_mesh_quantization'],
                scene=0, scenes=[dict(nodes=[0])],
                nodes=[dict(mesh=0, translation=lo.tolist(), scale=ext.tolist())],
                meshes=[dict(primitives=[dict(attributes=dict(POSITION=0), mode=0)])],
                buffers=[dict(byteLength=len(data))],
                bufferViews=[dict(buffer=0, byteOffset=0, byteLength=len(data), byteStride=8, target=34962)],
                accessors=[dict(bufferView=0, componentType=5123, normalized=True, count=len(q), type='VEC3',
                                min=q.min(0).astype(int).tolist(), max=q.max(0).astype(int).tolist())])
    js = json.dumps(gltf).encode(); js += b' ' * ((-len(js)) % 4)
    out = struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(data))
    out += struct.pack('<II', len(js), 0x4E4F534A) + js + struct.pack('<II', len(data), 0x004E4942) + data
    Path(path).write_bytes(out)


def have_gltfpack():
    import shutil
    return shutil.which(GLTFPACK) is not None and not os.environ.get('NO_GLTFPACK')


def main():
    use_pack = have_gltfpack()
    print('gltfpack:', 'yes' if use_pack else 'not found, writing 16-bit GLB directly', flush=True)
    man = json.loads(MAN.read_text())
    for g in man['groups']:
        if g['id'] not in ('pcr', 'gen', 'detail'): continue
        for s in g['samples']:
            out = SITE / 'assets' / 'meshes' / g['id'] / s['key'] / 'Input.glb'
            if out.exists() and 'Input' in s['files'] and not os.environ.get('FORCE'):
                print('done already', s['key']); continue
            d = source_dir(g['id'], s)
            if d is None or not (d / 'Input.npz').exists():
                print('skip', s['key'], d); continue
            z = np.load(d / 'Input.npz')
            pts = sphere_centres(z['vertices'].astype(np.float64), z['faces'])
            del z
            c, sc = norm_from(d / 'GT.npz') if (d / 'GT.npz').exists() else norm_from(d / (g['ours'] + '.npz'))
            pts = (pts - c) * sc
            out.parent.mkdir(parents=True, exist_ok=True)
            if use_pack:
                tmp = str(out) + '.raw.glb'; write_points_glb(tmp, pts)
                r = subprocess.run([GLTFPACK, '-i', tmp, '-o', str(out), '-cc', '-vp', '16'], capture_output=True, text=True, shell=(os.name == 'nt'))
                os.remove(tmp)
                if r.returncode:   # gltfpack failed: fall back to the self-written file
                    print('gltfpack failed, writing 16-bit GLB directly:', r.stderr.strip()[:200]); write_points_glb_q16(out, pts)
            else:
                write_points_glb_q16(out, pts)
            s['files'] = {'Input': f"{g['id']}/{s['key']}/Input.glb", **{k: v for k, v in s['files'].items() if k != 'Input'}}
            s['info']['Input'] = dict(points=int(len(pts)), kb_web=round(out.stat().st_size / 1024, 1))
            print(s['key'], len(pts), 'points', s['info']['Input']['kb_web'], 'KB', flush=True)
            if not any(m['key'] == 'Input' for m in g['methods']): g['methods'].insert(0, dict(key='Input', label='Input points'))
            MAN.write_text(json.dumps(man, indent=1))
        if not any(m['key'] == 'Input' for m in g['methods']):
            g['methods'].insert(0, dict(key='Input', label='Input points'))
    MAN.write_text(json.dumps(man, indent=1))


if __name__ == '__main__':
    main()
