"""Standalone five-arm replay. No historical DB or old predictions needed to run in a new environment.
Pack only by the original maintainer, with plans that match both solvers.
"""
from base import *
from tables24 import OUT, Y, PROOF, rowsz, gzrows, pa, np
from types import SimpleNamespace
from contextlib import closing
from build import FIVE
import argparse, sqlite3, re, fcntl,time
from audit_runtime import guard
from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT
from collections import Counter, defaultdict
from mpr_crosslocale.inference.answer_parser import parse_label

DEST=OUT/'resume'/'factorial'
def checksum(rows):
    return sha(json.dumps(rows,ensure_ascii=False))
def compile_one(s):
    import bridge24,solver
    texts={};assets={};gid={};batches=[];slots={};prev=s.prior
    def register(tag,rows,group_ids,jobs,aliases=None):
        for n in group_ids:
            flat=solver.identity(rows,jobs[n])
            digest=checksum(flat)
            assert digest==solver.old.digest(rows,jobs[n])
            col=[]
            for k,a,h,t in flat:
                trial=s.allr[k]
                assert trial['sha']==h
                assert assets.setdefault(k,[trial['asset'],h,trial['gold1']])==[trial['asset'],h,trial['gold1']]
                col.append([k,a,texts.setdefault(t,len(texts))])
            group=gid.setdefault(digest,len(batches))
            if group==len(batches):batches.append([digest,col])
            assert batches[group]==[digest,col]
            for j,(k,a,_)in enumerate(col):
                key=tag,k,a
                assert key not in slots
                slots[key]=[group,j]
        for (i,a),(ix,b)in (aliases or {}).items():
            k=rows[i]['id']
            assert i==ix and rows[i]['texts'][a]==rows[ix]['texts'][b]
            assert (tag,k,a)not in slots
            slots[tag,k,a]=slots[tag,k,b]
    register('b1',prev.orig,range(len(prev.jobs)),prev.jobs,prev.aliases)
    register('b23',prev.rows,range(len(prev.jobs2)),prev.jobs2,prev.aliases2)
    for t,(rows,idx)in prev.tasks.items():register('prev_'+t,rows,idx,prev.jobs2)
    for t,(rows,idx,bs)in s.tasks.items():register(t,rows,idx,bs)
    links=defaultdict(dict)
    for (v,k,a),src in sorted(s.pointers.items()):
        col=slots[src]
        key,arm,wi=batches[col[0]][1][col[1]]
        assert key==k and wi==texts[bridge24.txt(s.allr[k],v)[a]]
        links[k].setdefault(v,{})[a]=col
    for tag,v,rows in [('b1','arch',prev.orig),('b23','v23',prev.rows)]:
        for r in rows:
            k=r['id']
            links[k][v]={a:slots[tag,k,a]for a in FIVE}
    index=[]
    for k in sorted(s.universe):
        r=s.allr[k]
        group={v:[d.get(a)for a in FIVE]for v,d in links[k].items()}
        index.append([k,*assets[k],r['gold2'],r['primary1'],r['primary2'],group])
    return list(texts),batches,index,prev.checks
def bundle(root,partial):
    import bridge24
    root.mkdir(exist_ok=True,parents=True)
    data=plans=None
    cfg={}
    for m in (QW,IV):
        s=bridge24.plan(m,partial)
        assert s.stamp==read(s.dest/'plan.json')
        res=compile_one(s)
        if data is None:data=res
        else:assert res==data
        cfg[m]=s.frozen
    texts,batches,index,checks=data
    files={}
    for label,col in [('text',texts),('groups',batches),('index',index)]:
        f=root/(label+'.jsonl.gz')
        rowsz(f,col)
        files[f.name]=filehash(f)
    cfg=dict(review=s.stamp['review'],partial=partial,configs=cfg,probes=checks,
             groups=len(batches),slots=sum(len(b[1])for b in batches),files=files,arms=FIVE)
    assert not re.search(r'/(home|Users|mnt|root|opt|tmp)/',pack(cfg))
    save(root/'contract.json',cfg)
