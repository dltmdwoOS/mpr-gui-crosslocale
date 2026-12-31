"""Historical 112-item references. Fixed Qwen comparison, independent screen-first batches."""
from early_studies import *
from topup import lock
from historical import history
import panel,panel_schedule as sched,panel_replay as pp,panel_stats as ps
import argparse,re
PANEL=Y/'supplement112'
AUD=OUT/'supplement112'
LABEL='Qwen3_112'
ARMS=['O','R_stem','F_stem','LaBSE','Gemma_D','Hybrid','LaBSE_no_margin']
COMP=[('R_stem','O'),('F_stem','R_stem'),('LaBSE','O'),('LaBSE','R_stem'),('Gemma_D','O'),
      ('LaBSE','Gemma_D'),('Hybrid','O'),('Hybrid','LaBSE'),('Hybrid','Gemma_D'),('Hybrid','R_stem'),
      ('LaBSE_no_margin','O'),('LaBSE_no_margin','LaBSE'),('LaBSE_no_margin','R_stem')]
def fixed(path,t):
    if path.exists():assert read(path)==t
    save(path,t)
def freeze():
    d=PANEL/QW
    d.mkdir(parents=True,exist_ok=True);AUD.mkdir(exist_ok=True)
    def store(path,rows):
        temp=path.with_suffix('.tmp')
        writejsonl(temp,rows)
        if path.exists():assert filehash(temp)==filehash(path)
        temp.replace(path)
        return filehash(path)
    u=universe(True)
    spec=read(Y/'partial_panel'/QW/'plan.json')
    texts={};parts={}
    for s in STEM:
        v,folder,c,_=load(s)
        assert c['solver']==spec['model_spec'] and c['batch_size']==4
        parts[s]=c['queue']
        for a,items in v['arms'].items():assert texts.setdefault(a,items)==items
    assert set(ARMS)==texts.keys()
    pool={};by={};per=Counter()
    for k in sorted(texts['O']):
        z=u[k]
        assert z['split']=='follow'
        def add(q,a):
            h=z['sha'];sig=sha(pack([h,q]))
            r=pool.setdefault(sig,[sig,h,q,z['asset'],z['gold1'],k,a])
            assert r[1:3]==[h,q]
            return sig
        for a in ARMS:
            s=texts[a][k]
            if a in ('O','R_stem','F_stem'):assert s==join({**z['v1']['O'],Q:z['v1'][a[0]][Q]})
            new=join({**z['v2']['O'],Q:z['v2']['R'][Q]})if a=='R_stem'else s
            by[k,'trials112',a]=add(s,a),add(new,a)
            if s!=new:
                per['total']+=1;per['kept']+=int(z['keep'])
    assert len(by)==3345*7 and per['total']==168
    # The same balanced design as the main panel, plus sixteen distinct,
    # unchanged O inputs instead of the main panel's matched-language checks.
    idx=sorted(pool)
    table=[pool[k] for k in idx];pos={d:i for i,d in enumerate(idx)}
    aliases={key:(pos[a],pos[b])for key,(a,b)in by.items()}
    group=defaultdict(list);pools=defaultdict(set)
    edited={i for p in aliases.values()if p[0]!=p[1] for i in p}
    before={p[0]for p in aliases.values()}
    probes=set()
    for j,(sig,h,txt,asset,_,k,a)in enumerate(table):
        group[h].append(j)
        tag=('before' if j in before else 'after') if j in edited else 'unchanged'
        pools[keys(k)[2],tag].add(j)
    for l,t in sorted(pools):
        probes.update(sorted(pools[l,t],key=lambda i:sha('trial112/'+idx[i]))[:8])
    assert len(probes)==144 and len(pools)==18
    probes.update(sorted({j for (k,_,a),(j,w) in aliases.items()if a=='O'}-probes,key=lambda i:sha('visible112/'+idx[i]))[:16])
    assert len(probes)==160
    trial={table[j][1]for j in probes}
    layout=[]
    for n,h in enumerate(sorted(group,key=lambda h:(h not in trial,sha('order112/'+h)))):
        js=sorted(group[h],key=lambda j:(len(table[j][2]),idx[j]))
        assert filehash(RAW/'images'/table[js[0]][3])==h
        layout.append(dict(n=n,sha=h,slots=js,checks=[i for i in js if i in probes],digest=sched.batch_digest(js,table),
                        changed=bool(edited.intersection(js))))
    prompts={}
    for f,x in history(QW):
        if f['kind']!='OT'or x['arm']!='O' or x['id']not in texts['O']:continue
        j=aliases[x['id'],'trials112','O'][0]
        assert prompts.setdefault(j,x['rendered'])==x['rendered']
    assert len(prompts)==len({p[0]for k,p in aliases.items()if k[2]=='O'})
    known=store(d/'historic_prompts.jsonl',sorted(prompts.items()))
    fixed(d/'historic_checks.json',dict(model=QW,controls=[],hash=sha(pack(sorted(prompts.items())))))
    req=store(PANEL/'requests.jsonl',table)
    als=store(PANEL/'aliases.jsonl',([*k,*v]for k,v in aliases.items()))
    empty=store(PANEL/'linux.jsonl',[])
    media=store(PANEL/'screens.jsonl',layout)
    plan=dict(review=lock(),model=QW,model_spec=spec['model_spec'],system=spec['system'],
        requests_sha=req,aliases_sha=als,linux_sha=empty,old_queues=parts,old_labels_in_new=0,slots=len(table),
        total=len(by),changed=dict(per),inputs=ARMS,comparisons=[list(c)for c in COMP],code=filehash(Path(__file__)))
    fixed(d/'plan.json',plan);fixed(AUD/'rerun_plan.json',plan)
    fixed(AUD/'schedule.json',dict(review=lock(),slots=len(table),screens=len(group),probe_n=len(probes),
        probe_groups=len(trial),ordered_sha=media,preflight=filehash(AUD/'rerun_plan.json'),
        old={QW:dict(native=0,old_sha=filehash(d/'historic_checks.json'),prompts_sha=known)}))
    rowsz(PROOF/'slots112.jsonl.gz',([k,[aliases[k,'trials112',a]for a in ARMS]]for k in sorted(texts['O'])))
    rowsz(PROOF/'inputs112.jsonl.gz',([x[0],x[1],sha(x[2])]for x in table))
    print(now(),len(table),len(group),dict(per))
