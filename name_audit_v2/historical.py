"""Read-only extraction of historical, actual solver inputs. Split contracts and duplicates by evidence."""
from base import *
from build import stems
from followup_rel_4lang.method_dev.rel_bridge.history import prior as arc
from collections import Counter,defaultdict
import io
from contextlib import closing
import sqlite3
E=ROOT/'evidence_review_20261229'
HIST=X/'history'
MODELS=arc.M
def getfiles(model):
    ana=arc.js(arc.analysis(model)+'results.json')
    for kind in ['rel','expa','stem','OT']:
        for seg in (arc.segments(model) if kind in ('rel','expa') else ['full']):
            if kind=='rel' and model==MODELS[2] and seg=='old':continue
            if kind=='OT':
                path=arc.one('^method_6lang_fixedL_20261125/results/heldout/'+model+'/.*/OT/full/predictions.jsonl.gz')
                data=arc.data(path)
                cn=arc.js(str(Path(path).parent/'run_contract.json'))
            else:path,data,cn=arc.extract(model,kind,seg)
            if kind in ('rel','expa'):assert sha(data)==ana['provenance']['inputs'][kind+'_'+seg]
            if kind in ('expa','stem'):
                checked,=[r for r in csvrows(E/'A12_lineage.csv') if r['file']==path and r['model']==model]
                assert checked['sha256']==sha(data) and checked['lock']=='True'
            yield path,kind,seg,cn,data
            del data
def arm(kind,a):
    if kind=='OT':return dict(M_S='O',M_H='T')[a]
    if kind=='expa':return a[0]
    return a
def records(path):
    for line in objs(path):
        yield dict(zip(['id','arm','rendered','batch','answer','first','occurrence','input_id','src_id','raw','size'],line,strict=True))
def extract(model,univ):
    out=HIST/model
    out.mkdir(exist_ok=True,parents=True)
    if (out/'manifest.json').exists():
        assert all(filehash(out/rec['compact'])==rec['digest'] for rec in read(out/'manifest.json'))
        return
    meta=[]
    seen=set()
    for path,kind,seg,cn,data in getfiles(model):
        hits=Counter()
        key=out/(kind+'_'+seg+'.jsonl.gz')
        unique={}
        templates=Counter()
        batches=defaultdict(set)
        with gzip.open(key,'wt',compresslevel=2) as h:
            for l in io.BytesIO(data):
                r=json.loads(l)
                k=r['pair_id']
                a=arm(kind,r['condition'])
                u=univ[k]
                t=join(stems(u['v1'])[a] if kind=='stem' else u['v1'][a])
                if 'question' in r:assert r['question']==t
                if kind=='rel':
                    assert r['image_path'].endswith(u['asset']) and fields(r)==u['v1'][a]
                if 'image_sha256' in r:assert u['sha']==r['image_sha256']
                if 'option_order' in r:assert r['option_order']==list('ABCD')
                assert u['gold1']==r['gold_answer']
                assert bool(r['generation_correct'])==(r['parsed_generated_label']==u['gold1'])
                assert (kind,k,a) not in seen
                seen.add((kind,k,a))
                rp=r.get('rendered_prompt') or ''
                assert t in rp,(model,path,k,a,rp[-40:],t[-40:])
                templates[sha(rp.replace(t,'<QUESTION>',1))]+=1
                bid=r.get('batch_id')
                ident=r['input_id']
                source=r.get('prediction_source_input_id') or ident
                assert unique.setdefault(source,(sha(t),u['sha'],sha(rp),r['parsed_generated_label']))==(sha(t),u['sha'],sha(rp),r['parsed_generated_label'])
                batches[bid].add(source)
                print(pack([k,a,sha(rp),bid,r['parsed_generated_label'],r.get('scored_predicted_label'),r['condition'],ident,source,r.get('generated_text'),r.get('batch_size')]),file=h)
                hits['rows']+=1
                hits['unparsed']+=not r['parsed_generated_label']
                hits['aliases']+=ident!=source
                hits['fingerprint_matched']+=r.get('experiment_fingerprint')==cn.get('experiment_fingerprint')
        device=r.get('hardware',{}).get('gpus',[{}])[0].get('name')
        item=dict(model=model,kind=kind,seg=seg,archive=path,archive_sha=sha(data),contract_sha=sha(pack(cn)),
             batch=cn.get('batch_size'),gpu=device,software=r.get('software_versions'),cfg=cn.get('model_config'),system=cn.get('system_prompt'),
             seed=cn.get('seed'),fingerprint=cn.get('experiment_fingerprint'),templates=len(templates),compact=key.name,
             digest=filehash(key),physical=len(unique),batches=len(batches),max_sources=max(map(len,batches.values())),**hits)
        meta.append(item)
        print(now(),model,kind,seg,hits,len(unique),len(batches),device,flush=True)
        del data
    assert Counter(k for k,i,a in seen)==dict(rel=52572-(23424 if model==MODELS[2] else 0),expa=14220,stem=18960,OT=12400)
    save(out/'manifest.json',meta)
def history(model):
    path=HIST/model
    for s in read(path/'manifest.json'):
        assert filehash(path/s['compact'])==s['digest']
        for r in records(path/s['compact']):yield s,r
if __name__=='__main__':
    u={r['id']:r for r in objs(X/'partial/pairs.jsonl.gz')}
    for m in MODELS:extract(m,u)
