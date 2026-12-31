"""Verify the six-capability MCQ supply, and the frozen historical RQ4 endpoints.

The RQ4 interventions do not use the November slot map. Missing outputs stay
missing. The RQ4 matched-target diagnostic reuses the complete original grid.
"""
from autos24 import *
from pathlib import PureWindowsPath
import re
SUMMER='cdea4d1437f383f99f6b8dc63ecff38c364eb4d0'
RG=Y/'diagnosis'
def loadgrid():
    data={}
    inputs=[]
    for d,w in (('ael','abs_el'),('rel','rel_el'),('wi','wi'),('ap','ap'),('au','au'),('wf','wf')):
        for l in L:
            f=RAW/'qas'/(w+'_'+l+'.jsonl')
            n=0
            for x in objs(f):
                path=x['image_path'].removeprefix('../images/')
                a,lang,b=path.split('/')
                assert lang==l and b.count('_'+lang+'_')==1
                key=(d+'::'+a+'/'+b.replace('_'+l+'_','_'),l)
                assert key not in data and re.fullmatch('[ABCD]([.].*)?',x['answer'],flags=re.S)
                data[key]=x
                n+=1
            inputs.append(dict(source=f.name,capability=d,locale=l,rows=n,sha=filehash(f)))
    assert len(data)==13170
    return data,inputs
def grid():
    data,inputs=loadgrid()
    writecsv(D/'grid_files.csv',inputs)
    hashes=read(RAW/'CORE_IMAGES_SHA256.json')
    media={}
    stats=defaultdict(Counter)
    problems=[]
    labels=defaultdict(set)
    raw={}
    grid=set()
    for r in objs(REP/'rel/localized_questions.jsonl.gz'):
        p,q,g,d=(r[t] for t in ('parallel_id','source_language','gui_language','dimension'))
        key=p,q,g
        assert (p,q,g)not in grid and p.startswith(d+'::')
        assert r['pair_id']==f'cross_locale::{p}::q={q}::gui={g}'
        grid.add(key)
        src=data[p,q];tgt=data[p,g];gold=r['gold_answer']
        assert src['question']==r['question_raw']
        assert src['answer'][:1]==gold==tgt['answer'][:1]
        labels[p].add(gold)
        path=tgt['image_path'].removeprefix('../images/')
        assert r['image_path']=='images/'+path
        if path not in media:media[path]=filehash(RAW/'images'/path)
        assert media[path]==r['image_sha256']==hashes[path]
        assert sorted(r['options'])==list('ABCD') and sorted(r['option_order'])==list('ABCD')
        assert r['question_raw'][len(r['original_stem']):]==r['question'][len(r[Q]):]
        z=stats[d,q]
        z['rows']+=1
        changed=r['question_raw']!=r['question']
        z['changed']+=int(changed)
        z['overwritten_options']+=int(r[Q]+r['question_raw'][len(r['original_stem']):]!=r['question'])
        if q==g:
            assert not changed
            z['items']+=1
            text=src['answer'][2:].strip()
            note=[]
            if src['answer']!=gold:
                z['mixed_answer_format']+=1
                if q=='en' and text and text!=r['options'][gold]:
                    z['suffix_not_verbatim']+=1
                    note.append('answer detail differs from option')
            if r['option_order']!=list('ABCD'):
                z['permutation']+=1
                note.append('preserve original option order')
            if len(set(r['options'].values()))<4:
                z['duplicate']+=1
                note.append('raw duplicate, kept for auto')
            if note:problems.append(dict(parallel_id=p,locale=q,flags='|'.join(note),
                                      source=sha(src['question']),gold=gold))
            raw[p,q]=dict(sha=sha(src['question']),key=gold,md=media[path],order=''.join(r['option_order']))
    assert len(grid)==79020 and len(labels)==2195 and all(len(v)==1 for v in labels.values())
    assert len(raw)==len(data) and sum(x['overwritten_options']for x in stats.values())==0
    assert sum(x['mixed_answer_format']for x in stats.values())==131
    rows=[dict(dimension=d,language=l,**{k:s[k]for k in
           'items rows changed mixed_answer_format suffix_not_verbatim permutation duplicate overwritten_options'.split()})
          for (d,l),s in sorted(stats.items())]
    writecsv(D/'grid_warnings.csv',problems)
    writecsv(D/'grid_check.csv',rows)
    save(D/'grid_identity.json',dict(qas=len(raw),paths=len(media),media=len(set(media.values())),grid=len(grid),
                                  proof=sha(pack(sorted((p,l,r)for (p,l),r in raw.items()))),files=filehash(D/'grid_files.csv')))
    print(now(),'grid',read(D/'grid_identity.json'),Counter(a['flags']for a in problems))
