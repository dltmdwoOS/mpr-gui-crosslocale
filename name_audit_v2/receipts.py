"""Compact audit receipts. Counts physical requests, native calibration and suffix generation separately.
The per-batch elapsed intervals here use the monotonic clock of each worker, not GPU event times.
"""
from tables24 import *
from topup import FINAL
import sys,re
MINIMA=['headroom_gib','disk_free_gib','vram_free_gib']
def clean(obj):
    # Only a short allowlist is retained. An absolute path cannot silently enter a public receipt.
    if isinstance(obj,dict):return {k:clean(v) for k,v in obj.items()if k not in ('pid','uid','home','path','local_dir')}
    if isinstance(obj,list):return list(map(clean,obj))
    if isinstance(obj,str)and (obj.startswith('/')or re.search(r'/(home|Users|root|mnt|tmp|opt)/',obj)):
        return '<absolute path omitted>'
    return obj
def read_metrics(p):
    if p.exists():
        with p.open() as src:
            for line in src:
                if not line.endswith('\n'):continue
                yield json.loads(line)
def meta_only(job,d):
    cfg=d.get('contract',{})
    if not isinstance(cfg,dict):cfg={}
    signal=('stage','model','model_rev','revision','task','input_sha256','seed','batch','device','max_tokens','git','dirty','edition',
        'mlx','mlx_lm','transformers','weights','prompt_sha','decoding','job_hash','platform','review','source','plan')
    out={k:v for k,v in d.items()if k in signal}
    if cfg:out['contract']=cfg
    obj=clean(out)
    assert not re.search(r'/(home|Users|root|mnt|tmp|opt)/|hf_[a-zA-Z0-9]{25,}',pack(obj))
    return obj
def resource(rows,keys,fn=min):
    v=[a[k]for a in rows for k in keys if k in a and a[k]is not None]
    return round(fn(v),4)if v else ''
def groups(job,stage,rec):
    if not rec:return 0,0
    if stage=='screen':
        return rec[-1]['rows'],len(rec)
    if stage in ('old_controls_and_native','image_prefix_validation','paired_full'):
        return sum(v['rows']for v in rec),sum(v['decoding_batches']for v in rec)
    if stage in ('generation','repeat_untranslated','retired_precision'):return len(rec),len(rec)
    if stage.startswith('historical_'):return len(rec),'see name_calls_final.csv'
    if stage in ('GEE','REL','RQ1','RQ2','fit'):return len(rec),0
    if 'processed'in rec[-1]and 'sequence'in rec[-1]:
        # Resumes do not repeat previously processed batches. The archived factorial
        # grouping is four-wide except possibly the final partial batch.
        n=sum(min(4,r['processed'])if i==0 else r['processed']-rec[i-1]['processed']for i,r in enumerate(rec))
        assert 0<n<=4*len(rec)
        return n,len(rec)
    return len(rec),''
