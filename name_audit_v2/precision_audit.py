"""Audit-only replication of a retired, precision-confounded development pilot."""
from tables24 import *
from topup import lock
from compile24 import maps,universe,rejoin,output
from translation import names
from followup_rel_4lang.method_dev.heldout_followup import translation_precision_pilot as p
from followup_rel_4lang.method_dev.rel_bridge.runner import guard
from mpr_crosslocale.inference.runtime import hardware_metadata,software_versions
from mpr_crosslocale.inference.answer_parser import parse_label
import argparse,sys,time,panel_weights as pw
ARCH=M/'artifacts'
OLD=ARCH/'rel_translation_precision_pilot_v1'
EIGHT=OLD.with_name('rel_translation_precision_qwen8_v1')
TARGET=Y/'precision'
TAKE=OUT/'precision'
Q4='qwen3_vl_4b'
MODEL='gemma_precision'
pw.REG[MODEL]=read(N/'legacy_bf.json')
def fixed(p,v):
    if p.exists():assert read(p)==v
    save(p,v)
def text(key,ls,plan):
    _,q,g=keys(key)
    return plan['mlx']['instruction'].format(src=p.NAMES[q],tgt=p.NAMES[g],
                           n=len(ls),items=json.dumps(ls,ensure_ascii=False))if ls else None
def assemble(r,spans,ls,parsed):
    p0,q,g=keys(r['original']['pair_id'])
    tr=dict(zip(ls,ls if parsed is None else parsed,strict=True))
    mq=p.patch_question(r['original'],spans['spans'][q],tr)[0]
    assert join(rejoin(spans,q,tr=tr))==mq
    return mq
def plans():
    plan=read(OLD/'pilot_plan.json')
    contract=read(OLD/'bf16_contract.json')
    assert plan['bf16']==contract['settings']
    assert plan['archive']==ARC and plan['pilot_sha256']==filehash(OLD/'pilot_pairs.jsonl.gz')
    assert plan['bf16']['id']==p.GEMMA_ID and plan['bf16']['revision']==p.GEMMA_REV
    assert plan['bf16']['seed']==42 and plan['bf16']['attention']=='eager'and plan['bf16']['max_new_tokens']==512
    a=read(N/'legacy_bf.json')
    assert a['model']==p.GEMMA_ID and a['revision']==p.GEMMA_REV
    orig,_,_,after=maps()
    u=universe(True)
    prior={r['pair_id']:r for r in objs(OLD/'translation_comparison.jsonl.gz')}
    jobs=[];by={};cache={};stats=Counter()
    for r in objs(OLD/'pilot_pairs.jsonl.gz'):
        mid=r['pair_id'];k=r['original']['pair_id'];x=u[k];q=r['source_language']
        assert k=='::'.join((pid(r),q,r['gui_language'])) and mid not in by
        old=orig[x['index']];new=after[x['index']]
        before=names(old,q);revised=names(new,q)
        assert r['inputs']==before and r['prompt']==text(k,before,plan)
        assert join(x['v1']['O'])==r['original']['question'] and x['sha']==r['original']['image_sha256']
        assert join(x['v1']['T'])==r['mlx_question']==assemble(r,old,before,r['mlx'])
        if before:
            rec=read(OLD/'bf16_generations'/(p.a.text_hash(mid)+'.json'))
            assert rec['pair_id']==mid and rec['prompt_sha256']==p.a.text_hash(r['prompt'])
            parsed=p.parse_list(rec['raw'],len(before))
            assert parsed==rec['translations']
            cache[k]=rec
        else:parsed=[]
        prior_t=assemble(r,old,before,parsed)
        assert prior[mid]['bf16_question']==prior_t
        by[mid]=dict(k=k,id=mid,old=prior_t,mlx=r['mlx_question'],diff=prior_t!=r['mlx_question'],
             changed=before!=revised,inputs=revised,values=parsed,record=r)
        assert by[mid]['diff']==prior[mid]['changed']
        if before!=revised:
            stats['job_change']+=1
            for phase,words in [('before',before),('after',revised)]:
                if words:jobs.append((k,phase,words))
        elif assemble(r,new,revised,parsed)!=prior_t:stats['old_db_reused_new_site']+=1
    assert len(by)==710 and len(cache)==620 and len(jobs)==70
    controls=sorted([r['k']for r in by.values()if not r['changed']and r['inputs']],key=lambda k:sha('bf16-retired/'+k))[:8]
    for k in controls:jobs.append((k,'control',names(orig[u[k]['index']],keys(k)[1])))
    trace=[dict(key=k,phase=f,words=w,text=text(k,w,plan))for k,f,w in jobs]
    for r in trace:r['stamp']=sha(pack(r))
    info=dict(analysis='retired_quality_audit_only',review=lock(),n=len(by),old_changed=sum(r['diff']for r in by.values()),
              old_settings=plan['bf16'],old_hash=plan['pilot_sha256'],jobs=len(trace),change=dict(stats),
              translator=filehash(Path(__file__)),legacy=filehash(Path(p.__file__)),weight_spec=filehash(N/'legacy_bf.json'),
              history=filehash(OLD/'translation_comparison.jsonl.gz'),queue=sha(pack(trace)))
    return info,trace,by,cache
