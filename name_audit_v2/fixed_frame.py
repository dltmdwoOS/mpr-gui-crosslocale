"""Sensitivity promised in CROSSCHECK_KO. The old directions AND old labels stay fixed.

Read physical answers from the new B200 experiment only. This intentionally includes
old keys which the source review rules out, and cannot replace the new eligibility mask.
"""
from tables24 import PROOF, X, meta, objs, rowsz, filehash, save, np, pa, write, D, gzread
import argparse

FIELDS=('eligible2','primary2','keep','gold2')
BASE=PROOF/'initial_filter.jsonl.gz'
SIZES={'rel_D':(8922,8218), 'rel_I':(1792,1698), 'expa':(4736,4487), 'follow':(4174,3734), 'stem':(4740,4490)}
BY_EXP={'rel_D':('rel',list('ORCF'),pa.orcf,'orcf'),
        'rel_I':('rel',list('ORCF'),pa.orcf,'orcf'),
        'expa':('expa',list('OTR'),pa.otr,'otr'),
        'follow':('follow',list('OTR'),pa.otr,'paired'),
        'stem':('stem',['O','R_stem','R_opts','R'],pa.stem,'stem')}
def freeze():
    u=meta(True)
    p=X/'final/pairs.jsonl.gz'
    rows={}
    for r in objs(p):
        k=r['id']
        assert k not in rows
        assert all(r.get(key)==u[k].get(key)for key in ('id','dep','split','eligible1','primary1','gold1','sha','index'))
        rows[k]=[k]+[r.get(a)for a in FIELDS]
    missing=set(u)-set(rows)
    assert len(missing)==33 and all(not u[k]['eligible1']and 'no source slot'in u[k]['reason']for k in missing)
    rowsz(BASE,(rows[k]for k in sorted(rows)))
    save(PROOF/'initial_filter.json',dict(source=filehash(p),fields=['id',*FIELDS],keys=len(rows),sha=filehash(BASE)))
def design():
    u=meta(True)
    b={k:dict(zip(FIELDS,v,strict=True))for k,*v in objs(BASE)}
    assert set(b)=={k for k,v in u.items()if 'no source slot'not in v['reason']}
    slots={key:{} for key in SIZES}
    for k,t,v,_ in objs(PROOF/'slots.jsonl.gz'):
        r=u[k]
        if t=='rel' and r['eligible1']:
            tag='rel_D' if r['dep']=='dependent' else 'rel_I'
            eligible=b[k]['eligible2']
        elif t in ('expa','follow') and r['primary1']:
            tag=t;eligible=b[k]['primary2']
        elif t=='stem':
            tag=t;eligible=b[k]['keep']
        else:continue
        assert k not in slots[tag] and all(None not in x for x in v[:5])
        slots[tag][k]=(v,bool(eligible))
    for tag,job in slots.items():
        for prior in (0,1):
            ids=[k for k in sorted(job) if not prior or job[k][1]]
            assert len(ids)==SIZES[tag][prior]
            labels=[b[k]['gold2'] if prior else u[k]['gold1']for k in ids]
            assert set(labels)<=set('ABCD')
            yield tag,('frame23' if prior else 'frame1'),ids,labels,np.array([job[k][0][:5]for k in ids],int)
def run(m):
    raw=[]
    for j,a,*_ in objs(PROOF/(m+'_panel.jsonl.gz')):
        assert j==len(raw)
        raw.append(a)
    lookup=np.asarray(raw,object)
    rows=[]
    checkpoints={(r['experiment'],r['statistic']):r for r in gzread(D/('panel_'+m+'.csv.gz'))
                 if r['sample']=='v1'and r['comparison']=='all'and r['metric']=='generation'}
    for tag,frame,ids,gold,slots in design():
        _,arms,fx,protocol=BY_EXP[tag]
        labels=lookup[slots]
        y=[pa.score(labels[:,j],gold)for j in range(5)]
        def add(name,mat,layer=None):
            bad=None if layer is None else pa.invalid(labels[:,layer])
            result=pa.data(ids,mat,name,frame+'_'+tag,m,arms,fx,bad,'generation',protocol,
                           source='paired_B200_fixed_keys',diff=layer is None)
            if frame=='frame1'and name=='old_inputs':
                for r in result:
                    ref=checkpoints[tag,r['statistic']]
                    assert ref['keyset']==r['keyset']
                    assert all(float(ref[x])==r[x] for x in ('estimate','lo','hi'))
            rows.extend(result)
        add('old_inputs',y[0],0)
        add('linux_inputs',y[4],4)
        add('version23_inputs',y[2],2)
        add('final_inputs',y[1],1)
        add('total_input_change',y[1]-y[0])
        add('controlled_input',y[1]-y[4])
        add('backend_only',y[4]-y[0])
    write('frozen_'+m,rows)
    print('old keys checked',m,len(rows))
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('model',nargs='?')
    ap.add_argument('--freeze',action='store_true')
    args=ap.parse_args()
    if args.freeze:
        freeze()
        for study,frame,keys,*_ in design():print(study,frame,len(keys))
    else:
        assert args.model
        run(args.model)