def collect(folder):
    events=[];details=[];worker=[]
    for d in sorted(X.glob('20??????T??????_*')):
        if not d.is_dir():continue
        x=d/'run.json';st=d/'status.json';exitcode=d/'exit_code'
        if not (x.exists()or exitcode.exists()or st.exists()):continue
        data=read(x) if x.is_file()else {}
        out=read(st) if st.is_file() else {}
        code=int(exitcode.read_text())if exitcode.exists()else ''
        stage=d.name.split('_',1)[1].rsplit('_',1)[0]
        if stage.startswith('solver_'):stage='solver'
        if stage in ('bridge','series','extra','evidence'):continue
        if stage=='survey'and code==2:
            assert out['rows']==2196
            verdict='wrapper_error; 2196 records independently checked'
        elif code==143:verdict='user_pause; no new scores accepted'
        elif code=='':verdict='open'
        elif code!=0:verdict='failed'
        else:verdict='closed'
        ident=dict(run=d.name,job=stage,exit=code,verdict=verdict)
        grouped=defaultdict(list)
        for item in read_metrics(d/'metrics.jsonl'):
            grouped[item.get('stage',item.get('analysis','generation'))].append(item)
        retry=d/'retry'
        if (retry/'metrics.jsonl').is_file():grouped['repeat_untranslated'].extend(read_metrics(retry/'metrics.jsonl'))
        first=data.get('start',data.get('time',''))
        last=out.get('time','')
        if stage.startswith('fetch_') and code==0 and not last:
            end=(d/'console.log').read_text(encoding='utf-8').splitlines()[-1].split()
            assert end[1:]==['finished','0'] and end[0].endswith('+09:00') and first<=end[0]
            last=end[0]
        model=data.get('model','')
        if isinstance(model,dict):model=model.get('model_id','')
        cfg=meta_only(stage,data)
        details.append(dict(**ident,start=first,end_or_heartbeat=last,meta=cfg))
        worker.append(dict(**ident,start=first,end_or_heartbeat=last,updates=sum(map(len,grouped.values())),
            settings=sha(pack(cfg)),run_sha=filehash(x)if x.is_file()else '',status_sha=filehash(st)if st.is_file()else ''))
        for name,pts in grouped.items():
            done,calls=groups(stage,name,pts)
            refit=stage in ('refit','refit_tail')
            seconds=sum(y.get('elapsed' if refit else 'seconds',0)for y in pts)
            events.append(dict(**ident,part=name,model=pts[0].get('model',model) if not refit else 'multiple',
                 first_step=pts[0]['time'],last_step=pts[-1]['time'],intervals=len(pts),physical=done,generation_calls=calls,
                 unit='fit'if refit else'input',step_seconds=round(seconds,3)if seconds else '',
                 rows_per_s=round(done/seconds,4)if seconds else '',
                 min_ram_free_gib=resource(pts,('headroom_gib','ram_headroom')),
                 min_vram_free_gib=resource(pts,('vram_free_gib','vram_free')),
                 min_disk_free_gib=resource(pts,('disk_free_gib','disk_free')),
                 max_reserved_gib=resource(pts,('peak_reserved_gib',),max),max_mlx_gib=resource(pts,('peak_mlx',),max),
                 max_prompt=resource(pts,('max_prompt',),max)))
    writecsv(folder/'execution.csv',events)
    writecsv(folder/'workers.csv',worker)
    savejsonz(folder/'contracts.json.gz',details)
    print(now(),'worker count',len(worker),'stages',len(events))
    native=[]
    for f in sorted(PROOF.glob('*_receipt.json')):
        label=f.name.removesuffix('_receipt.json')
        m=read(f)
        if 'gate'not in m:continue
        p0=m['gate'];a=p0['original_native'];b=p0['native_paired']
        assert p0['pass_gate'] and b['n']==160 and b['label']>=157 and b['first']>=157
        assert len(set(p0['different']))==len(p0['different'])
        physical=PROOF/(label+'_panel.jsonl.gz')
        assert filehash(physical)==m['label_digest']
        slots={}
        runs=set()
        for group,_,run,_,_,batches in objs(PROOF/(label+'_batch.jsonl.gz')):
            runs.add(run)
            for i,ix in enumerate(batches):
                for j in ix:
                    assert j not in slots
                    slots[j]=(group,i)
        assert len(slots)==m['n']
        baseline=[]
        for n,run,probe,j,lab,first,raw,prompt in objs(PROOF/(label+'_control.jsonl.gz')):
            runs.add(run)
            baseline.append((j,probe,lab,first,raw))
        assert len(baseline)==m['native']==160+a.get('n',0)
        responses={}
        for j,y,z,raw,tok,g,step in objs(physical):
            assert slots.pop(j)==(g,step) and j not in responses
            responses[j]=(y,z,raw)
        assert not slots
        for h,col in enumerate(('label','first','raw')):
            assert sum(responses[j][h]==row[h]for j,probe,*row in baseline if probe)==b[col]
        native.append(dict(model=label,run_ids=' '.join(sorted(runs)),edition=m['edition'],groups=m['units'],suffix_batches=m['batches'],
                     paired_inputs=m['n'],paired_invalid=m['unparsed'],native=m['native'],prior_probe=a.get('n',0),
                     prior_label=a.get('label',0),prior_first=a.get('first',0),same_device_probe=b['n'],same_device_label=b['label'],
                     same_device_first=b['first'],same_device_raw=b['raw'],checked_token_and_pixel_hashes=b['n'],
                     differing_slots=' '.join(map(str,p0['different'])),sha256=m['sha'],contract=m['contract_sha']))
    if native:writecsv(folder/'transfer.csv',native)
if __name__=='__main__':collect(Y/'partial' if '--partial'in sys.argv else FINAL)