def unpack(root,partial,images=False):
    meta=read(root/'contract.json')
    assert meta['partial']==partial and meta['arms']==FIVE
    def restore(name):
        p=root/(name+'.jsonl.gz')
        assert filehash(p)==meta['files'][p.name]
        return list(objs(p))
    text=restore('text');inputs=restore('groups');trials=restore('index')
    assert len(text)==len(set(text))
    assert len(trials)==len(set(x[0]for x in trials))
    assert len(inputs)==meta['groups']==len(set(x[0]for x in inputs))
    assert sum(r[5]for r in trials)==4174
    images_checked={};media={};refs={}
    for k,asset,h,g1,g2,b,c,d in trials:
        f=RAW/'images'/asset
        assert f.resolve().is_relative_to((RAW/'images').resolve())
        if images:
            if f not in images_checked:images_checked[f]=filehash(f)
            assert images_checked[f]==h
        media[k]=(h,str(f.relative_to(ROOT)),g1)
        assert ('arch'in d)==b and (b or c)
        for v in (['arch']if b else [])+(['v1','v2']if c else []):
            assert len(d[v])==5 and all(d[v])
        for v,cs in d.items():
            compare={}
            for a,ij in zip(FIVE,cs,strict=True):
                if ij is None:continue
                n,j=ij
                uid,orig,w=inputs[n][1][j]
                assert uid==k and n>=0 and j>=0 and 0<=w<len(text)
                assert compare.setdefault(w,ij)==ij
                refs[v,k,a]=ij
    rows=[];jobs=[]
    for digest,cs in inputs:
        col=[];flat=[]
        for k,a,w in cs:
            h,img,g=media[k]
            col.append((len(rows),a))
            rows.append(dict(id=k,texts={a:text[w]},gold=g,image=img,sha256=h))
            flat.append([k,a,h,text[w]])
        assert 1<=len(col)<=4 and checksum(flat)==digest
        jobs.append(col)
    assert len(rows)==meta['slots'] and all(len(jobs[i])==4 for i in meta['probes'])
    print(now(),'dry-run',len(trials),'pairs',len(refs),'logical links',len(jobs),'batches',len(rows),'physical',
          len(images_checked),'images checked',flush=True)
    return SimpleNamespace(**locals())
def predictions(s,db):
    out={}
    for n,h,a,r in db.execute('select n,digest,answers,run from batches where task=?',('independent',)):
        assert s.inputs[n][0]==h
        for j,(row,meta)in enumerate(zip(json.loads(a),s.inputs[n][1],strict=True)):
            assert (n,j)not in out and len(row['prompt_sha256'])==64
            out[n,j]=(parse_label(row['raw']),row['first'])
    assert len(out)==len(s.rows)
    return out
def report(s,ans,dest):
    results=[]
    for i,metric in enumerate(('generation','first_label')):
        for old,new in [('arch','v2'),('v1','v2'),('linux','v2')]:
            for group in ('v1','common_v1','common_v2','v2','change'):
                ids=[];ys=[];invalid=[]
                for k,_,_,g1,g2,b,c,d in s.trials:
                    if group=='v1'and not b or group=='v2'and not c:continue
                    if group not in ('v1','v2') and not(b and c):continue
                    if old!='arch' and (not (b and c) or not all(d.get(old,[None]))):continue
                    v=old if group in ('v1','common_v1') else new
                    sub=[ans[tuple(ij)][i]for ij in d[v]]
                    score=[int(y==(g1 if v==old else g2))for y in sub]
                    if group=='change':
                        score=[z-int(ans[tuple(ij)][i]==g1)for z,ij in zip(score,d[old])]
                    ids.append(k);ys.append(score);invalid.append([y is None for y in sub])
                for eq in [False,True]:
                    results+=pa.data(ids,np.array(ys),group,'independent_B4',s.model,FIVE,pa.source_effects,
                            None if group=='change'else np.array(invalid),metric=metric,comparison=old+'-'+new,
                            equal=eq,source='independent_execution',diff=group=='change')
    gzrows(dest/'summary.csv.gz',results,pa.COLS)
def init(db):
    db.execute('create table if not exists batches(task text,n integer,digest text,answers text,run text,primary key(task,n))')

