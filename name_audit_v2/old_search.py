"""Read every completed four-language method-search session. No training, selection or tuning."""
from tables24 import *
from compile24 import universe,maps
from followup_rel_4lang.method_dev import external_baselines as ext
from mpr_crosslocale.inference.answer_parser import parse_label
from mpr_crosslocale.methods.selective_alignment.schemas import digest,render
from contextlib import closing
import sys
ARCH=M/'artifacts'
sys.path.insert(0,str(M/'scripts'))
import run_oracle_exact as exact
from followup_rel_4lang.method_dev.two_stage_v2 import pipeline,backend as ts
SETS="""search_pipeline_v1 oracle_span_exact_v1 two_stage_v2_hybrid visual_selective_rewrite_screen_v1
visual_source_copy_rewrite_screen_v1 single_pass_all_screen_v1 single_pass_stem_screen_v1
stem_only_gui_screen_v1 stem_refinement_2x2_screen_v1 overnight_two_v1 e1_stem_full_dev_v1
transfer_qwen3_vl_4b_e1m0_all_v1 ocr_inventory_screen_v1 ocr_inventory_full_dev_v1
ocr_qwen3_vl_4b_v1 gpu_ocr_screen_paddle_v1 gpu_ocr_full_dev_v1
ppocr_editor_matrix_screen_v2 ppocr_editor_matrix_vd_full_dev_v1 external_baselines_v1""".split()
COHORTS=exact.COHORTS
ORACLE=['oracle_span_selective','TS_SEL_GUI_ORACLE','TS_SEL_TXT_ORACLE']
AUTO=['O','GUI_EXACT','TS_SEL_GUI_AUTO','TS_SEL_TXT_AUTO']
SOURCE=ARCH/'dataset_audit'
TARGET=Y/'old_search'
TAKE=OUT/'legacy1944'
def fixed(p,z):
    if p.exists():assert read(p)==z
    save(p,z)
def by_id(f):
    out={}
    for r in objs(f):
        k=r['pair_id']
        assert k not in out
        out[k]=r
    return out
def inputs(u):
    rows=by_id(SOURCE/'method_inputs.jsonl')
    labels=by_id(SOURCE/'evaluation_labels_PRIVATE.jsonl')
    source=by_id(SOURCE/'oracle_spans_DIAGNOSTIC_ONLY.jsonl')
    assert len(rows)==1944 and labels.keys()==rows.keys()==source.keys()
    orig,_,_,final=maps()
    pairs={}
    for k,row in rows.items():
        x=u[k];p,q,g=keys(k)
        assert x['v1']['O']==fields(row)and x['sha']==row['image_sha256']
        assert x['gold1']==labels[k]['gold_answer']
        assert (labels[k]['split']=='main')==(x['split']=='dev')
        assert labels[k]['primary_included']==(k!='rel::5/forest_9.jpg::zh::ru')
        def src(m):
            item=m[x['index']]
            assert pid(item)==p
            bare=[{**y,'field':f}for f in F for y in item['spans'][q][f]]
            val={'pair_id':k,'oracle_span':True,'referents':bare}
            return exact.source_refs(row,val)
        r0=src(orig);r1=src(final)
        assert r0==exact.source_refs(row,source[k])
        pairs[k]=(r0,r1)
    assert sum(a!=b for a,b in pairs.values())==138
    return rows,pairs,labels
def list_files():
    for s in SETS:
        for f in sorted((ARCH/s).glob('**/predictions.jsonl')):
            yield s,f
def cond_model(p):
    t=p.parent/'contract.json'
    if not t.exists():t=p.parent.parent/'contract.json'
    if not t.exists():
        assert 'attempt_import'in p.parts and 'E0_M0'in p.parts
        return QW,None
    r=read(t)
    d=r.get('downstream',r);m=d['model_config']['model_id']
    assert d['batch_size']==3 and m in ['Qwen/Qwen3-VL-8B-Instruct','Qwen/Qwen3-VL-4B-Instruct']
    return (QW if '-8B-'in m else 'qwen3_vl_4b'),filehash(t)
