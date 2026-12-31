"""Initial 4-language Qwen2.5-VL baseline. Separate from the seven-model panel."""
from tables24 import *
import panel,panel_weights as pw,panel_schedule as sched,panel_replay as pp,panel_stats as ps
from compile24 import universe
from topup import lock
from historical import HIST
import history_stats as hist
from types import SimpleNamespace
import argparse,re,fcntl
OLD='qwen2_5_vl_7b_batch32'
NAME='qwen25_vl_7b'
PANEL=Y/'four25'
AUD=OUT/'four25'
DIR=M.parent/'results/full'/OLD
pw.REG[NAME]=read(N/'four25_weights.json')
def build():
    r=read(DIR/'run_contract.json')
    config=r['model_config']
    assert config['revision']==pw.REG[NAME]['revision'] and r['seed']==42
    assert r['batch_size']==32
    (PANEL/NAME).mkdir(exist_ok=True,parents=True)
    AUD.mkdir(exist_ok=True)
    early=dict(objs(PROOF/('early_'+OLD+'.jsonl.gz')))
    u=universe(True)
    source=Y/'partial_panel'
    rows=list(objs(source/'requests.jsonl'))
    idx={(k,t,a):(s,j)for k,t,a,s,j in objs(source/'aliases.jsonl')if t=='rel' and hist.suff(k)}
    assert len(idx)==23424
    alt={(k,t,a):(s,j)for k,t,a,s,j in objs(source/'layers.jsonl')if t=='rel'and hist.suff(k)}
    choice={(k,t,a):j for k,t,a,j in objs(source/'choice.jsonl')if t=='rel' and hist.suff(k)}
    slots={i for d in (idx,alt)for lin in d.values()for i in lin}|set(choice.values())
    assert None not in slots
    base={i for i in slots if keys(rows[i][5])[1]==keys(rows[i][5])[2]}
    start=sorted(base,key=lambda i:sha('probe4'+rows[i][0]))[:16]
    assert len(start)==16
    order=start+sorted(slots-set(start),key=lambda i:rows[i][0])
    ix={s:i for i,s in enumerate(order)}
    # Language for a media+text hash may be shared. Pick the first actual 4-language owner.
    own={}
    for obj in [idx,alt]:
        for sig,vals in obj.items():
            for j in vals:own.setdefault(j,sig)
    for sig,val in choice.items():own.setdefault(val,sig)
    table=[]
    for j in order:
        h,d,t,*_=rows[j]
        k,_,a=own[j]
        assert d==u[k]['sha'] and h==sha(pack([d,t]))
        table.append([h,d,t,u[k]['asset'],u[k]['gold1'],k,a])
    new={sig:tuple(ix[v]for v in x)for sig,x in idx.items()}
    layout=sched.arrange(table,new,per_stratum=12)
    def save_rows(f,values,path=PANEL):
        t=path/(f+'.jsonl')
        tmp=t.with_suffix('.tmp')
        writejsonl(tmp,values)
        if t.exists():assert filehash(t)==filehash(tmp)
        tmp.replace(t)
        return filehash(t)
    requests=save_rows('requests',table)
    aliases=save_rows('aliases',([*sig,*x]for sig,x in sorted(new.items())))
    layers=save_rows('layers',([*sig,ix[a],ix[b]]for sig,(a,b)in sorted(alt.items())))
    choices=save_rows('choice',([*sig,ix[j]]for sig,j in sorted(choice.items())))
    empty=save_rows('linux',[])
    sh=save_rows('screens',layout)
    signals=[]
    for k in sorted(early):
        z=[]
        for a in 'ORCF':
            sig=(k,'rel',a)
            b,c=new[sig]
            v,w=alt[sig]
            z.append([b,c,ix[v],ix[w],b,ix[choice.get(sig,idx[sig][1])]])
            assert table[b][2]==join(u[k]['v1'][a]) and table[c][2]==join(u[k]['v2'][a])
        signals.append([k,list(map(list,zip(*z)))])
    rowsz(PROOF/'slots4.jsonl.gz',signals)
    raw=DIR/'predictions.jsonl.gz'
    sums=defaultdict(list)
    digested={}
    for row in objs(raw):
        k,a=row['input_id'].removeprefix('rel_orcf::').rsplit('::',1)
        assert row['input_id']=='rel_orcf::'+k+'::'+a
        j,x=new[k,'rel',a]
        rawprompt=row['rendered_prompt']
        assert table[j][2]in rawprompt and row['batch_size']==32
        assert early[k][a]==[row['parsed_generated_label'],row['scored_predicted_label']]
        assert digested.setdefault(j,sha(rawprompt))==sha(rawprompt)
        sums[row['batch_id']].append((row['input_id'],j,x,k,a))
    assert len(sums)==576
    pool=[]
    touched=0
    for b,group in sums.items():
        assert len(group)==32
        assert b==sha(json.dumps([g[0]for g in group],sort_keys=True,ensure_ascii=False))
        if any(j!=x for _,j,x,k,a in group):touched+=1
        else:pool.append(b)
    # Match archived prompts. Never allocate an old 32-image vision batch on this MIG.
    controls=[]
    parent=sorted(pool,key=lambda b:sha('original_4lang_'+b))[0]
    for j in range(0,32,4):
        small=sums[parent][j:j+4]
        controls.append(dict(old_batch=f'{parent}/{j}',run=OLD,slots=[v[1]for v in small],
                       original=[dict(label=early[k][a][0],first=early[k][a][1],prompt=digested[b])for _,b,x,k,a in small]))
    d=PANEL/NAME
    fp=save_rows('historic_prompts',sorted(digested.items()),d)
    def fixed(f,x):
        if f.exists():assert read(f)==x
        save(f,x)
    checks=dict(model=NAME,prompts=len(digested),hash=sha(pack(sorted(digested.items()))),controls=controls)
    fixed(d/'historic_checks.json',checks)
    plan=dict(review=lock(),requests_sha=requests,aliases_sha=aliases,linux_sha=empty,layers_sha=layers,
        choice_sha=choices,model=NAME,model_spec=config,system=r['system_prompt'],logical=23424,physical=len(table),
        old_batch=32,split_old_control_to=4,old_batch_sha=parent,old_touched=touched,paired=0,reuse=0,
        source=filehash(raw),control_script=filehash(N/'four25.py'),pins=filehash(N/'four25_weights.json'),
        rationale='New 4-language replay. Original B32 control split into groups of four due to resource limit; no B32 merge.',
        adapter_probes=160,estimated_screens=len(layout))
    fixed(d/'plan.json',plan)
    fixed(AUD/'rerun_plan.json',plan)
    info=dict(review=lock(),preflight=filehash(AUD/'rerun_plan.json'),slots=len(table),screens=len(layout),
         ordered_sha=sh,probe_n=sum(len(g['checks'])for g in layout),probe_groups=sum(bool(g['checks']) for g in layout),
         old={NAME:dict(native=32,old_sha=filehash(d/'historic_checks.json'),prompts_sha=fp)})
    fixed(AUD/'schedule.json',info)
    rowsz(PROOF/'inputs4.jsonl.gz',([x[0],x[1],sha(x[2])]for x in table))
    print(now(),len(table),'unique','touched',touched,len(layout),'groups',flush=True)
