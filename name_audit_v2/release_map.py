"""Trace DIST v1 back to the frozen evidence, without changing the release."""
from base import *
from stress import MODELS
from collections import Counter
import io,sys
FOLDER=N/'reviewed'
PROOF=FOLDER/'predictions'
RESULT=FOLDER/'primary'
CHANGES=[]
TABLE='results/tables.md'
def data(path):
    b=archive('data/'+path,DIST)
    return gzip.decompress(b) if path.endswith('.gz') else b
def rows(path):
    yield from csv.DictReader(io.StringIO(data(path).decode('utf-8-sig')))
def record(path,m,n,unit,degree,region,to,what):
    CHANGES.append(dict(dist=DIST,path='data/'+path,sha256=sha(archive('data/'+path,DIST)),model=m,rows=n,unit=unit,
      compared_to=degree,display=TABLE+'#L'+str(region),audit=to,action=what))
def check(u):
    for m in MODELS:
        ds={}
        for t,k,v,_ in objs(PROOF/(m+'_archive.jsonl.gz')):
            if t in ('expa','rel'):
                assert (t,k) not in ds
                ds[t,k]=[int(a==u[k]['gold1'])for a in v]
        p=f'controls/orcf/{m}.csv.gz'
        seen=set()
        for r0 in rows(p):
            k='::'.join(r0[j]for j in ['item','source','screen'])
            assert k not in seen
            seen.add(k)
            assert [int(r0[j])for j in 'ORCF']==ds['rel',k], (p,k)
        assert seen=={k for t,k in ds if t=='rel' and u[k]['eligible1'] and u[k]['dep']=='dependent'}
        record(p,m,len(seen),'quartets','archive generation correct for each O R C F',12,'tables/history.csv.gz + panel',
               'preserve partial FR-JA only' if len(seen)<8922 else 'retain historical cells plus fresh v1 and v2')
        p=f'controls/{m}.csv.gz'
        seen=set()
        for row in rows(p):
            k,a=row['pair'],row['condition']
            assert k=='::'.join(row[j]for j in ('item','query_language','gui_language'))
            assert (k,a)not in seen
            seen.add((k,a))
            assert int(row['correct'])==ds['expa',k]['OTR'.index(a)],(m,k,a)
        assert seen=={(k,a)for (t,k)in ds if t=='expa'and u[k]['primary1']for a in 'OTR'}
        record(p,m,len(seen),'condition rows','archive generation correct per condition',24,
               'tables/history.csv.gz + panel','apply common eligibility and equal item weights')
    p='rel/paired.csv.gz'
    labels={(m,k,arm):(int(y[0]==g),int(y[0]is not None)) for m,k,g,a,b in objs(PROOF/'automatic.jsonl.gz')
            for arm,y in [('REL_O',a),('Current',b)]if y is not None}
    counts=Counter()
    for row in rows(p):
        k='::'.join(row[f]for f in ['parallel_id','source_language','gui_language'])
        assert u[k]['dep']==row['text_dependency']
        m,arm=row['model'],row['condition']
        hit,parse=labels.pop((m,k,arm))
        assert (hit,parse)==(int(row['generated_correct']),int(row['parse_success'])),(m,k,arm)
        counts[m]+=1
    assert not labels
    for m,n in counts.items():record(p,m,n,'condition rows','paired generation correct + parse',
          38,'tables/auto.csv.gz','keep individual missing original and use reviewed key and mask')
    for m in ['qwen3_vl_8b','internvl35_4b']:
        for split,i in [('development',88),('heldout',104)]:
            col={}
            for row in objs(PROOF/'controls.jsonl.gz'):
                if row[:2]!=[m,split]:continue
                if len(row)==3:arms=row[-1]
                else:
                    _,_,k,g,x=row
                    assert k not in col
                    col[k]=(g,dict(zip(arms,x,strict=True)))
            p=f'followup/{m}_{split}.json.gz'
            ob=json.loads(data(p))
            full=json.loads(gzip.decompress((M/'reports/phase_b'/Path(p).name).read_bytes()))
            ix=[full['arms'].index(n)for n in ob['arms']]
            # DIST keeps only selected arms. Re-index equality classes by the first retained arm.
            assert len(ix)==len(set(ix))
            for x,y in zip(ob['rows'],full['rows'],strict=True):
                alias=[y[6][i]for i in ix]
                assert x==y[:5]+[[y[5][i]for i in ix],[alias.index(v)for v in alias],
                                  [v for v in y[7]if v in ob['arms']]]
            assert len(ob['rows'])==len(col)
            seen=set()
            for vals in ob['rows']:
                k='::'.join(vals[:3])
                assert k not in seen
                seen.add(k)
                g,vc=col[k]
                assert g==vals[4]==u[k]['gold1'] and vals[3]==u[k]['dep']
                assert [vc[j]for j in ob['arms']]==[w[:2] for w in vals[5]]
            assert seen==set(col)
            h=i+32*(m.startswith('internvl'))-5*(split=='heldout'and m.startswith('internvl'))
            record(p,m,len(col),'MCQs','selected DEV conditions, projected aliases, letters and new inference flags',h,'tables/controls_auto.csv.gz',
                   'same inputs updated paired scope')
        p=f'followup/{m}_screens.json.gz'
        old=json.loads(data(p))
        for k,(g,vc)in col.items():
            a,b,c=keys(k)
            prev=old.pop(f'cross_locale::{a}::q={b}::gui={c}')
            assert {key:int(vc[key][0]==g)for key in ('original','proposed','same_family','other_family')}==prev
        assert not old
        record(p,m,len(col),'MCQs','4 screen-control flags',h,'tables/controls_auto.csv.gz','same inputs updated paired scope')
        p=f'ugif/{m}.jsonl.gz'
        original=list(map(json.loads,data(p).splitlines()))
        assert original==list(objs(M/'reports/ugif_results'/m/'outcomes.jsonl.gz'))
        record(p,m,len(original),'MCQs','all DEV ids, seven labels, keys and image hashes',147,'tables/ugif.csv.gz','independent task unchanged')
    p='followup/ground.json.gz'
    old=json.loads(data(p))
    assert old==json.loads(gzip.decompress((M/'reports/phase_b/ground.json.gz').read_bytes()))
    assert len(set(x['pair_id']for x in old))==len(old)==1896
    record(p,MODELS[0],len(old),'anchors','all DEV prompts, raw, bbox, image and pair id',52,'tables/linked.csv.gz',
           'rescore reviewed common anchors and MCQ separately')
    for name in ['qwen','internvl']:
        p='diagnosis/'+name+'.csv.gz'
        group=set()
        for row in rows(p):
            k='::'.join(row[f]for f in ['parallel_id','question_language','gui_language'])
            assert k not in group
            group.add(k)
            assert int(row['generation_correct'])==int(row['gold']==row['prediction'])
            if row['dimension']=='rel':
                assert row['gold']==u[k]['gold1']
        assert len(group)==79020
        record(p,name,len(group),'original MCQs','integrity, generation and REL key consistency',5,'tables/glmm.csv',
               'source diagnosis, independent of name replacements')
    for name in ['original','aligned']:
        p='rel/'+name+'.csv.gz'
        assert archive('data/'+p,DIST)==(ROOT.parent/'mpr-reproduction/data'/p).read_bytes()
        n=sum(1 for row in rows(p))
        assert n==79020
        record(p,MODELS[0],n,'MCQs','same as verified source in autos24',76,'tables/capability.csv.gz',
               'non REL unchanged, update REL eligibility and key')
    assert len(CHANGES)==34
    writecsv(RESULT/'dist_trace.csv',CHANGES)
    print('DIST evidence',len(CHANGES),sum(r['rows'] for r in CHANGES),'mixed logical units')
if __name__=='__main__':
    src=N/'work/v24/partial' if '--partial'in sys.argv else PROOF
    check({r['id']:r for r in objs(src/'inclusion.jsonl.gz')})
