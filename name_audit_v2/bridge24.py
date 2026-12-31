"""Post-screen extension. Maintain 2.3 slots, including companions subsequently excluded.
Extra group variants split aliases without shifting all following examples.
"""
from base import *
from solver import old,batches,verified,guard,spec,snapshot,contract,run_part,validate,readonly,parse_label,init
from contextlib import closing
from types import SimpleNamespace
from build import FIVE,cross,stored
from compile24 import output
from revise import Y,OUT
from topup import MAP,FINAL,JOBS,lock
from collections import Counter,defaultdict
import sqlite3,sys,solver,argparse
import permutation24 as pr

def txt(r,v):
    if v=='linux':
        q=r.get('linux_T0',r['v1']['T'])
        frame=dict(r['v1'],T=q)
    else:frame=r[v]
    return {a:join(j)if j else None for a,j in cross(frame).items()}
def assign(rows,groups,aliases,frames,existing):
    """A canonical physical slot plus zero or more replacement strings per slot.
    Expressions identical *within an item* share exactly one output per version.
    """
    loc={(i,a):(n,z)for n,b in enumerate(groups)for z,(i,a) in enumerate(b)}
    assert len(loc)==sum(map(len,groups)) and set(aliases.values())<=set(loc)
    at={(i,a):aliases.get((i,a),(i,a))for i in range(len(rows))for a in FIVE}
    group_of={rows[i]['id']:i for i in range(len(rows))}
    lookup=defaultdict(dict)
    slots=defaultdict(list)
    later={}
    ref={}
    for i,row in enumerate(rows):
        k=row['id']
        for a,t in row['texts'].items():
            x=at[i,a]
            n,z=loc[x]
            assert row['texts'][x[1]]==t
            lookup[i][t]=existing[k,a]
    for tag,table in frames.items():
        for k,vals in table.items():
            i=group_of[k]
            for a,value in vals.items():
                if value is None:continue
                key=(tag,k,a)
                if value in lookup[i]:
                    ref[key]=lookup[i][value]
                    continue
                # Choose the slot used by this arm before any split. When a new
                # merge occurs, the first member in FIVE is the representative.
                x=at[i,a]
                slot_id=(i,value)
                if slot_id not in later:
                    later[slot_id]=(x,len(slots[x]))
                    slots[x].append(value)
                ref[key]=('pending',*later[slot_id])
    nsets=max(map(len,slots.values()),default=0)
    return SimpleNamespace(**locals())