def prepare():return pp.prepare(QW,PANEL,AUD)
def score(edition,replay=False):
    if not replay:ps.export(LABEL,edition,prepare())
    u=meta(True);obs=ps.trials(LABEL);slot=dict(objs(PROOF/'slots112.jsonl.gz'))
    ids=sorted(slot);ix=np.asarray([slot[k]for k in ids],dtype=int)
    old=np.ones(len(ids),bool);keep=flags(u,ids,lambda z:z['keep'])
    assert ix.shape==(3345,len(ARMS),2)and sum(keep)==2938
    change=np.any(ix[:,:,0]!=ix[:,:,1],axis=1)
    mask={dep:flags(u,ids,lambda z:z['dep']==dep)for dep in ['dependent','independent']}
    rows=[]
    for j,method in enumerate(['generation','first_label']):
        before,after=[obs[ix[:,:,i],j]for i in range(2)]
        v1=pa.score(before,v1_original(u,ids));v2=pa.score(after,v2_label(u,ids))
        args=['stem_supplement112',QW,ARMS,template(ARMS,COMP)]
        rows+=pa.audit_sets(u,ids,v1,v2,old,keep,*args,(pa.invalid(before),pa.invalid(after)),method,
                     source='paired_B200',masks={**mask,'R_changed':change})
        addmask(rows,ids,pa.score(after,v1_original(u,ids))-v1,keep,*args,metric=method,sample='prompt_change',
              source='paired_B200',diff=True)
    write('stem_supplement112',rows)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--edition',default='p01')
    for k in ('prep','score','replay','run','probe'):p.add_argument('--'+k,action='store_true')
    args=p.parse_args()
    assert re.fullmatch('p[0-9]{2}',args.edition)
    if args.prep:freeze()
    if args.score or args.replay:score(args.edition,args.replay)
    else:
        args.limit=10;args.budget=1792;args.model=QW;panel.go(args,prepare())