def verify():
    info,jobs,by,_=plans()
    TAKE.mkdir(exist_ok=True,parents=True);TARGET.mkdir(exist_ok=True,parents=True)
    rows,original,ctrl,_=p.read_reference(p.REFERENCE)
    orig={r['pair_id']:r for r in rows}
    for mid,z in by.items():
        z['localized']=orig[mid]['question']
        z['gold']=orig[mid]['gold_answer']
        for arm,name in p.ARMS.items():
            r=original[arm][mid]
            assert r['gold_label']==z['gold'] and p.build_prompt_text(orig[mid][name],ctrl['prompt_profile']) in r['rendered_prompt']
    def rowset(d,filename,name,arm):
        root=d/(filename+'.jsonl.gz')
        manifest=list(objs(root))
        cfg=read(d/(name+'.jsonl.contract.json'))
        pred=list(objs(d/(name+'.jsonl')))
        assert cfg['manifest_sha256']==filehash(root)and cfg['input_ids']==[x['pair_id']for x in manifest]
        out={}
        for t,r in zip(manifest,pred,strict=True):
            mid=t['pair_id']
            assert r['input_id']==mid and r['gold_label']==t['gold_answer']and r['status']=='success'
            assert parse_label(r['generated_text'])==r['parsed_generated_label']
            assert r['batch_size']==4 and p.build_prompt_text(t['question_translated'],r['prompt_profile']) in r['rendered_prompt']
            if mid in by:assert t['question_translated']==by[mid][arm]
            out[mid]=r
        return out
    new=rowset(OLD,'solver_inputs','bf16_predictions','old')
    direct={a:rowset(EIGHT,a+'_inputs',a+'_predictions',arm)for a,arm in [('mlx','mlx'),('bf16','old')]}
    changed=sorted(k for k,r in by.items()if r['diff'])
    assert len(new)==464 and len(changed)==233 and len(direct['mlx'])==len(direct['bf16'])==236
    oldtabs=read(OLD/'summary.json');tabs=read(EIGHT/'summary.json')
    assert set(changed)<=new.keys() and set(changed)<=direct['mlx'].keys()
    result=[];obs=[]
    for mode,field in [('generated','parsed_generated_label'),('scored','scored_predicted_label')]:
        for m in (Q4,QW):
            ids=sorted(by) if m==Q4 else changed
            ys=[([original['original'][k][field],original['translated'][k][field],
                  (new[k]if by[k]['diff']else original['translated'][k])[field],original['localized'][k][field]]
                  if m==Q4 else [direct[a][k][field] for a in ['mlx','bf16']])for k in ids]
            x=pa.score(ys,[by[k]['gold']for k in ids])
            states=oldtabs['paired_accuracy'][mode]['all'] if m==Q4 else tabs['metrics'][mode]['paired']['all_changed']
            assert states['correct']==x.sum(0).tolist()
            cols=['O','T_MLX','T_BF16','Current']if m==Q4 else ['T_MLX','T_BF16']
            keys_=[by[k]['k']for k in ids]
            t=pa.data(keys_,x,'v1','retired_translation_precision',m,cols,
                      lambda z:{'BF16_minus_MLX':z[:,cols.index('T_BF16')]-z[:,cols.index('T_MLX')]},pa.invalid(ys),
                      metric=mode,source='legacy_different_batches' if m==Q4 else 'legacy_233_changed')
            info0=next(it for it in t if it['statistic']=='BF16_minus_MLX')
            assert np.allclose([info0[n]for n in ['estimate','lo','hi']],states['effects_pp']['BF16_minus_MLX'if m==Q4 else 'bf16_minus_mlx'],atol=.000501,rtol=0)
            result+=t;obs.append([m,mode,cols,list(zip(keys_,ys))])
    rowsz(PROOF/'retired_precision.jsonl.gz',obs)
    write('retired_v1',result)
    fixed(TAKE/'translation_plan.json',info)
    writecsv(TAKE/'jobs.csv',[{k:v[k]for k in ['key','phase','stamp']}for v in jobs])
    rowsz(TARGET/'by.jsonl.gz',by.values())
    print(now(),'BF16 verified',len(by),len(jobs),info['change'],flush=True)

