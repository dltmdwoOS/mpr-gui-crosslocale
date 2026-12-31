"""4-language historical frames. Audit treatment rendering, frame order and copied predictions."""
from tables24 import *
from compile24 import universe
from history_stats import records,MODELS,suff
from panel_plan import ARMS
import tarfile
FOLD=M.parent/'artifacts/new_models_expA_20261115'
GRID=M.parent/'results'
PRE=Y/'control_fits'
ORIGINAL={'qwen':'qwen2_5_vl_7b_batch32','internvl':'internvl2_5_8b'}
STEMS={'qwen3':QW,'internvl35':MODELS[2]}
def early_ot(u):
    f,=(FOLD/'packages/internvl25_expA').glob('*.tar.gz')
    assert filehash(f)==f.with_suffix('.gz.sha256').read_text().split()[0]
    observed=defaultdict(dict)
    with tarfile.open(f)as tar:
        for line in tar.extractfile('./expA_internvl25_8b/expa_full/predictions.jsonl'):
            r=json.loads(line);k=r['pair_id'];a=r['condition'];z=u[k]
            assert r['gold_answer']==z['gold1'] and join(z['v1'][a])in r['rendered_prompt']
            assert a not in observed[k] and z['split']=='dev'and suff(k)
            y=r['parsed_generated_label']
            assert (y==z['gold1'])==r['generation_correct']
            observed[k][a]=[y,r['scored_predicted_label']]
    assert len(observed)==1896 and all(v.keys()==set('OTR')for v in observed.values())
    rowsz(PROOF/'early_expA_iv25.jsonl.gz',sorted(observed.items()))
    vals=records(MODELS[4])['expa']
    diff=[]
    for k,v in observed.items():
        for i,a in enumerate('OTR'):
            ref=vals[k][0][i]
            if ref!=v[a][0]:
                diff.append(dict(pair=k,arm=a,initial=v[a][0],later=ref,correct_flip=int((ref==u[k]['gold1'])!=(v[a][0]==u[k]['gold1']))))
    writecsv(D/'IV25_4lang_expa_drift.csv',diff)
    return observed
def actual_files():
    pool={('rel',tag):GRID/'analysis_ready/glmm_rows.csv' for tag in ORIGINAL}
    for tag in STEMS:
        pool['stem',tag]=GRID/'rstem_ropts_20261110'/tag/'analysis_out/glmm_rows.csv'
    for f in sorted((FOLD/'analysis').glob('**/glmm_rows.csv')):
        key=STEMS[f.parent.name.removeprefix('analysis_')] if f.parent.name.startswith('analysis_')else f.parent.parent.name
        pool['expa',key]=f
    assert len(pool)==10
    return pool
def earlier(tag):return dict(objs(PROOF/('early_'+tag+'.jsonl.gz')))
def features(t,tag,arms,k,labels,gold,dep):
    item,q,g=keys(k)
    assert q!=g and suff(k)
    for a,(y,b) in zip(arms,labels,strict=True):
        if t=='rel':
            yield dict(model=tag,parallel_id=item,pair_id=k,query_language=q,gui_language=g,text_dependency=dep,
                  condition=a,reference_alignment=int(a in 'RF'),context_localization=int(a in 'CF'),generation_correct=int(y==gold))
        else:
            val=dict(correct=int(y==gold))
            if t=='stem':
                val.update(scoring_correct=int(b==gold),condition=a,stem_gui=int(a in ('R','R_stem')),opts_gui=int(a in ('R','R_opts')))
            else:val['condition']=a
            yield dict(**val,item=item,pair=k,query_language=q,gui_language=g)
def write(stage,t,tag,rows):
    path=PRE/stage/f'{t}_{tag}.csv'
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp')
    writecsv(temp,rows)
    if path.exists():assert filehash(temp)==filehash(path)
    temp.replace(path)
    return path
def original():
    u=universe(True);iv=early_ot(u)
    check=[]
    for (t,tag),f in actual_files().items():
        if t=='expa':
            if tag==MODELS[4]:values=iv
            else:
                values={k:dict(zip('OTR',zip(*y)))for k,y in records(tag)['expa'].items()if suff(k)}
        else:values=earlier(ORIGINAL.get(tag,tag))
        arms=ARMS[t]
        ids=[k for k in values if t=='stem'or(t=='rel' and u[k]['eligible1'])or(t=='expa'and u[k]['primary1'])]
        out=[]
        reference={(x.get('pair',x.get('pair_id')),x['condition']):x for x in csvrows(f)if t!='rel' or x['model']==tag}
        for k in sorted(ids):
            z=u[k]
            labels=[values[k][a]for a in arms]
            for row in features(t,tag,arms,k,labels,z['gold1'],z['dep']):
                ref=reference.pop((k,row['condition']))
                for key,v in row.items():assert str(v)==ref[key],(tag,t,k,key,v,ref[key])
                out.append(row)
        assert not reference
        g=write('historical',t,tag,out)
        check.append(dict(study=t,archive=tag,keys=len(ids),rows=len(out),file=str(f.relative_to(ROOT)),
                          source=filehash(f),reconstructed=filehash(g)))
        print(t,tag,len(ids),flush=True)
    writecsv(D/'historical_glmm_inputs.csv',check)
def current(m):
    import panel_stats as ps,four25
    u=meta(True)
    if m==four25.NAME:
        grid={'rel':dict(objs(PROOF/'slots4.jsonl.gz'))}
    else:grid=ps.read_matrix()
    answer=ps.trials(m)
    for (t,tag),_ in actual_files().items():
        name={'internvl':MODELS[4],'qwen':four25.NAME}.get(tag,STEMS.get(tag,tag))
        if m!=name:continue
        arms=ARMS[t]
        ids=sorted(k for k in grid[t]if suff(k)and not u[k]['diagonal'])
        for edition in ('paired_v1','common_v1','common_v2','v2'):
            out=[]
            for k in ids:
                z=u[k]
                a=z['primary1'] if t=='expa'else z['eligible1'] if t=='rel'else True
                b=z['primary2'] if t=='expa'else z['eligible2'] if t=='rel'else z['keep']
                if not dict(paired_v1=a,common_v1=a and b,common_v2=a and b,v2=b)[edition]:continue
                j=int(edition.endswith('2'))
                labels=[answer[i]for i in grid[t][k][j]]
                out.extend(features(t,tag,arms,k,labels,z['gold2'if j else 'gold1'],z['dep']))
            g=write(edition,t,tag,out)
            print(edition,name,len(out),str(g.name),flush=True)
if __name__=='__main__':
    import sys
    if len(sys.argv)==1:original()
    else:current(sys.argv[1])
