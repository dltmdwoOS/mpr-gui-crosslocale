"""All archived pilot formats, duplicates by trial id and exact original-space boxes.
Pilot selection, case identifiers and point units are preserved, never pooled with main."""
from linked24 import *
from followup_rel_4lang.grounding_eval import point_format as pf,run_qwen3_prompt_pilot as prompt
from compile24 import universe,maps
from build import stems
from topup import FINAL
import ast
def local_tuple_parser():
    # Historical scorer has heavy preprocessing imports. Take precisely the two
    # definitions from committed Python; do not load a model or execute its main.
    module=BASE/'run_qwen_format_comparison.py'
    assert filehash(module)==sha(archive(str(module.relative_to(ROOT)),DEV))
    tree=ast.parse(module.read_text())
    keep=[d for d in tree.body if (isinstance(d,ast.FunctionDef) and d.name=='_score_tuple')or
          (isinstance(d,ast.Assign)and getattr(d.targets[0],'id',None)=='TUPLE_POINT')]
    assert len(keep)==2
    ctx=dict(re=re,point_in_box=pf.point_in_box)
    exec(compile(ast.Module(keep,type_ignores=[]),module.name,'exec'),ctx)
    return ctx['_score_tuple']
def main():
    data=read(GT)['annotations']
    tuple_parser=local_tuple_parser()
    u=universe(True)
    ms=maps()[-1]
    ids=defaultdict(set)
    agg=defaultdict(Counter)
    evidence=[]
    for folder in sorted(POS.parent.parent.glob('grounding*')):
        if not folder.is_dir() or 'protocol_inputs' in str(folder):continue
        for p in sorted(folder.glob('*.jsonl')):
            run=p.parent.name+'_'+p.stem
            for r in objs(p):
                pid0=pid(r);l=r['gui_language']
                ann=data[pid0][l]
                assert ann['image_sha256']==r['image_sha256']
                arm=r.get('arm','default')+'_'+str(r.get('condition') or 'same')
                key=run,r['model_id'],arm
                assert r['trial_id']not in ids[key]
                ids[key].add(r['trial_id'])
                question=r.get('query_language',r.get('source_language'))
                a=r.get('condition')
                source=l if a in ('same','R',None)else question
                ref=re.findall(r'<ref>(.*?)</ref>',r['rendered_prompt'])[-1]
                assert ref==data[pid0][source]['anchor_phrase'],(key,ref,pid0,source)
                raw=r['raw_output']
                if 'point_1000'in r:
                    assert r['gt_bbox']==ann['bbox']and r['image_size']==ann['image_size']
                    res=prompt._score(raw,r)
                else:
                    shape=pf.qwen_image_size_from_grid(r['image_grid_thw'])
                    assert ann['image_size']==r['original_image_size']
                    if r.get('arm','').endswith('_tuple'):
                        res=tuple_parser(raw,ann['bbox'],ann['image_size'],shape)
                    else:res=pf.score_qwen_point(raw,ann['bbox'],*ann['image_size'],*shape)
                assert all(res[t]==r[t]for t in res),(key,r['trial_id'],res)
                z=agg[key];z['valid']+=res['valid_output'];z['hit']+=res['point_in_gt_box']
                z['n']+=1;z['reject_box']+=int((INDEX.index(pid0),l)in BOX)
                evidence.append([run,r['trial_id'],pid0,source,l,sha(ref),sha(r['rendered_prompt']),sha(raw),
                            int(res['valid_output']),int(res['point_in_gt_box'])])
    writecsv(D/'point_pilot.csv',[dict(run=k[0],model=k[1],arm=k[2],**v)for k,v in agg.items()])
    rowsz(PROOF/'pilot_scores.jsonl.gz',evidence)
    print(now(),len(agg),len(evidence),flush=True)
    reports=[];similar={}
    primary=[]
    for version in ('','_v2','_v3'):
        folder=POS.parent.parent/('grounding_protocol_inputs'+version)
        fields_seen=set()
        signals=Counter()
        for r in objs(folder/'mixed_conditions.jsonl'):
            k,a=r['pair_id'],r['condition']
            orig=stems(u[k]['v1'])[a];review=stems(u[k]['v2'])[a]
            assert (k,a)not in fields_seen
            fields_seen.add((k,a))
            assert r['image_sha256']==u[k]['sha'] and r['gold_answer']==u[k]['gold1']
            assert fields(r)==orig and join(orig)==r['question']
            signals[r['split'],a,'n']+=1
            signals[r['split'],a,'diff']+=orig!=review
            signals[r['split'],a,'keep']+=u[k]['keep']
            if version=='_v3':
                primary.append([k,a,sha(r['question']),sha(join(review)),u[k]['gold1'],u[k]['gold2'],int(u[k]['keep'])])
        assert len(fields_seen)==3888
        for split,arm in itertools.product(('main','pilot'),('R_stem','R_opts')):
            reports.append(dict(source=folder.name,split=split,arm=arm,**{
                tag:signals[split,arm,tag]for tag in ('n','diff','keep')}))
        for name in ['positive_controls','grounding_pairs']:
            rows=list(objs(folder/(name+'.jsonl')))
            assert len(rows)==(8 if name=='positive_controls'else 1944)
            for r in rows:
                p=pid(r);a=r.get('query_language',r['gui_language']);l=r['gui_language']
                m=ms[INDEX.index(p)]
                for provider,key in [(a,'question')]if name=='positive_controls' else [(a,'question_O'),(l,'question_R')]:
                    mark=m['spans'][a][Q][0];t=m['fields'][a][Q]
                    ref=m['spans'][provider][Q][0]['text']
                    assert t[:mark['start']]+'<ref>'+ref+'</ref>'+t[mark['end']:]==r[key],(name,p,key)
                    assert r['image_sha256']==data[p][l]['image_sha256']
                    assert similar.setdefault((name,p,a,l,key),r[key])==r[key]
    rowsz(PROOF/'protocol_mix.jsonl.gz',primary)
    writecsv(D/'pilot_inputs.csv',reports)
    print(now(),len(similar),len(primary),sum(x[2]!=x[3]for x in primary))
if __name__=='__main__':main()