def infer(adapter,s,run,db,task,order,resources):
    previous={}
    for n,digest,answers in db.execute('select n,digest,answers from batches where task=?',(task,)):
        assert n not in previous and digest==s.inputs[n][0] and len(json.loads(answers))==len(s.jobs[n])
        previous[n]=digest
    start=len(previous)
    assert set(order[:start])==set(previous)
    total=sum(len(s.jobs[i])for i in order)
    baseline=sum(len(s.jobs[i])for i in previous)
    done=baseline
    begin=last=time.monotonic()
    with (run/'metrics.jsonl').open('a')as out:
        for i,n in enumerate(order[start:],start):
            t=time.monotonic()
            resources()
            requests=[];flat=[]
            for row,arm in s.jobs[n]:
                r=s.rows[row]
                image=ROOT/r['image']
                assert filehash(image)==r['sha256']
                text=r['texts'][arm]
                flat.append([r['id'],arm,r['sha256'],text])
                requests.append(dict(input_id=r['id'],image_paths=[str(image)],question_raw=text,gold_label='A'))
            assert checksum(flat)==s.inputs[n][0]
            answers=adapter.generate_batch(requests,s.frozen['model']['prompt_profile'],s.frozen['generation'],
                                          system_prompt=ENGLISH_FIXED_PROMPT,score_labels=True)
            response=[]
            for req,y in zip(requests,answers,strict=True):
                assert req['question_raw'] in y.rendered_prompt and y.prompt_token_count>0
                assert y.output_token_count<=s.frozen['generation']['max_new_tokens']
                response.append(dict(raw=y.raw_output,first=y.label_summary.scored_predicted_label,
                        prompt_sha256=sha(y.rendered_prompt),prompt_tokens=y.prompt_token_count,output_tokens=y.output_token_count))
            with db:db.execute('insert into batches values(?,?,?,?,?)',(task,n,s.inputs[n][0],pack(response),run.name))
            done+=len(response)
            end=time.monotonic()
            speed=(done-baseline)/(end-begin)
            event=dict(time=now(),pid=os.getpid(),model=s.model,status='RUNNING',stage=task,processed=done,total=total,
                    batch=n,sequence=i+1,batches=len(order),warmup=i==start,rows_per_s=speed,
                    seconds=end-t,eta_s=round((total-done)/speed),**resources())
            print(pack(event),file=out)
            if i==start or end-last>=60 or done==total:
                print(pack(event),flush=True)
                last=end
                out.flush()
                save(run/'status.json',event)
    assert done==total

def run(s,args):
    import panel_weights,torch
    from transformers import set_seed
    from mpr_crosslocale.inference.runtime import hardware_metadata,software_versions
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    s.model=args.model
    s.frozen=s.meta['configs'][args.model]
    assert ENGLISH_FIXED_PROMPT==s.frozen['system'] and s.frozen['batch']==4
    dest=X/'independent'/'factorial'/s.model/args.edition
    dest.mkdir(parents=True,exist_ok=True)
    run=Path(os.environ['RUN'])
    output=dest/'predictions.sqlite'
    cfg=s.frozen['model']
    assert cfg['revision']==panel_weights.REG[s.model]['revision']
    local,sums=panel_weights.require(s.model)
    info=dict(order=filehash(s.root/'contract.json'),software=software_versions(),hardware=hardware_metadata(),
              model=s.model,edition=args.edition,weights=sums,engine=filehash(Path(__file__)),
              helper=filehash(N/'audit_runtime.py'),adapter={f:filehash(ROOT/f)for f in s.frozen['source']})
    assert info['adapter']==s.frozen['source']
    p=dest/'frozen.json'
    if p.exists():assert read(p)==info
    else:save(p,info)
    receipt=dest/'complete.json'
    if receipt.exists():
        assert read(receipt)['sha256']==filehash(output) and read(receipt)['table']==filehash(dest/'summary.csv.gz')
        return
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    assert torch.cuda.device_count()==1
    state=guard(torch,True)
    assert state['disk_free_gib']>15
    torch.cuda.set_per_process_memory_fraction(.89,0)
    set_seed(s.frozen['seed'])
    with closing(sqlite3.connect(output))as db:
        init(db)
        save(run/'run.json',dict(start=now(),pid=os.getpid(),model=s.model,stage='independent',initial=state,
             plan=info,contract=s.frozen,previous=sorted(r for r, in db.execute('select distinct run from batches'))))
        adapter=_build_model_adapter(SimpleNamespace(attn_implementation=None,device_map='cuda:0'),dict(cfg,model_id=str(local)))
        if args.probe:
            infer(adapter,s,run,db,'probe',s.meta['probes'],lambda:guard(torch))
            save(run/'status.json',dict(status='PROBE_DONE',time=now(),model=s.model))
            return
        infer(adapter,s,run,db,'independent',list(range(len(s.jobs))),lambda:guard(torch))
        obs=predictions(s,db)
    report(s,obs,dest)
    save(receipt,dict(status='DONE',time=now(),sha256=filehash(output),contract=filehash(p),table=filehash(dest/'summary.csv.gz')))
    save(run/'status.json',dict(status='DONE',time=now(),model=s.model,slots=len(obs)))
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--model',choices=[QW,IV])
    ap.add_argument('--edition',default='p01')
    for key in ('pack','partial','images','run','probe'):ap.add_argument('--'+key,action='store_true')
    args=ap.parse_args()
    assert __debug__ and re.fullmatch(r'p[0-9]{2}',args.edition)
    if args.run:assert args.model and not args.pack and not args.partial
    root=Y/'partial'/'native' if args.partial else DEST
    with (X/'native.lock').open('a')as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.pack:bundle(root,args.partial)
        s=unpack(root,args.partial,args.images or args.run)
        if args.run:run(s,args)
