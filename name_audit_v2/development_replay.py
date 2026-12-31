"""Disjoint B200 paired supplements. Draft establishes old slots only, never accepted for prediction."""
from tables24 import *
import precision_audit as bf,legacy_translation as lt,old_search as old
import panel,panel_schedule as sch,panel_replay as pp,panel_stats as ps
from topup import lock
from compile24 import universe
from history_stats import records
from mpr_crosslocale.methods.selective_alignment.schemas import render
import argparse,re
CO=old.COHORTS
Q4=bf.Q4
TRIAL1=['O','GUI_EXACT',*old.ORACLE[:1],'T','R','F']
TRIAL2=['O',*old.AUTO[2:],*old.ORACLE[1:]]
TRIAL3=['O','T_MLX','T_BF16','Current']
def path(m,draft=False):
    name=('draft_'if draft else '')+'extra_'+m
    return (Y/name,Y/name/'plans')if draft else (Y/name,OUT/name)
def aliasfile(m):return PROOF/('slot_extra_'+m+'.jsonl.gz')
def get(arm):return [arm]*3
def inputs(m,draft):
    u=universe(draft)
    if m==QW:
        if draft:
            pairs=lt.plans()[-1]
            src={(k,a):dict(v1=q,before=q,after=q)for k,g,a,q,_ in pairs}
        else:src=lt.recover()
        for group in CO:
            root=lt.EX/group
            table=old.by_id(root/'inputs.jsonl')
            p=read(root/'plan.json')
            a=Path(p['automatic_trial'])/'rewritten.jsonl'
            assert a.is_relative_to(old.ARCH)and filehash(a)==p['automatic_rewrite_sha256']
            trials=old.by_id(a)
            for k,row in table.items():
                x=u[k]
                assert x['v1']['O']==fields(row)
                t=trials[k]
                assert t['modified_question']==render(fields(t))
                yield k,'GUI_EXACT_'+group,'O',get(join(x['v1']['O']))
                yield k,'GUI_EXACT_'+group,'GUI_EXACT',get(t['modified_question'])
                yield k,'GUI_EXACT_'+group,old.ORACLE[0],list(src[k,old.ORACLE[0]].values())
                if x['split']=='dev':
                    for arm in 'TRF':
                        a=join(x['v1'][arm])
                        b=join(x['v2'][arm])if not draft else a
                        mid=join(x['linux_T0'])if arm=='T'and x.get('linux_T0')and not draft else a
                        yield k,'GUI_EXACT_'+group,arm,[a,mid,b]
        base=lt.TS/'screen'
        for arm in TRIAL2:
            if arm=='O':
                for k,r in old.by_id(base/'inputs.jsonl').items():yield k,'TS_screen',arm,get(join(fields(r)))
            else:
                for k,r in old.by_id(base/'rewrite/attempt_0001'/(arm+'.jsonl')).items():
                    assert r['modified_question']==render(fields(r))
                    yield k,'TS_screen',arm,(list(src[k,arm].values())if arm in old.ORACLE else get(r['modified_question']))
    if draft:
        trials=[dict(key=r['k'],old_changed=r['diff'],O=join(u[r['k']]['v1']['O']),Current=r['localized'],
            T_MLX=get(r['mlx']),T_BF16=get(r['old'])) for r in objs(bf.TARGET/'by.jsonl.gz')]
    else:trials=bf.recover()
    assert len(trials)==710
    for r in trials:
        k=r['key']
        for a in TRIAL3:yield k,'retired_precision',a,(get(r[a])if isinstance(r[a],str)else r[a])
