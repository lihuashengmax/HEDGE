"""Arrange the mesh-compression part of manifest.json like the paper's figures (run after convert.py):

  mc   Fig. 13  AOM, ScanNet, RWTT, Objaverse   decompressed meshes + error maps (0-0.01)
  sn   Fig. 14  ShapeNet                         decompressed meshes
  repr Fig. 15  Objaverse-XL                     representations (top row) + decompressed meshes (bottom row)

Everything else from the compression experiments is left out.  The paper's "SIR-SNC" is the SIR-SNC-32 output
(the figure annotations and renders match those files).  Sizes / CDs for Figs. 14 and 15 are the figure's own
annotations.

    python tools/mc_layout.py
"""
import json
from pathlib import Path

MAN = Path(__file__).resolve().parent.parent / 'assets' / 'meshes' / 'manifest.json'

FIG13 = ['candle_stick_C0-L5_deq_tri', 'orbiter_space_shutter_C0-L5_deq_tri', 'scene0063_00', 'scene0526_01',
         'RWT071__dragon', 'objaverse_4e4d4126ca826066678d4ef5a81cf1125100c5d25cf171169b2ae0441ddee532']
FIG14 = {  # size KB, CD x1e-3, as annotated in Fig. 14
    'sn_airplane':   {'W1': (9.85, 2.92), 'V-DMC': (36.55, 3.98), 'SIR-SNC-32': (10.74, 3.57), 'SparsePCGC': (21.24, 4.30), 'G-PCC': (18.50, 4.49)},
    'sn_chandelier': {'W1': (20.25, 3.13), 'V-DMC': (22.33, 3.87), 'SIR-SNC-32': (24.87, 3.38), 'SparsePCGC': (35.97, 4.41), 'G-PCC': (44.15, 4.63)},
    'sn_faucet':     {'W1': (3.13, 2.25), 'V-DMC': (4.23, 4.00), 'SIR-SNC-32': (4.33, 2.82), 'SparsePCGC': (3.31, 4.70), 'G-PCC': (3.79, 3.11)},
    'sn_lamp':       {'W1': (12.28, 2.90), 'V-DMC': (15.83, 3.81), 'SIR-SNC-32': (13.19, 3.19), 'SparsePCGC': (21.99, 3.68), 'G-PCC': (12.76, 4.50)},
}
FIG15 = {  # decompression row of Fig. 15
    'plant': {'G-PCC': (65.38, 5.04), 'SparsePCGC': (72.47, 5.04), 'SIR-SNC-32': (51.93, 4.27), 'W1': (46.36, 4.06)},
    'mech':  {'G-PCC': (35.22, 5.15), 'SparsePCGC': (77.50, 4.71), 'SIR-SNC-32': (40.91, 4.30), 'W1': (34.62, 4.10)},
}

m = json.loads(MAN.read_text())
by_id = {g['id']: g for g in m['groups']}
mc, rp = by_id['mc'], by_id['repr']
if mc.get('layout') == 'figures':
    raise SystemExit('manifest is already arranged by figure')
samples = {s['id']: s for s in mc['samples']}

def keep(s, keys):
    s['files'] = {k: s['files'][k] for k in keys if k in s['files']}
    s['info'] = {k: s['info'][k] for k in s['files']}
    return s

g13 = dict(id='mc', title='AOM, ScanNet, RWTT & Objaverse', ours='W1', emax=mc['emax'], layout='figures',
           methods=[dict(key='W1', label='HEDGE-MC (Ours)'), dict(key='SIR-SNC-32', label='SIR-SNC'), dict(key='V-DMC', label='V-DMC'),
                    dict(key='SparsePCGC', label='SparsePCGC'), dict(key='G-PCC', label='G-PCC'), dict(key='Draco', label='Draco'),
                    dict(key='GT', label='Ground Truth')],
           samples=[keep(samples[i], ['W1', 'SIR-SNC-32', 'V-DMC', 'SparsePCGC', 'G-PCC', 'Draco', 'GT']) for i in FIG13])

g14 = dict(id='sn', title='ShapeNet', ours='W1', emax=0.01,
           methods=[dict(key='W1', label='HEDGE-MC (Ours)'), dict(key='V-DMC', label='V-DMC'), dict(key='SIR-SNC-32', label='SIR-SNC'),
                    dict(key='SparsePCGC', label='SparsePCGC'), dict(key='G-PCC', label='G-PCC'), dict(key='GT', label='Ground Truth')],
           samples=[])
for sid, nums in FIG14.items():
    s = keep(samples[sid], ['W1', 'V-DMC', 'SIR-SNC-32', 'SparsePCGC', 'G-PCC', 'GT'])
    s['label'] = sid[3:].capitalize()
    for k, (kb, cd) in nums.items():
        if k in s['info']: s['info'][k].update(kb=kb, cd=cd)
    g14['samples'].append(s)

# Fig. 15: one sample per shape, the representation meshes and the decompressed meshes side by side
g15 = dict(id='repr', title='Representation & compression', ours='W1', ours_also=['DV-Edge_R512'], emax=0.01,
           methods=[dict(key='GT', label='Ground Truth'), dict(key='Point-Poisson', label='Point-Poisson'), dict(key='TSDF_R512', label='TSDF (R=512)'),
                    dict(key='DV-Edge_R512', label='DV-Edge (Ours, R=512)'), dict(key='G-PCC', label='G-PCC'), dict(key='SparsePCGC', label='SparsePCGC'),
                    dict(key='SIR-SNC-32', label='SIR-SNC'), dict(key='W1', label='HEDGE-MC (Ours)')],
           samples=[])
for rs, sid in zip(rp['samples'], ['plant', 'mech']):
    d = samples[sid]
    files = {k: rs['files'][k] for k in ['GT', 'Point-Poisson', 'TSDF_R512', 'DV-Edge_R512']}
    files.update({k: d['files'][k] for k in ['G-PCC', 'SparsePCGC', 'SIR-SNC-32', 'W1']})
    info = {k: rs['info'][k] for k in ['GT', 'Point-Poisson', 'TSDF_R512', 'DV-Edge_R512']}
    info.update({k: dict(d['info'][k]) for k in ['G-PCC', 'SparsePCGC', 'SIR-SNC-32', 'W1']})
    for k, (kb, cd) in FIG15[sid].items(): info[k].update(kb=kb, cd=cd)
    g15['samples'].append(dict(key=rs['key'], dataset='Objaverse-XL', id=sid, label=sid.capitalize(), cam=rs['cam'], files=files, info=info, err=any(i.get('color') for k, i in info.items() if k != 'GT')))

m['groups'] = [g for g in m['groups'] if g['id'] not in ('mc', 'repr')] + [g13, g14, g15]
for t in m['tasks']:
    if t['id'] == 'comp': t['groups'] = ['mc', 'sn', 'repr']
MAN.write_text(json.dumps(m, indent=1))
print('mesh compression arranged by figure:', [(g['id'], len(g['samples'])) for g in (g13, g14, g15)])
