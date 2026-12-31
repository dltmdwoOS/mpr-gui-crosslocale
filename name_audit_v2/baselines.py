"""Independent re-score of historical, non-reference editing pipelines. Keep their failures."""
from tables24 import *
from history_stats import MODELS,records,E,arc
from compile24 import universe
from contextlib import closing
import sqlite3,sys
ART=M/'artifacts'
P1=ART/'p1p2_incremental_v1'
FIX='method_6lang_fixedL_20261125/results/'
SELF='method_6lang_20261119/results/'
OUTFILE=PROOF/'early_editors.jsonl.gz'

def recall():
    # Answers are generated labels, never template labels imputed from correctness.
    sm=read(P1/'p1_solver/summary.json')
    pl=read(P1/'p1_exact_delta/plan.json')
    with closing(sqlite3.connect((P1/'p1_solver/predictions.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True))as con:
        delta=[v for x, in con.execute('select predictions from batches')for v in json.loads(x)]
    assert len(delta)==len({v['input_id']for v in delta})==pl['rerun_rows']==4268
    alt={(v['pair_id'],v['scope']):join({Q:v[Q],**v['options']}) for v in objs(P1/'p1_edit/candidate_edits.jsonl.gz')}
    return sm,pl,{v['input_id']:v['parsed_generated_label']for v in delta},alt

def check_rewrites(u):
    expected={}
    for scope in 'SH':
        p=FIX+'heldout/edit_x/edit_L/rewrite_L-D-'+scope+'.jsonl.gz'
        for r in arc.jl(p):
            k=r['pair_id']
            assert (k,scope)not in expected and r['image_sha256']==u[k]['sha'] and r['option_order']==list('ABCD')
            assert not r['gold_target_used']
            assert join({Q:r[Q],**r['options']})==r['modified_question']
            if scope=='S':
                assert all(u[k]['v1']['O'][a]==r['options'][a]for a in 'ABCD')
            expected[k,scope]=r['modified_question']
    assert len(expected)==12400
    return expected

def legacy(u):
    gold={k for k,r in u.items() if r['split']=='dev' and not (set(keys(k)[1:])&set(L[4:]))
          and k!='rel::5/forest_9.jpg::zh::ru'}
    assert len(gold)==1895
    data=defaultdict(dict)
    for split in ('screen','selection','internal_evaluation'):
        p=ART/'external_baselines_v1'/split
        for q in [p/'comparison_references.jsonl',*sorted(p.glob('infer_*/attempt_0001/evaluation/predictions.jsonl'))]:
            for r in objs(q):
                if (k:=r['pair_id'])in gold:
                    c=r['condition']
                    assert c not in data[k]
                    data[k][c]=r['parsed_generated_label']
    assert data.keys()==gold
    return data

def historical_rows(u):
    old=legacy(u)
    sm,pl,delta,alt=recall()
    texts=check_rewrites(u)
    def pack_rows(exp,m,d,arms):
        for k,r in sorted(d.items()):
            assert r.keys()==set(arms)
            yield [exp,m,k,arms,[r[a]for a in arms]]
    yield from pack_rows('legacy4',QW,old,list(next(iter(old.values()))))
    coverage=[]
    for model in MODELS:
        v=records(model)
        for exp,split,pattern,arm in (
            ('fixed_dev','dev','^'+FIX+'unpacked/'+model+'/.*full/predictions.jsonl.gz','L'),
            ('self_dev','dev','^'+SELF+'full_'+model+'/.*full/predictions.jsonl.gz','V'),
            ('fixed_follow','follow','^'+FIX+'heldout/'+model+'/.*/L/full/predictions.jsonl.gz','L')):
            files=arc.paths(pattern)
            n={'dev':4740,'follow':6200}[split]
            if not files:
                assert exp=='self_dev'
                coverage.append(dict(experiment=exp,model=model,source='not found in ARC',per_arm=0,question_hash='',render_hash='',attempts='',identity='',v2_kept=''))
                continue
            path,=files
            d={k:{'O':y[0][0]} for k,y in v['stem' if split=='dev'else 'OT'].items()}
            assert len(d)==n
            qhash=[];phash=[];attempts=set();changed=set();actual=set();comp=Counter()
            for r in arc.jl(path):
                k,c=r['pair_id'],r['condition'][-1]
                a=arm+c
                assert r['condition']=='M_'+c and c in 'SH' and a not in d[k]
                assert u[k]['split']==split and r['gold_answer']==u[k]['gold1'] and r['status']=='success'
                y=r['parsed_generated_label']
                assert bool(r['generation_correct'])==(y==r['gold_answer'])
                d[k][a]=y
                q=r['question']
                assert q and q in r['rendered_prompt']
                if c=='S':assert q.endswith(' '+' '.join(x+': '+u[k]['v1']['O'][x] for x in 'ABCD'))
                qhash.append([k,c,sha(q)])
                phash.append(sha(r['rendered_prompt']))
                attempts.add(r['experiment_fingerprint'])
                comp['same']+=q==join(u[k]['v1']['O'])
                if exp=='fixed_follow':
                    assert q==texts[k,c]
                    if model==QW:
                        assert r['experiment_fingerprint']==sm['contract']['baseline_fingerprint']
                        ident=r['input_id'];bid=r['batch_id']
                        if alt.get((k,c),q)!=q:
                            changed.add(bid);comp[c]+=1
                        if ident in delta:actual.add(bid);comp['rerun']+=1
                        d[k]['P1'+c]=delta.get(ident,y)
            assert len(qhash)==2*n and len(attempts)==1
            if exp=='fixed_follow' and model==QW:
                assert changed==actual and len(actual)==pl['rerun_batches']
                assert comp['rerun']==pl['rerun_rows'] and comp['S']+comp['H']==pl['changed_rows']
            coverage.append(dict(experiment=exp,model=model,source=path,per_arm=n,question_hash=sha(pack(qhash)),
                        render_hash=sha(pack(phash)),attempts=next(iter(attempts)),identity=comp['same'],v2_kept=sum(u[k]['keep'] for k in d)))
            arms=['O',arm+'S',arm+'H']
            if exp=='fixed_follow'and model==QW:arms+=['P1S','P1H']
            yield from pack_rows(exp,model,d,arms)
        print(now(),model,'old editor verified',flush=True)
    writecsv(D/'early_editor_contracts.csv',coverage)

def score(u):
    rows=[]
    ref={(r['model'],r['phase'],r['arm']):r for r in csvrows(E/'B4_history.csv')}
    for (exp,m),group in itertools.groupby(objs(OUTFILE),lambda r:tuple(r[:2])):
        g=list(group)
        ids=[r[2]for r in g]
        arms=g[0][3]
        assert arms[0]=='O' and all(r[3]==arms for r in g)
        y=np.array([r[4]for r in g],dtype=object)
        keep=flags(u,ids,lambda v:v['keep'])
        old=pa.score(y,v1_original(u,ids)); new=pa.score(y,v2_label(u,ids))
        bad=~np.isin(y,list('ABCD'))
        def effects(x):
            v={a+'_O':d-x[:,0]for a,d in zip(arms[1:],x.T[1:])}
            if exp!='legacy4':
                v['H_S']=x[:,2]-x[:,1]
                if 'P1S' in arms:v.update(P1S_LS=x[:,3]-x[:,1],P1H_LH=x[:,4]-x[:,2])
            return v
        for i,a in enumerate(arms):
            if exp=='self_dev' and i:continue
            key={'fixed_dev':'dev','self_dev':'dev','fixed_follow':'heldout','legacy4':'old4'}[exp]
            b=(a[0]+'_'+a[-1] if key=='dev'and i else a)
            if a.startswith('P1'):b='L'+a[-1];key='occurrence replay'
            r=ref[m,key,b]
            assert old[:,i].sum()==int(r['correct']) and len(ids)==int(r['n'])
            if r['invalid']:assert bad[:,i].sum()==int(r['invalid'])
        rows+=pa.audit_sets(u,ids,old,new,np.ones(len(ids),bool),keep,exp,m,arms,effects,
                           (bad,bad),source='ARC generated labels / same original inputs',
                           masks={dep:flags(u,ids,lambda v:v['dep']==dep) for dep in ('dependent','independent')})
    write('early_editors',rows)
    print('Rechecked',len(rows),'early editor statistics')
if __name__=='__main__':
    if '--score'not in sys.argv:rowsz(OUTFILE,historical_rows(universe(True)))
    score(meta(True))
