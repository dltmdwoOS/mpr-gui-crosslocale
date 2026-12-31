"""Reconcile all estimates, before/after masks and signed effects without conflating experiments."""
from collections import defaultdict,Counter
from pathlib import Path
import csv,hashlib,gzip,json,sys,math,os
from replay_inputs import N,OUT,FINAL,filehash,PARTIAL,read,rows,pack

D=OUT/'tables'
COLS='experiment model metric sample comparison weighting n items directions statistic unit estimate lo hi seed p p_holm wins losses correct unparsed keyset source'.split()
STAGES=('v1','common_v1','common_v2','v2','change')
BYTES=1<<20
def csvout(f,values):
    seq=iter(values)
    first=next(seq)
    tmp=f.with_suffix(f.suffix+'.partial')
    with tmp.open('w',encoding='utf8',newline='')as g:
        w=csv.DictWriter(g,fieldnames=list(first),lineterminator='\n')
        w.writeheader()
        w.writerow(first);w.writerows(seq)
    os.replace(tmp,f)
def gzrows(f):
    with gzip.open(f,'rt',encoding='utf-8',newline='')as g:
        q=csv.DictReader(g)
        if q.fieldnames!=COLS:return
        yield from q
def family(t):
    if t=='history':return 'original'
    if t.startswith('bridge23_'):return 'interim_2.3'
    if t.startswith('bridge24_'):return 'paired_source'
    if t.startswith('panel_'):return 'paired_new_device'
    if t.startswith('frozen_'):return 'sensitivity_fixed_sample_and_keys'
    if t in ('ugif','venus'):return 'external_unchanged'
    if t in ('auto','linked','controls_auto','capability'):return 'fixed_predictions'
    if t in ('ranking_estimates','routing'):return 'exploratory'
    if t.startswith('extra_')or t=='stem_supplement112':return 'paired_supplement'
    return 'development'
def index(r,short=False):
    return tuple(r[k]for k in (['experiment','model','metric','comparison','weighting','statistic'] if short else
                               ['experiment','model','metric','comparison','weighting','statistic','sample']))
def validate(tab,rows):
    allkeys={}
    counter=Counter()
    sets=defaultdict(dict)
    for line,r in enumerate(rows,2):
        key=index(r)
        assert key not in allkeys,(tab,line,key)
        allkeys[key]=line
        n=int(r['n'])
        assert n>0 and (not r['items']or 0<int(r['items'])<=n)and len(r['keyset'])==64,(tab,line)
        assert r['unit']in ('%','pp')
        for col in ('estimate','lo','hi'):assert math.isfinite(float(r[col]))
        assert float(r['lo'])<=float(r['hi'])
        if r['unit']=='%':
            assert -1e-6<=float(r['estimate'])<=100+1e-6
            if r['correct'] and r['weighting']=='pair':
                assert abs(float(r['estimate'])-int(r['correct'])*100/n)<1.1e-6,(tab,line,key)
        if r['wins']and r['losses']:
            assert int(r['wins'])+int(r['losses'])<=n
            if r['weighting']=='pair'and r['unit']=='pp':
                assert abs(float(r['estimate'])-(int(r['wins'])-int(r['losses']))*100/n)<1.1e-6,(tab,line,key)
        if r['unparsed']:assert 0<=int(r['unparsed'])<=n
        counter[r['sample']]+=1
        sets[index(r,True)][r['sample']]=r
    delta=[]
    for key,z in sets.items():
        if 'change'not in z or not {'common_v1','common_v2'}<=z.keys():continue
        a,b,c=(z[k]for k in ('common_v1','common_v2','change'))
        for v in ('n','items','directions','keyset'):
            assert a[v]==b[v]==c[v],(tab,key,v)
        diff=float(b['estimate'])-float(a['estimate'])
        assert abs(diff-float(c['estimate']))<1.01e-6,(tab,key,diff)
        if 'v1' not in z or 'v2'not in z:continue
        e,f=z['v1'],z['v2']
        assert int(c['n'])<=min(int(e['n']),int(f['n']))
        before=float(a['estimate'])-float(e['estimate'])
        after=float(f['estimate'])-float(b['estimate'])
        total=float(f['estimate'])-float(e['estimate'])
        assert abs(total-before-float(c['estimate'])-after)<1.1e-6
        delta.append(dict(file=tab+'.csv.gz',experiment=a['experiment'],model=a['model'],metric=a['metric'],
              comparison=a['comparison'],weighting=a['weighting'],statistic=a['statistic'],
              n1=e['n'],common=a['n'],n2=f['n'],removed=int(e['n'])-int(a['n']),entered=int(f['n'])-int(a['n']),
              v1=e['estimate'],common_v1=a['estimate'],common_v2=b['estimate'],v2=f['estimate'],
              removal_shift=round(before,7),paired_change=c['estimate'],paired_lo=c['lo'],paired_hi=c['hi'],
              entry_shift=round(after,7),endpoint_shift=round(total,7),unit='pp',paired_keyset=c['keyset']))
    return counter,delta