def freeze(m,draft=False):
    folder,aud=path(m,draft)
    d=folder/m
    d.mkdir(exist_ok=True,parents=True);aud.mkdir(exist_ok=True)
    def store(path,rows):
        temp=path.with_suffix('.tmp')
        writejsonl(temp,rows)
        if path.exists():assert filehash(temp)==filehash(path)
        temp.replace(path)
        return filehash(path)
    u=universe(draft)
    cfg=read(Y/'partial_panel'/m/'plan.json')
    if m==QW:
        v=read(lt.TS/'contract.json')['config']['downstream']
        assert v['model_config']==cfg['model_spec']and v['system_prompt']==cfg['system']
        for cohort in CO:
            z=read(lt.EX/cohort/'infer/attempt_0001/contract.json')
            assert z['model_config']==cfg['model_spec']and z['system_prompt']==cfg['system']
    pool={};by={};counts=Counter();pairmap={}
    for k,t,a,seq in inputs(m,draft):
        x=u[k];h=x['sha']
        ids=[]
        for text in seq:
            sig=sha(pack([h,text]))
            row=pool.setdefault(sig,[sig,h,text,x['asset'],x['gold1'],k,a])
            assert row[1:3]==[h,text]and isinstance(text,str)
            ids.append(sig)
        assert len(ids)==3 and (k,t,a)not in by
        by[k,t,a]=ids;counts[t]+=1;pairmap[k]=x
    if m==QW:assert len(by)==(1944*3+1896*3+288*5+710*4)
    else:assert len(by)==710*4
    idx=sorted(pool)
    table=[pool[k]for k in idx]
    ids={k:j for j,k in enumerate(idx)}
    alias={k:[ids[i]for i in v]for k,v in by.items()}
    group=defaultdict(list)
    for j,row in enumerate(table):group[row[1]].append(j)
    edited={i for ix in alias.values() if len(set(ix))>1 for i in ix}
    before={v[0]for v in alias.values()}
    probes=set()
    def take(vals,n,prefix):
        probes.update(sorted(vals-probes,key=lambda i:sha(prefix+idx[i]))[:n])
    for l in L:
        q={j for j,z in enumerate(table)if keys(z[5])[2]==l}
        take(q&edited&before,6,'extra_old');take(q&edited-before,6,'extra_new');take(q-edited,10,'extra_any')
    take(set(range(len(idx))),160-len(probes),'extra')
    assert len(probes)==160
    first={table[j][1]for j in probes};layout=[]
    for n,h in enumerate(sorted(group,key=lambda h:(h not in first,sha('audit-extra/'+h)))):
        js=sorted(group[h],key=lambda j:(len(table[j][2]),idx[j]))
        assert filehash(RAW/'images'/table[js[0]][3])==h
        layout.append(dict(n=n,sha=h,slots=js,checks=[i for i in js if i in probes],digest=sch.batch_digest(js,table),
                        changed=bool(edited.intersection(js))))
    prompts={}
    from historical import history
    for f,x in history(m):
        k=x['id']
        if k not in pairmap:continue
        row=pairmap[k]
        a=x['arm']
        if a not in 'OTRF' or a not in row['v1'] or not row['v1'][a]:continue
        sig=sha(pack([row['sha'],join(row['v1'][a])]))
        if sig not in ids:continue
        j=ids[sig]
        assert prompts.setdefault(j,x['rendered'])==x['rendered']
    assert len(prompts)>=710
    known=store(d/'historic_prompts.jsonl',sorted(prompts.items()))
    bf.fixed(d/'historic_checks.json',dict(model=m,controls=[],hash=sha(pack(sorted(prompts.items())))))
    req=store(folder/'requests.jsonl',table)
    als=store(folder/'aliases.jsonl',([*k,*v]for k,v in alias.items()))
    empty=store(folder/'linux.jsonl',[])
    media=store(folder/'screens.jsonl',layout)
    plan=dict(review=lock(),model=m,model_spec=cfg['model_spec'],system=cfg['system'],draft=draft,versions=['v1','before','after'],
        requests_sha=req,aliases_sha=als,linux_sha=empty,old_labels_in_new=0,slots=len(table),conditions=dict(counts),
        total=len(by),changed=sum(len(set(ix))>1 for ix in alias.values()),code=filehash(Path(__file__)),
        legacy=(filehash(lt.TAKE/'name_queue.json')if m==QW else None),retired=filehash(bf.TAKE/'translation_plan.json'))
    bf.fixed(d/'plan.json',plan);bf.fixed(aud/'rerun_plan.json',plan)
    bf.fixed(aud/'schedule.json',dict(review=lock(),slots=len(table),screens=len(group),probe_n=len(probes),
        probe_groups=len(first),ordered_sha=media,preflight=filehash(aud/'rerun_plan.json'),
        old={m:dict(native=0,old_sha=filehash(d/'historic_checks.json'),prompts_sha=known)}))
    if not draft:
        rowsz(aliasfile(m),([*k,v]for k,v in sorted(alias.items())))
        rowsz(PROOF/('input_extra_'+m+'.jsonl.gz'),([x[0],x[1],sha(x[2])]for x in table))
    print(now(),m,'draft',draft,'logical',counts,'physical',len(table),'media',len(group),'old prompts',len(prompts),'changed',plan['changed'])