def oldcsv(p):return list(csv.DictReader(io.StringIO(archive(p,SUMMER).decode('utf-8-sig'))))
def prior():
    issues=[];old=[];bundle=[]
    for m in ('qwen','internvl'):
        base='01_code/results/analysis/'+m+'/'
        nums=list(r for r in gzread(RG/(m+'.csv.gz')) if r['dimension']=='rel')
        assert len(nums)==13176
        for method in ('contextual_v4_itt','gui_lexical_v3'):
            path=base+'rq4_'+method+'/'
            checks=json.loads(archive(path+'validation_summary.json',SUMMER))
            summary=oldcsv(path+'glmm_itt_include/rq4_raw_summary_generation_correct.csv')
            assert len(summary)==4 and checks['pair_ids']==10980 and checks['status']=='pass'
            for k in ['intervention','intervention_inputs']:
                fn='intervention_input' if k=='intervention' else 'frozen_intervention_inputs'
                issues.append(dict(model=m,version=method,missing=k,basename=PureWindowsPath(checks[fn]).name,
                          sha=checks[k+'_sha256'],comparison='summary only',source=path+'validation_summary.json'))
            for row in summary:
                sample,arm=row['text_dependency'],row['intervention']
                wanted=[int(r['y'])for r in nums if not int(r['matched'])and r['text_dependency']==sample]
                assert len(wanted)==int(row['n_pairs'])==int(row['n_rows'])
                if arm=='original':assert sum(wanted)==int(row['correct'])
                assert abs(int(row['correct'])/len(wanted)-float(row['accuracy']))<1e-12
                old.append(dict(model=m,experiment=method,**row,verified='raw grid' if arm=='original' else 'published counts only'))
            descriptive=oldcsv(base+'rq4_gui_lexical_v3/descriptive_summary.csv')
            for row in summary:
                ref,=[r for r in descriptive if r['subset']==row['text_dependency']]
                assert ref['n']==row['n_rows']
                assert abs(float(ref[row['intervention'].replace('contextual','text_only')+'_accuracy'])-float(row['accuracy']))<1e-12
        units={ (pid(x),x['gui_language']):x for x in oldcsv(base+'rq4_target_human_parallel_v1/rq4_target_human_parallel_units.csv')}
        assert len(units)==2196
        group=defaultdict(list)
        for r in nums:group[pid(r),r['gui_language']].append(r)
        assert group.keys()==units.keys()
        for (p,g),rr in sorted(group.items()):
            original=units[p,g]
            for view,metric in (('v1','y'),('common_v1','y'),('common_v2','v2'),('no_pending','v2')):
                usable=[r for r in rr if view=='v1' or int(r['keep']) and (view!='no_pending' or not int(r['pending']))]
                end=[int(r[metric]) for r in usable if int(r['matched'])]
                vals=[int(r[metric]) for r in usable if not int(r['matched'])]
                if view=='v1':
                    assert len(end)==1 and len(vals)==5
                    assert sum(vals)/len(vals)==float(original['original_mismatch_accuracy'])
                    assert end[0]==int(original['target_human_parallel_accuracy'])
                    assert all(r['text_dependency']==original['text_dependency'] for r in rr)
                if not end or not vals:continue
                bundle.append(dict(model=m,sample=view,parallel_id=p,gui=g,dep=original['text_dependency'],
                         mismatch_n=len(vals),o=sum(vals)/len(vals),target=end[0]))
        summary=oldcsv(base+'rq4_target_human_parallel_v1/rq4_target_human_parallel_summary.csv')
        for row in summary:
            rr=[r for r in bundle if r['model']==m and r['sample']=='v1' and r['dep']==row['text_dependency']]
            assert len(rr)==int(row['n_target_units'])
            assert abs(np.mean([r['target']-r['o'] for r in rr])-float(row['oracle_recoverable_gap']))<1e-12
            row.update(model=m)
        writecsv(Y/('rq4_'+m+'.csv'),summary)
    for k in ('inputs','original_controls','translation_plan','translations','pair_metadata_diff'):
        f='01_code/data/derived/interventions/rel_nllb_'+k+('.csv' if k=='pair_metadata_diff' else '.jsonl')
        x=archive(f,SUMMER)
        h=re.search(rb'^oid sha256:(\w+)$',x,re.M).group(1).decode()
        assert len(h)==64
        ctx=ROOT/'.git/lfs/objects'/h[:2]/h[2:4]/h
        issues.append(dict(model='shared',version='older_NLLB',missing=k,basename=Path(f).name,sha=h,
                   comparison='local LFS' if ctx.is_file() else 'pointer only',source=f))
    writecsv(D/'summer_raw_missing.csv',issues)
    writecsv(D/'summer_archived.csv',old)
    writecsv(Y/'rq4.csv',bundle)
    rr=Path.home()/'.cache/conda/envs/mpr-audit-r44/bin/Rscript'
    subprocess.run([str(rr),'--vanilla',str(N/'summer.R'),str(Y),str(D)],check=True)
    print(now(),'summer',len(old),len(issues),'missing/pointers')
if __name__=='__main__':
    if '--summer' not in sys.argv:grid()
    if '--grid' not in sys.argv:prior()