def additional():
    # Use native units for regression fits. Do not assign prediction-level win counts to a regression contrast.
    for name in ['glmm','control_glmm','summer_endpoint','dependency_interaction','group_contrasts']:
        f=D/(name+'.csv')
        if not f.is_file():continue
        for line,x in enumerate(rows(f),2):
            r=dict.fromkeys(COLS,'')
            r.update(model=x.get('model',x.get('archive')),sample=x.get('sample',x.get('version')),
                     comparison='all',weighting='model',lo=x['lo'],hi=x['hi'],unit='pp',
                     source=name,metric='generation',statistic=x.get('contrast',''))
            if name=='glmm':
                r.update(experiment=x['analysis'],estimate=x['estimate'],items=x['items'],n=x['n'],metric=x['interval'])
            elif name=='control_glmm':
                r.update(experiment=x['experiment'],metric='odds_ratio',statistic=x['name'],estimate=x['OR'],unit='OR',
                         n=x['n_pairs'],p=x['p'])
            elif name=='summer_endpoint':
                r.update(experiment=name,weighting='target',statistic='endpoint_O',comparison=x['group'],estimate=x['estimate'],
                         items=x['items'],n=x['target_units'],seed=x['seed'])
            elif name=='dependency_interaction':
                r.update(experiment='auto_REL',statistic='D_minus_I',comparison=x['group'],estimate=x['difference'],
                         n=x['n'],weighting='pair',keyset=x['keyset'],seed='20261109+20261110')
            else:
                r.update(experiment=x['experiment'],weighting=x['weighting'],estimate=x['delta'],statistic='difference',
                         n=int(x['n1'])+int(x['n2']),items=int(x['items1'])+int(x['items2']),p=x['p'],p_holm=x['p_holm'],
                         keyset=x['keys1']+'+'+x['keys2'],seed='20261109+20261110' if x['weighting']=='pair'else '20261113+20261114')
            yield dict(table=name+'.csv',line=line,scope='estimate',**r)
def make(partial=False):
    folder=PARTIAL if partial else FINAL
    ledger=[];parts=[];stats=[]
    for f in sorted(D.glob('*.csv.gz')):
        z=list(gzrows(f))
        if not z:continue
        base=f.name[:-7]
        count,change=validate(base,z)
        parts.extend(change)
        orig=len(ledger)
        for i,r in enumerate(z,2):
            # Keep each native analysis as its own file. Long direction breakdowns remain accessible in the same format.
            if r['comparison']in ('all','symmetric','relabel_only','eligible_control','other_five','REL','no_pending',
                                   'include_choice_mapping','no_thai','single_reference')or base=='ranking_estimates':
                ledger.append(dict(table=f.name,line=i,scope=family(base),**r))
        stats.append(dict(table=f.name,sha256=filehash(f),full_rows=len(z),delta_index_rows=len(ledger)-orig,
                         paired_decompositions=len(change),scope=family(base),samples=pack(dict(count))))
    ledger.extend(additional())
    csvout(folder/'results_delta.csv',ledger)
    csvout(folder/'sample_decomposition.csv',parts)
    csvout(folder/'result_tables.csv',stats)
    print('Indexed',len(ledger),'of',sum(r['full_rows']for r in stats),'native estimates plus regressions,',len(parts),'decompositions')
if __name__=='__main__':make('--partial' in sys.argv)