def plan(model,partial=False):
    assert __debug__ and model in [QW,IV]
    prior=solver.snap(X/'final',model)
    frozen=prior.frozen
    assert read(X/'final'/model/'plan.json')==prior.plan
    meta=read(output(partial)/'counts.json')
    assert meta['review']==lock() and meta['partial']==partial
    assert meta['compiled']==filehash(output(partial)/'pairs.jsonl.gz')
    allr={r['id']:r for r in objs(output(partial)/'pairs.jsonl.gz') if r['split']=='follow'}
    maps=list(objs(MAP))
    for r in allr.values():
        if pr.applies(r):r['choice']=pr.repair(r,maps[r['index']])
    oldid={r['id'] for r in prior.orig}
    prev={r['id'] for r in prior.rows}
    new={k for k,r in allr.items() if r['primary2']}
    assert {k for k,r in allr.items()if r['primary1']}==oldid and prev<=oldid
    universe=oldid|new
    assert len(allr)==6200
    oldonly=oldid-prev
    newonly=new-oldid
    # Reuse references only for exact original batches with the same revision & device.
    # 'b23' and its counterfactuals are independently verified in restore().
    cohorts=[('b23',prev,prior.rows,prior.jobs2,prior.aliases2),('b1',oldonly,prior.orig,prior.jobs,prior.aliases)]
    if newonly:
        extra=[stored(k,cross(allr[k]['v1']),allr[k]['gold1'],allr[k]['sha'],allr[k]['asset'])for k in sorted(newonly)]
        cohorts.append(('new',newonly,extra,*batches(extra)))
    tasks={}
    pointers={}
    log=[]
    ctr=Counter()
    for scope,wanted,rows,gs,alias in cohorts:
        frames={name:{k:txt(allr[k],name)for k in sorted(wanted)}for name in ('v1','linux','edge','v2')}
        frames['choice']={k:txt(allr[k],'choice')for k in sorted(wanted) if 'choice'in allr[k]}
        existing={}
        for i,row in enumerate(rows):
            k=row['id']
            assert row['sha256']==allr[k]['sha']
            for a,t in row['texts'].items():
                x=alias.get((i,a),(i,a))[1]
                existing[k,a]=(scope,k,x)
        if scope=='new':tasks['new']=(rows,list(range(len(gs))),gs)
        job=assign(rows,gs,alias,frames,existing)
        ctr['split_slots']+=sum(len(x)>1 for x in job.slots.values())
        # 2.3 computed its own paired v1 and Linux-before counterfactuals in
        # exactly these slots. Use those batches when all four inputs match.
        done={}
        if scope=='b23':
            for task,(rowset,idx) in prior.tasks.items():
                for j in idx:
                    d=old.digest(rowset,gs[j])
                    done[d]=(task,j)
        matches={}
        for h in range(job.nsets):
            var=[dict(r,texts=r['texts'].copy())for r in rows]
            indices=set()
            for (i,a),versions in job.slots.items():
                if h<len(versions):
                    var[i]['texts'][a]=versions[h]
                    indices.add(job.loc[(i,a)][0])
            tag=scope+'_alt'+str(h)
            todo=[]
            for j in sorted(indices):
                d=old.digest(var,gs[j])
                assert d!=old.digest(rows,gs[j])
                if d in done:
                    prior_tag,x=done[d]
                    assert x==j and solver.identity(var,gs[j])==solver.identity(prior.tasks[prior_tag][0],gs[x])
                    matches[h,j]='prev_'+prior_tag
                    ctr['paired_groups_reused']+=1
                else:
                    matches[h,j]=tag
                    todo.append(j)
            if todo:tasks[tag]=(var,todo,gs)
        for key,src in job.ref.items():
            v,k,a=key
            if src[0]=='pending':
                x,h=src[1:]
                j,_=job.loc[x]
                src=(matches[h,j],k,x[1])
            assert key not in pointers
            pointers[key]=src
            ctr['version_'+v]+=1
            i=job.group_of[k]
            if src[0]==scope:refset=rows
            elif src[0].startswith('prev_'):refset=prior.tasks[src[0][5:]][0]
            else:refset=tasks[src[0]][0]
            assert refset[i]['id']==k and refset[i]['texts'][src[2]]==frames[v][k][a]
        for name,frame in frames.items():
            for k,t in frame.items():
                uniq={v for v in t.values()if v is not None}
                refs={pointers[name,k,a] for a,v in t.items()if v is not None}
                assert len(refs)==len(uniq)
                ctr['alias_'+name]+=sum(v is not None for v in t.values())-len(uniq)
    for tag,(rs,idx,groups) in tasks.items():
        for j in idx:
            batch=groups[j]
            log.append(dict(pass_id=tag,n=j,digest=old.digest(rs,batch),
                      slots=[(rs[i]['id'],a,sha(rs[i]['texts'][a]))for i,a in batch]))
    ctr['logical']=len(universe)*5
    ctr['fresh']=sum(len(r['slots'])for r in log)
    ctr['batches']=len(log)
    ctr['new_keys']=len(newonly)
    ctr['eligible']=len(new)
    ctr['eligible_items']=len({keys(k)[0]for k in new})
    ctr['rekey']=sum(allr[k]['gold1']!=allr[k]['gold2']for k in new)
    ctr['old_absent23']=len(oldonly)
    ctr['unchanged_probe']=16
    ctr['eligible_inputs_changed']=sum(pointers.get(('v2',k,a))!=pointers['v1',k,a] for k in new for a in FIVE)
    assert all(('v2',k,a)in pointers for k in new for a in FIVE)
    assert len({t['digest'] for t in log})==len(log)
    stamp=dict(model=model,review=meta['review'],pairs=meta['compiled'],partial=partial,prior=sha(pack(prior.plan)),
           tasks=sha(pack(log)),aliases=sha(pack(sorted(pointers.items()))),source=filehash(N/'bridge24.py'),
           counts=ctr,planned={k:len(v[1]) for k,v in tasks.items()})
    dest=output(partial)/'bridge'/model
    return SimpleNamespace(**locals())

def write(s):
    d=s.dest
    d.mkdir(exist_ok=True,parents=True)
    if (d/'batches.sqlite').exists():assert read(d/'plan.json')==s.stamp
    save(d/'plan.json',s.stamp)
    writejsonl(d/'groups.jsonl',s.log)
    writejsonl(d/'refs.jsonl',sorted(s.pointers.items()))
def prior_ok(s):
    z=X/'final'/s.model
    done=read(z/'complete.json')
    assert done['sha256']==filehash(z/'v2.sqlite') and done['plan']==filehash(z/'plan.json') and done['status']=='DONE'
    assert read(z/'plan.json')==s.prior.plan
    return done