def read_pred(p,u):
    model,digest_=cond_model(p)
    groups=defaultdict(dict)
    for z in objs(p):
        arm=z['condition'];k=z['pair_id']
        assert pid(z)==keys(k)[0] and k in u and k not in groups[arm]
        assert z['execution_mode']=='gpu' and z['status']=='success',(p,k,z['status'])
        y=z['parsed_generated_label']
        assert (ext.parse_clp_answer if arm=='CLP_GUI_LM_VLM'else parse_label)(z['generated_text'])==y,(p,k)
        groups[arm][k]=[y,z.get('cache_hit'),sha(z['rendered_prompt'])if z.get('rendered_prompt') else None,z['batch_id'],z['batch_size']]
    assert groups
    return model,digest_,groups
def cohort(p,ks,cohorts):
    name=[x for x,vals in cohorts.items()if vals==set(ks)]
    if not name:
        assert set(ks)<=set.union(*cohorts.values())
        return 'probe'+str(len(ks))
    return name[0]
def regrade(u):
    TARGET.mkdir(exist_ok=True);TAKE.mkdir(exist_ok=True)
    rows,pairs,labels=inputs(u)
    cohorts={name:set(by_id(ARCH/'oracle_span_exact_v1'/name/'inputs.jsonl'))for name in COHORTS}
    assert sum(map(len,cohorts.values()))==len(rows)
    plans=[];table=[];proof=[];lookup={}
    for i,(s,p) in enumerate(list_files()):
        model,c,groups=read_pred(p,u)
        file=filehash(p)
        for a,r in groups.items():
            ids=sorted(r)
            assert set(ids)<=rows.keys()
            tag=cohort(p,ids,cohorts)
            key='v1_'+s+'_'+str(i).zfill(3)
            mask=np.asarray([labels[k]['split']=='main' and labels[k]['primary_included'] for k in ids])
            keep=mask&np.array([u[k]['keep']for k in ids])
            source_change=np.array([pairs[k][0]!=pairs[k][1] and a in ORACLE for k in ids])
            old=pa.vec([r[k][0]==u[k]['gold1']for k in ids])
            new=pa.vec([r[k][0]==u[k]['gold2']for k in ids])
            unparsed=pa.vec([r[k][0]is None for k in ids])
            plans.append(dict(experiment=key,model=model,source=str(p.relative_to(ROOT)),split=tag,arm=a,rows=len(ids),
                    legacy_main=int(mask.sum()),keep=int(keep.sum()),key_updates=sum(int(u[k]['gold1']!=u[k]['gold2']and h)for k,h in zip(ids,keep)),
                    changed=int(source_change.sum()),changed_kept=int((keep&source_change).sum()),labels=int(old.sum()),primary_correct=int(old[mask].sum()),
                    invalid=int(unparsed.sum()),reused=sum(bool(v[1])for v in r.values()),prompts=sum(bool(v[2])for v in r.values()),
                    batch_ids=len({v[3]for v in r.values()}),input_keys=sha(pack(ids)),contract_sha=c,source_sha=file))
            proof.append([key,a,[[k,*r[k]]for k in ids]])
            lookup[key,a]=dict(zip(ids,[r[k][0]for k in ids]))
            if a in ORACLE:continue
            met=np.asarray([[r[k][0]]for k in ids],dtype=object)
            for sample,flag,answer in [('v1',mask,old),('common_v1',keep,old),('common_v2',keep,new),('v2',keep,new),
                         ('change',keep,new-old),('pilot',~mask&np.array([labels[k]['split']=='pilot'for k in ids]),old)]:
                if not flag.any():continue
                ks=[k for k,m in zip(ids,flag)if m]
                t=pa.data(ks,answer[flag,None],sample,key,model,[a],lambda x:{},pa.invalid(met[flag]),
                    source='development_archive',diff=sample=='change')[0]
                t.update(pa.cluster([keys(k)[0]for k in ks],{t['statistic']:answer[flag]},20261115)[t['statistic']])
                table.append(t)
    assert i==99
    rowsz(PROOF/'legacy_conditions.jsonl.gz',proof)
    writecsv(D/'legacy_population.csv',plans)
    write('legacy_counts',table)
    print(now(),len(plans),sum(r['rows']for r in plans),len(table),'changed',sum(r['changed']for r in plans),flush=True)
    return rows,pairs,labels
if __name__=='__main__':regrade(universe(True))