def run(args):
    info,tasks,_,_=plans()
    assert info==read(TAKE/'translation_plan.json')
    import torch
    from transformers import AutoProcessor,Gemma3ForConditionalGeneration,set_seed
    torch.set_num_threads(1);torch.set_num_interop_threads(1)
    assert torch.cuda.device_count()==1
    torch.cuda.set_per_process_memory_fraction(.88,0)
    state=guard(torch,True)
    assert state['headroom_gib']>=30 and state['disk_free_gib']>=12
    assert state['vram_free_gib']>=37
    run=Path(os.environ['RUN'])
    dst=TARGET/'translation'
    dst.mkdir(exist_ok=True)
    path,hs=pw.require(MODEL)
    spec=dict(info=info,weights=hs,software=software_versions(),hardware=hardware_metadata(),dtype='bfloat16')
    fixed(dst/'contract.json',spec)
    save(run/'run.json',dict(time=now(),pid=os.getpid(),contract=filehash(dst/'contract.json'),git=DEV,
        dirty=True,model=p.GEMMA_ID,revision=p.GEMMA_REV,seed=42,dtype='bfloat16',batch=1,
        device=spec['hardware'],resumed=sum((dst/(j['stamp']+'.json')).exists()for j in tasks)))
    set_seed(42)
    processor=AutoProcessor.from_pretrained(path,local_files_only=True)
    model=Gemma3ForConditionalGeneration.from_pretrained(path,local_files_only=True,dtype=torch.bfloat16,
          device_map='cuda:0',attn_implementation='eager').eval()
    tick=last=time.monotonic();count=0
    with (run/'metrics.jsonl').open('a')as log:
        for i,j in enumerate(tasks):
            dest=dst/(j['stamp']+'.json')
            if dest.exists():
                r=read(dest)
                assert r['input']==j and r['translations']==p.parse_list(r['raw'],len(j['words']))
                continue
            t0=time.monotonic()
            message=[dict(role='user',content=[dict(type='text',text=j['text'])])]
            batch=processor.apply_chat_template(message,tokenize=True,add_generation_prompt=True,
                         return_dict=True,return_tensors='pt').to('cuda:0')
            n=batch['input_ids'].shape[-1]
            assert n<2048 and not set(batch)-{'input_ids','attention_mask','token_type_ids'}
            state=guard(torch)
            with torch.inference_mode():
                ids=model.generate(**batch,do_sample=False,num_beams=1,max_new_tokens=512,
                                   logits_to_keep=1,use_cache=True)[0,n:].tolist()
            raw=processor.tokenizer.decode(ids,skip_special_tokens=True,clean_up_tokenization_spaces=False)
            save(dest,dict(input=j,ids=ids,raw=raw,translations=p.parse_list(raw,len(j['words'])),run=run.name))
            t=time.monotonic()
            count+=1
            state=dict(stage='retired_precision',time=now(),status='RUNNING',pid=os.getpid(),processed=i+1,total=len(tasks),
                   tokens=len(ids),seconds=t-t0,rows_per_s=count/(t-tick),eta_s=round((len(tasks)-i-1)*(t-tick)/count),**guard(torch))
            print(pack(state),file=log,flush=True)
            if count==1 or i==len(tasks)-1 or t-last>60:
                print(pack(state),flush=True)
                save(run/'status.json',state);last=t
            if args.smoke:return
    save(dst/'complete.json',dict(status='DONE',run=run.name,contract=filehash(dst/'contract.json'),
         records={j['stamp']:filehash(dst/(j['stamp']+'.json'))for j in tasks}))
    save(run/'status.json',dict(time=now(),status='DONE',processed=len(tasks),total=len(tasks)))
def recover():
    ds=TARGET/'translation'
    index=read(ds/'complete.json')
    meta,jobs,_,cache=plans()
    assert index['contract']==filehash(ds/'contract.json')and read(ds/'contract.json')['info']==meta
    assert len(index['records'])==len(jobs)
    vals={};t=[]
    for j in jobs:
        h=j['stamp'];f=ds/(h+'.json')
        assert filehash(f)==index['records'][h]
        z=read(f);k=j['key']
        assert z['input']==j and z['translations']==p.parse_list(z['raw'],len(j['words']))
        vals[k,j['phase']]=z['translations']
        t.append(dict(id=k,phase=j['phase'],hash=h,ok=int(z['translations'] is not None),
                    raw_equal=int(cache[k]['raw']==z['raw']),token_count=len(z['ids'])))
    writecsv(TAKE/'translation_check.csv',t)
    u=universe(False)
    orig,_,_,after=maps()
    trials=[]
    for r in objs(TARGET/'by.jsonl.gz'):
        k=r['k'];z=u[k];h=z['index']
        q0=r['record']
        x=assemble(q0,orig[h],q0['inputs'],vals.get((k,'before'),r['values']))
        y=assemble(q0,after[h],r['inputs'],vals.get((k,'after'),r['values']))
        assert (k,'after')in vals if r['changed'] else r['old']==x
        assert z['v2']['T'] is not None
        trials.append(dict(key=k,old_changed=r['diff'],O=join(z['v1']['O']),Current=r['localized'],
              T_MLX=[r['mlx'],join(z.get('linux_T0')or z['v1']['T']),join(z['v2']['T'])],
              T_BF16=[r['old'],x,y]))
    assert len(trials)==710
    rowsz(TARGET/'trials.jsonl.gz',trials)
    return trials
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for name in ['prep','probe','smoke','run','recover']:parser.add_argument('--'+name,action='store_true')
    args=parser.parse_args()
    if args.prep:verify()
    if args.probe:pw.require(MODEL,False,False)
    if args.run:run(args)
    if args.recover:recover()