def prepare():return pp.prepare(NAME,PANEL,AUD,known=(NAME,))
def analyze(edition,replay=False):
    if not replay:ps.export(NAME,edition,prepare())
    raw=dict(objs(PROOF/('early_'+OLD+'.jsonl.gz')))
    original={'rel':{k:list(map(list,zip(*(v[a]for a in 'ORCF'))))for k,v in raw.items()}}
    obs=ps.trials(NAME)
    slots={'rel':dict(objs(PROOF/'slots4.jsonl.gz'))}
    table,log=ps.analyze_model(NAME,meta(True),slots,obs,original,only=True)
    write('panel_'+NAME,table)
    writecsv(D/(NAME+'_shifts.csv'),log)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--edition',default='p01')
    for k in ('prep','fetch','score','replay','run','probe','processor','weights'):
        parser.add_argument('--'+k,action='store_true')
    args=parser.parse_args()
    assert re.fullmatch('p[0-9]{2}',args.edition)
    if args.prep:build()
    if args.score or args.replay:analyze(args.edition,args.replay)
    elif args.fetch or args.weights:
        with (X/'fetch.lock').open('a')as hold:
            fcntl.flock(hold,fcntl.LOCK_EX|fcntl.LOCK_NB)
            pw.require(NAME,args.fetch,probe=not args.fetch,processor_only=args.processor)
    else:
        args.model=NAME;args.limit=10;args.budget=1792
        panel.go(args,prepare())