def prepare(m,draft=False):
    z=pp.prepare(m,*path(m,draft))
    assert z.plan['draft']==draft
    return z
def score(m,edition,replay=False):
    name='extra_'+m
    if not replay:ps.export(name,edition,prepare(m))
    obs=ps.trials(name)
    u=meta(True)
    by=defaultdict(lambda:defaultdict(dict))
    for k,t,a,ix in objs(aliasfile(m)):
        by[t][k][a]=ix
        if t.startswith('GUI_EXACT_'):by['exact'][k][a]=ix
    rows=[]
    for t in by:
        retired=t=='retired_precision'
        arms=TRIAL3 if retired else TRIAL2 if t=='TS_screen'else TRIAL1
        ids=sorted(k for k in by[t]if len(by[t][k])==len(arms))
        assert len(ids)==len(set(ids))
        ix=np.array([[by[t][k][a]for a in arms]for k in ids])
        keep=flags(u,ids,lambda r:r['keep'])
        main=flags(u,ids,lambda r:r['split']=='dev') if not retired else np.ones(len(ids),bool)
        if not retired:main&=np.array([k!='rel::5/forest_9.jpg::zh::ru'for k in ids])
        if retired:assert len(ids)==710 and (ix[:,1,0]!=ix[:,2,0]).sum()==233
        def contrasts(x):
            cols=dict(zip(arms,x.T))
            if retired:
                return {'BF16_minus_MLX':x[:,2]-x[:,1],'V1_minus_BF16':x[:,3]-x[:,2],'V1_minus_MLX':x[:,3]-x[:,1]}
            if t=='TS_screen':
                return dict(TS_GUI_O=x[:,3]-x[:,0],TS_TXT_O=x[:,4]-x[:,0],TS_GUI_auto=x[:,3]-x[:,1],TS_TXT_auto=x[:,4]-x[:,2])
            return {'oracle_'+a:x[:,2]-cols[a]for a in ['GUI_EXACT','O','R','T','F']}
        for j,metric in enumerate(['generation','first_label']):
            vals=[obs[ix[:,:,z],j]for z in range(3)]
            g1=v1_original(u,ids);g2=v2_label(u,ids)
            x,b,c,y=pa.score(vals[0],g1),pa.score(vals[1],g2),pa.score(vals[2],g2),pa.score(vals[0],g2)
            def add(label,flag,z,v=None,comp='all',diff=False):
                if not flag.any():return
                sl=[k for k,e in zip(ids,flag)if e];mat=z[flag]
                ts=pa.data(sl,mat,label,'retired_710'if retired else 'diagnostic_'+t,m,arms,contrasts,
                    None if v is None else pa.invalid(v[flag]),metric=metric,comparison=comp,source='extra_B200',diff=diff)
                if not retired:
                    stats=contrasts(mat);stats.update({'accuracy_'+a:w for a,w in zip(arms,mat.T)})
                    result=pa.cluster([keys(k)[0]for k in sl],stats,20261115)
                    for z0 in ts:z0.update(result[z0['statistic']])
                rows.extend(ts)
            active=main&keep
            add('v1',main,x,vals[0]);add('common_v1',active,x,vals[0]);add('common_v2',active,c,vals[2]);add('v2',active,c,vals[2])
            add('v2',active&flags(u,ids,lambda r:not r['pending']),c,vals[2],'no_pending')
            add('change',active,c-x,diff=True);add('key_only',active,y-x,diff=True)
            add('text_replay',active,b-y,diff=True);add('span_only',active,c-b,diff=True)
            if retired:
                for tag,q in [('formerly_changed',ix[:,1,0]!=ix[:,2,0]),('now_changed',ix[:,1,2]!=ix[:,2,2])]:
                    add('v2',active&q,c,vals[2],tag)
    write(name,rows)
    print(now(),name,len(rows))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('model',choices=[QW,Q4]);p.add_argument('--edition',default='p01')
    for k in ('prep','draft','score','run','replay','probe'):p.add_argument('--'+k,action='store_true')
    args=p.parse_args()
    assert re.fullmatch('p[0-9]{2}',args.edition)
    if args.draft or args.prep:freeze(args.model,args.draft)
    if args.score or args.replay:score(args.model,args.edition,args.replay)
    else:
        args.limit=10;args.budget=1792
        assert not args.run or not args.draft
        panel.go(args,prepare(args.model,args.draft))