def restore(s,complete=True):
    d=s.dest
    assert not s.partial and s.stamp==read(d/'plan.json')
    assert list(objs(d/'refs.jsonl'))==json.loads(pack(sorted(s.pointers.items())))
    assert list(objs(d/'groups.jsonl'))==json.loads(pack(s.log))
    pre=prior_ok(s)
    if complete:
        end=read(d/'complete.json')
        assert end['status']=='DONE' and end['plan']==filehash(d/'plan.json')
        assert end['raw']==filehash(d/'batches.sqlite') and end['prior']==pre['sha256']
    hist=solver.restore(s.prior,X/'final'/s.model)
    rec={}
    for (t,(k,a)),v in hist.items():
        rec['b23' if t=='v2' else 'prev_'+t,k,a]=v
    orig=solver.previous(s.model)
    for j,b in enumerate(s.prior.jobs):
        dig,ans,run=orig[j]
        assert dig==old.digest(s.prior.orig,b)
        for (i,a),r in zip(b,ans,strict=True):
            rec['b1',s.prior.orig[i]['id'],a]=dict(**r,label=parse_label(r['raw']),source=run,batch=j)
    with closing(readonly(d/'batches.sqlite')) as db:
        assert db.execute('pragma integrity_check').fetchone()==('ok',)
        assert db.execute('select count(*) from batches').fetchone()[0]==len(s.log)+4
        assert solver.controls(s.prior,db)=={k:16 for k in ['n','raw','first','label','prompt']}
        for tag,(rows,js,groups) in s.tasks.items():
            assert validate(db,tag,js,rows,groups)==len(js)
            for n,key,payload,run in db.execute('select n,digest,answers,run from batches where task=?',(tag,)):
                assert key==old.digest(rows,groups[n])
                for (i,a),v in zip(groups[n],json.loads(payload),strict=True):
                    k=(tag,rows[i]['id'],a)
                    assert k not in rec
                    rec[k]=dict(v,label=parse_label(v['raw']),source=run,batch=n)
    result={key:rec[pt]for key,pt in s.pointers.items()}
    assert len(result)==sum(s.ctr['version_'+v]for v in ('v1','v2','edge','linux','choice'))
    return result
def run(s,smoke=False):
    assert not s.partial
    d=s.dest
    pre=prior_ok(s)
    assert all(v==16 for v in pre['control'].values()),'older control drift, generate full controls'
    path=d/'batches.sqlite'
    if (d/'complete.json').exists():
        restore(s)
        return
    assert read(OUT/'rerun_plan.json')['bridge'][s.model]==s.stamp
    import torch
    from transformers import set_seed
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    assert torch.cuda.device_count()==1
    initial=guard(torch,True)
    torch.cuda.set_per_process_memory_fraction(.89,0)
    set_seed(42)
    cfg=spec(s.model)
    assert contract(s.model,'factorial',cfg)==s.frozen
    p=snapshot(s.model)
    assert all(not h or filehash(p/k)==h for k,(n,h)in read(DB/(s.model+'.files.json'))['files'].items())
    folder=Path(os.environ['RUN'])
    with closing(sqlite3.connect(path)) as db:
        init(db)
        save(folder/'run.json',dict(stage='bridge24',pid=os.getpid(),time=now(),commit=DEV,dirty=True,contract=s.frozen,
                 plan=s.stamp,previous=sorted(r for r, in db.execute('select distinct run from batches')),initial=initial))
        status=dict(status='LOADING',time=now(),model=s.model,pid=os.getpid())
        save(folder/'status.json',status)
        ad=_build_model_adapter(SimpleNamespace(attn_implementation=None,device_map='cuda:0'),dict(cfg,model_id=str(p)))
        o=s.prior
        run_part(ad,s,folder,db,'control',o.checks,o.orig,o.jobs)
        ctl=solver.controls(o,db)
        print(now(),ctl,flush=True)
        assert all(v==16 for v in ctl.values()),'Control drift. No unverified merge.'
        if smoke:return
        for tag,(rows,js,groups)in s.tasks.items():run_part(ad,s,folder,db,tag,js,rows,groups)
    z=restore(s,False)
    info=dict(status='DONE',time=now(),run=folder.name,model=s.model,readout=len(z),control=ctl,
          plan=filehash(d/'plan.json'),prior=pre['sha256'],raw=filehash(path))
    save(d/'complete.json',info)
    save(folder/'status.json',info)
    print(now(),info)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('model',choices=[QW,IV])
    ap.add_argument('--run',action='store_true')
    ap.add_argument('--partial',action='store_true')
    ap.add_argument('--probe',action='store_true')
    args=ap.parse_args()
    s=plan(args.model,args.partial)
    print(now(),s.stamp,flush=True)
    write(s)
    if args.run:run(s,args.probe)
