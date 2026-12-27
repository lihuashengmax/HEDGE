import numpy as np, trimesh, glob, os, json, warnings; warnings.filterwarnings('ignore')
import point_cloud_utils as pcu
R=os.path.join(os.environ.get('SALS_SRC', os.path.join(os.path.dirname(__file__), '..', '..')), 'render')
def load(p):
    d=np.load(p); return np.ascontiguousarray(d['vertices'],np.float64), np.ascontiguousarray(d['faces'],np.int32)
def samp(v,f,n=100000):
    p,_=trimesh.sample.sample_surface(trimesh.Trimesh(v,f,process=False),n,seed=0); return np.ascontiguousarray(p)
def p2m(P,v,f):
    d,_,_=pcu.closest_points_on_mesh(P,v,f); return d
out={}
for sd in sorted(glob.glob(R+'/*/work')):
    sid=sd.split('/')[-2]; gv,gf=load(sd+'/GT.npz'); P=samp(gv,gf)
    rows={}
    for fp in sorted(glob.glob(sd+'/*_err.npz')):
        k=os.path.basename(fp)[:-8]; v,f=load(fp)
        a=p2m(samp(v,f),gv,gf); c=p2m(P,v,f)
        rows[k]=dict(acc=float(a.mean()), comp=float(c.mean()), cd=float((a.mean()+c.mean())/2))
    out[sid]=rows
    print(sid[:40]); [print('   %-14s CD %.4f acc %.4f comp %.4f'%(k,r['cd']*1e3,r['acc']*1e3,r['comp']*1e3)) for k,r in sorted(rows.items(),key=lambda x:x[1]['cd'])]
json.dump(out,open(os.path.join(os.path.dirname(__file__),'pcr_cd.json'),'w'),indent=1)
