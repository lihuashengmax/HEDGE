"""List (and with --yes, delete) mesh files and thumbnails under assets/meshes that manifest.json no longer uses,
e.g. after tools/mc_layout.py left part of the compression results out.

    python tools/remove_unused_meshes.py          # only lists
    python tools/remove_unused_meshes.py --yes    # deletes them
"""
import json, sys
from pathlib import Path
M = Path(__file__).resolve().parent.parent / 'assets' / 'meshes'
man = json.loads((M / 'manifest.json').read_text())
used = {f for g in man['groups'] for s in g['samples'] for f in s['files'].values()}
keys = {s['key'] for g in man['groups'] for s in g['samples']}
unused = [p for p in M.rglob('*.glb') if p.relative_to(M).as_posix() not in used]
unused += [p for p in (M / 'thumbs').glob('*.webp') if p.stem not in keys]
unused += [p for p in M.rglob('*.json') if p.name != 'manifest.json']   # converter sidecars
total = sum(p.stat().st_size for p in unused)
for p in sorted(unused): print(p.relative_to(M))
print(f'{len(unused)} files, {total / 2**20:.0f} MB')
if '--yes' in sys.argv:
    for p in unused: p.unlink()
    for d in sorted(M.rglob('*'), reverse=True):
        if d.is_dir() and not any(d.iterdir()): d.rmdir()
    print('deleted')
