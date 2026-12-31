"""Independent CPU audit requiring only standard Python 3.11+ and NumPy.

Re-score letter decisions, recompute point hits and paired item bootstrap distributions.
No calls to any experiment, generation, fitting or table-building module. The alternate
design uses explicit contrast vectors and item draws from choice rather than the
original score functions, draws of integer indices and cached bootstrap utility.
"""
import numpy as np
import csv,sys,gzip,json,hashlib,argparse
from pathlib import Path
from functools import lru_cache
from collections import Counter,defaultdict

N=Path(__file__).resolve().parent
D=N/'reviewed'/'tables'
P=N/'reviewed'/'predictions'
M=['qwen3_vl_8b','qwen3_vl_4b','internvl35_8b','internvl35_4b','internvl25_8b','uitars_15_7b','minicpm_v45']
lead=[M[0],M[3]]
fixed=Counter()
tables={}
audit={}
parts={}
def read(filename,where=None):
    if where is None:where=P
    with gzip.open(where/(filename+'.jsonl.gz'),'rt',encoding='utf-8')as src:
        for line in src:yield json.loads(line)
def h(ids):
    return hashlib.sha256(json.dumps(sorted(ids),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def load(name):
    path=D/(name+'.csv.gz')
    tally=defaultdict(dict)
    with gzip.open(path,'rt',encoding='utf-8')as stream:
        for r in csv.DictReader(stream):
            if r['comparison']!='all':continue
            idx=tuple(r[a]for a in ('experiment','model','metric','sample','weighting'))
            key=r['statistic']
            assert key not in tally[idx],(name,idx,key)
            tally[idx][key]=r
    tables[name]=tally
def design(kind,arms):
    """The contrast is defined on the listed columns, in that order."""
    defs={
    'rel':dict(R_O=[-1,1,0,0],C_O=[-1,0,1,0],F_C=[0,0,-1,1],F_R=[0,-1,0,1],interaction=[1,-1,-1,1]),
    'OT':dict(T_O=[-1,1]),
    'expa':dict(T_O=[-1,1,0],R_O=[-1,0,1],R_T=[0,-1,1]),
    'stem':dict(Rstem_O=[-1,1,0,0],Ropts_O=[-1,0,1,0],R_O=[-1,0,0,1],stem=[-.5,.5,-.5,.5],options=[-.5,-.5,.5,.5],
                interaction=[1,-1,-1,1],stem_minus_options=[0,1,-1,0]),
    'retry':dict(R_T=[0,-1,1,0],retry_T=[0,-1,0,1],R_retry=[0,0,1,-1]),
    'joined':dict(R_T=[0,0,1,-1],O_drift=[1,-1,0,0],R_O_minus_T_O=[-1,1,1,-1]),
    'bridge':dict(RR_TT=[0,1,0,0,-1],stem=[0,.5,.5,-.5,-.5],options=[0,.5,-.5,.5,-.5],
           interaction=[0,1,-1,-1,1],stem_minus_options=[0,0,1,-1,0],RR_O=[-1,1,0,0,0],TT_O=[-1,0,0,0,1],
           stem_given_R=[0,1,0,-1,0],stem_given_T=[0,0,1,0,-1],opts_given_R=[0,1,-1,0,0],opts_given_T=[0,0,0,1,-1]),
    'scope':dict(V1_O=[-1,1,0,0],options_O=[-1,0,1,0],both_O=[-1,0,0,1],both_V1=[0,-1,0,1],interaction=[1,-1,-1,1]),
    'ground':dict(ground=[-1,0,1,0,0,0],MCQ=[0,0,0,0,-1,1],gap=[-1,0,1,0,1,-1],R_O=[-1,1,0,0,0,0],
               R_V1=[0,1,-1,0,0,0],Inline_V1=[0,0,-1,1,0,0]),
    'auto':dict(V1_O=[-1,1])}
    basis=np.eye(len(arms))
    if kind=='phase':
        items={arms[j]+'_O':basis[j]-basis[0] for j in range(1,len(arms))}
        items.update({'V1_'+arms[j]:basis[1]-basis[j]for j in range(2,len(arms))})
    elif kind=='stem112':
        pairs=[(1,0),(2,1),(3,0),(3,1),(4,0),(3,4),(5,0),(5,3),(5,4),(5,1),(6,0),(6,3),(6,1)]
        items={arms[j]+'_'+arms[k]:basis[j]-basis[k]for j,k in pairs}
    elif kind=='span_exact':
        items={'oracle_'+arms[j]:basis[2]-basis[j] for j in (1,0,4,3,5)}
    elif kind=='span_ts':
        items={'TS_GUI_O':basis[3]-basis[0],'TS_TXT_O':basis[4]-basis[0],
               'TS_GUI_auto':basis[3]-basis[1],'TS_TXT_auto':basis[4]-basis[2]}
    elif kind=='retired':
        items={'BF16_minus_MLX':basis[2]-basis[1],'V1_minus_BF16':basis[3]-basis[2],
               'V1_minus_MLX':basis[3]-basis[1]}
    else:items=defs[{'follow':'expa','points':'rel'}.get(kind,kind)]
    items.update({'accuracy_'+k:v for k,v in zip(arms,basis,strict=True)})
    return list(items),np.stack(list(items.values())).T
@lru_cache(maxsize=7)
def draws(size,seed):
    rng=np.random.default_rng(seed)
    # Re-sample semantic items exactly 10,000 times and count copies within each resample.
    reps=np.zeros((10000,size),dtype=np.float64)
    for s in range(0,10000,500):
        samples=rng.choice(size,size=(500,size),replace=True)
        np.add.at(reps,(np.arange(s,s+500)[:,None],samples),1)
    assert np.all(reps.sum(1)==size)
    return reps
def eq(v,t):
    assert abs(float(v)-float(t))<=5.01e-8,(v,t)
def check(tab,exp,m,metric,sample,ids,kind,arms,correct,bad=None,weight='pair',*,diff=False):
    assert ids and len(ids)==len(set(ids))==len(correct)
    idx=(exp,m,metric,sample,weight)
    if tab not in tables:load(tab)
    target=tables[tab][idx]
    stats,coef=design(kind,arms)
    assert set(target)==set(stats),(tab,idx,set(target)^set(stats))
    entries=[parts[k] for k in ids]
    a=Counter(x[0] for x in entries)
    pids=sorted(a)
    pos={k:i for i,k in enumerate(pids)}
    geom=len({x[1:] for x in entries})
    keyset=h(ids)
    ids_by_item=np.asarray([pos[x[0]]for x in entries])
    y=correct@coef
    if kind=='bridge':
        assert np.all(y[:,stats.index('RR_TT')]==y[:,stats.index('stem')]+y[:,stats.index('options')])
    totals=np.stack([np.bincount(ids_by_item,weights=c,minlength=len(a)) for c in y.T]).T
    size=np.asarray([a[k] for k in pids],float)
    if weight=='item':
        totals=totals/size[:,None]
        size=np.ones_like(size)
    point=100*totals.sum(0)/size.sum()
    rawp={}
    effect_seed=42 if kind=='rel' else 20261113 if weight=='item' and kind!='stem' else 20261109
    if kind in ('span_exact','span_ts'):effect_seed=20261115
    seeds=[20261109 if kind=='rel' and stat=='interaction' and not diff else effect_seed for stat in stats]
    for seed in set(seeds):
        wr=draws(len(a),seed)
        cols=[i for i,v in enumerate(seeds)if v==seed]
        boot=(wr@totals[:,cols])/(wr@size)[:,None]
        if seed==42:limits=np.partition(boot,[249,9749],axis=0)[[249,9749]]
        else:limits=np.quantile(boot,[.025,.975],axis=0)
        for j,i in enumerate(cols):
            stat=stats[i]
            r=target[stat]
            assert (int(r['n']),int(r['items']),int(r['directions']),int(r['seed']),r['keyset'])==(len(ids),len(a),geom,seed,keyset),(tab,idx,stat)
            for label,want in [('estimate',point[i]),('lo',100*limits[0,j]),('hi',100*limits[1,j])]:
                try:eq(r[label],want)
                except AssertionError as e:raise AssertionError((tab,idx,stat,label,*e.args)) from e
            if r['p']:
                adj=int(kind!='stem')
                nobs=np.minimum((boot[:,j]<=.5e-12).sum(),(boot[:,j]>=-.5e-12).sum())
                p=min(1,2*(nobs+adj)/(10000+adj))
                rawp[stat]=p
                if p==0:assert r['p']=='<0.0002'
                else:eq(r['p'],p)
            if r['correct']:
                assert not diff and r['unit']=='%' and int(r['correct'])==sum(y[:,i])
                if bad is not None:
                    assert int(r['unparsed'])==bad[:,arms.index(stat[9:])].sum()
            if r['wins']:
                assert int(r['wins'])==sum(y[:,i]==1)and int(r['losses'])==sum(y[:,i]==-1)
            fixed[tab]+=1
    family={'rel':{'R_O','C_O','F_C','F_R'},'stem':{'stem','options','interaction'},'expa':{'T_O','R_T'}}.get(kind,set())
    assert rawp.keys()==family
    largest=0
    for i,name in enumerate(sorted(rawp,key=rawp.get)):
        largest=max(largest,min(1,(len(rawp)-i)*rawp[name]))
        if largest==0:assert target[name]['p_holm']=='<0.0002'
        else:eq(target[name]['p_holm'],largest)
def matrix(ids,y,version):
    truth=np.array([audit[k]['gold'+str(version)] for k in ids])
    return (y==truth[:,None]).astype(int)
def masks(ids,kind,dep=''):
    if kind=='rel':
        return [np.array([audit[k]['eligible'+v] and audit[k]['dep']==dep for k in ids],bool)for v in '12']
    if kind in ('expa','follow','retry'):
        return [np.array([audit[k]['primary'+v]for k in ids],bool)for v in '12']
    return [np.ones(len(ids),bool),np.array([audit[k]['keep']and (kind!='OT'or audit[k].get('translation')!='failed_first_generation')for k in ids],bool)]
def group(tab,exp,m,metric,ids,kind,arms,a,b,invalid,dep='',present=None):
    x,y=masks(ids,kind,dep)
    c=x&y
    sets=[('v1',x,a,0),('common_v1',c,a,0),('common_v2',c,b,1),('v2',y,b,1),('change',c,b-a,-1)]
    weight='item'if kind in ('expa','stem')else 'pair'
    for name,mask,values,j in sets:
        if j>=0 and present is not None:assert present[mask,j].all()
        check(tab,exp,m,metric,name,np.asarray(ids)[mask].tolist(),kind,arms,values[mask],None if j<0 else invalid[j][mask],weight,diff=j<0)
def unchanged(tab,exp,m,ids,kind,arms,decisions,which=('generation','first')):
    for n,metric in enumerate(which):
        label=np.array(decisions,dtype=object)[:,:,n]
        bad=np.equal(label,None)
        group(tab,exp,m,metric,ids,kind,arms,matrix(ids,label,1),matrix(ids,label,2),(bad,bad))
def automatic():
    records=defaultdict(dict)
    for m,k,g,a,b in read('automatic'):
        assert k not in records[m] and g==audit[k]['gold1']
        records[m][k]=[a,b]
    assert set(records)==set(M)
    for m,db in records.items():
        assert len(db)==13176
        ids=[k for k in db if db[k][0]is not None]
        assert len(ids)==(11676 if m=='internvl35_8b'else 13176)
        unchanged('auto','auto_REL',m,ids,'auto',['O','V1'],[db[k] for k in ids])
    sets={}
    for m,split,*z in read('controls'):
        if len(z)==1:
            assert (m,split)not in sets
            sets[m,split]=(z[0],{})
        else:
            arms,db=sets[m,split];k,g,w=z
            assert k not in db and g==audit[k]['gold1']
            db[k]=w
    assert len(sets)==4
    for (m,split),(arms,db)in sets.items():
        assert len(db)==(4740 if split=='development'else 6200)
        unchanged('controls_auto','phaseB_'+('dev'if split=='development'else 'follow'),m,list(db),'phase',arms,list(db.values()))
def hit(pt,sz,r):
    if pt is None:return 0
    x,y=pt;w,h=sz;l,t,u,v=r
    return int(l*1000<=x*w<=u*1000 and t*1000<=y*h<=v*1000)
def links():
    data=json.loads(gzip.decompress((P/'links.json.gz').read_bytes()))
    ids=[x[0] for x in data['ground']]
    pairs=[x[0]for x in data['scope']]
    assert len(ids)==1896 and len(pairs)==4740
    for m in lead:
        unchanged('linked','auto_scope',m,pairs,'scope','original proposed options_only stem_options'.split(),[x[3][m]for x in data['scope']])
        vals=[[],[]];bad=[]
        for k,g,sz,box,z in data['ground']:
            pts,labels=z[m]
            assert g==audit[k]['gold1']
            for vec,gold in zip(vals,[g,audit[k]['gold2']],strict=True):
                vec.append([hit(p,sz,box)for p in pts]+[int(s==gold)for s in labels])
            bad.append([a is None for a in pts+labels])
        group('linked','ground_link',m,'point+generation',ids,'ground','O R V1 Inline mcq_O mcq_V1'.split(),
              *map(np.asarray,vals),[np.asarray(bad)]*2)
    pts=list(read('points'))
    loc=np.array([[hit(p,sz,b)for p in x]for k,sz,b,x in pts])
    bad=np.array([[p is None for p in x]for k,sz,b,x in pts])
    # The earlier short grounding task used a paired percentile bootstrap, irrespective of ORCF names.
    group('linked','ground_orcf',lead[0],'point',[x[0]for x in pts],'points',list('ORCF'),loc,loc,(bad,bad))
arms_by={'rel':list('ORCF'),'stem':['O','R_stem','R_opts','R'],'expa':list('OTR'),'OT':list('OT'),
         'follow':list('OTR'),'retry':['O','T','R','T_retry'],'joined':['O_rel','O_OT','R','T']}
def legacy(m):
    hist=defaultdict(dict)
    for t,k,y,z in read(m+'_archive'):
        assert k not in hist[t]and len(y)==len(z)==len(arms_by[t])
        hist[t][k]=[y,z]
    tab='history'
    suffix='_frja_only'if m=='internvl35_8b'else ''
    for kind,d in [('rel','dependent'),('rel','independent'),('stem',''),('expa',''),('OT',''),('joined','')]:
        if kind=='joined':
            db={k:[[hist['rel'][k][j][0],hist['OT'][k][j][0],hist['rel'][k][j][1],hist['OT'][k][j][1]]for j in range(2)]
                for k in hist['rel'].keys()&hist['OT'].keys() if audit[k]['primary1']}
            exp='joined_follow'+suffix
        else:
            db=hist[kind];exp='rel_'+d[0].upper()+suffix if d else kind
        ids=[k for k,ok in zip(db,masks(list(db),kind,d)[0],strict=True)if ok]
        for j,metric in enumerate(('generation','first_label')):
            seq=np.array([db[k][j]for k in ids],object)
            bad=np.equal(seq,None)
            if j and bad.all():continue
            for wt in (('pair','item')if kind=='joined'else (('item',)if kind in ('expa','stem')else ('pair',))):
                check(tab,exp,m,metric,'v1',ids,kind,arms_by[kind],matrix(ids,seq,1),bad,wt)
def parse(text):
    import re
    # Same conservative extraction grammar, including invalid empty generations.
    a=re.match(r'(?i)^(?:answer\s*[:：]\s*)?[\[(]?\s*([a-d])\s*[\])\.:：]?(?:\s|$)',text.strip())
    return a[1].upper()if a else None
def bridge(m,edition):
    exp='source_B200_'+edition
    stem=m+'_bridge'+edition
    name='bridge'+edition+'_'+m
    cond='O RR RT TR TT'.split()
    cases=list(read(stem))
    table={r['id']:r for r in cases}
    assert len(cases)==len(table)
    raw={}
    for key,k,arm,text,first,label,digest,origin,batch in read(stem+'_raw'):
        assert (key,k,arm)not in raw
        assert len(digest)==64 and parse(text)==label and first in 'ABCD'
        raw[key,k,arm]=(label,first)
    seen=set()
    if edition=='24':
        need={(k,g)for k,row in table.items()for g in row['v']}
        for k,g,idx in read(stem+'_backref'):
            need.remove((k,g))
            if g=='arch':vals=[(parse(a),b)for a,b in idx]
            else:
                vals=[raw[a,k,b]for a,b in idx]
                seen.update((a,k,b)for a,b in idx)
            assert [list(col)for col in zip(*vals)]==table[k]['v'][g]
        assert not need and seen==raw.keys()
    else:
        for (t,k,arm),out in raw.items():
            assert out==tuple(col[cond.index(arm)] for col in table[k]['v']['v23'if t=='b23'else t])
    ids=list(table)
    assert sum(r['primary1']for r in cases)==4174
    for r in cases:
        k=r['id']
        assert r['primary1']==audit[k]['primary1'] and r['gold1']==audit[k]['gold1']
        if edition=='24':
            assert all(r[z]==audit[k][z]for z in ('gold2','keep','primary2','dup1','dup2'))
    before=np.array([r['primary1']for r in cases])
    after=np.array([r['primary2']for r in cases])
    common=before&after
    assert (before|after).all()
    for j,metric in enumerate(('generation','first_label')):
        groups=['arch','slot','linux','post','post']
        labels=[];scores=[];has=[]
        for z,g in enumerate(groups):
            truth=np.array([r['gold2'if z==4 else 'gold1']for r in cases])
            w=np.array([r['v'][g][j]if g in r['v'] else [None]*len(cond)for r in cases],object)
            labels.append(w)
            scores.append((w==truth[:,None]).astype(int))
            has.append(np.array([g in r['v']for r in cases]))
        for w in ('pair','item'):
            for sample,pos,use in [('v1',0,before),('common_v1',0,common),('common_v2',4,common),('v2',4,after),
                           ('same_slots_before',1,common),('linux_before',2,common&has[2]),('names_before_rekey',3,common)]:
                assert has[pos][use].all()
                check(name,exp,m,metric,sample,np.asarray(ids)[use].tolist(),'bridge',cond,scores[pos][use],
                      np.equal(labels[pos][use],None),w)
            for sample,s,t in [('batch_only',0,1),('backend_only',1,2),('correct_names',2,3),('rekey_only',3,4),('change',0,4)]:
                use=common&has[s]&has[t]
                check(name,exp,m,metric,sample,np.asarray(ids)[use].tolist(),'bridge',cond,(scores[t]-scores[s])[use],weight=w,diff=True)
def verify_frozen(m,slot,answers):
    # This audit includes every originally eligible direction, even those
    # subsequently removed. No individual arm may have its own denominator.
    earlier={k:(eligible,primary,keep,gold)for k,eligible,primary,keep,gold in read('initial_filter')}
    assert len(earlier)==13143 and set(earlier)==set(slot['rel'])
    for tag,kind in [('rel_D','rel'),('rel_I','rel'),('expa','expa'),('follow','follow'),('stem','stem')]:
        keys=[k for k in slot[kind] if kind!='rel'or audit[k]['dep'][0].upper()==tag[-1]]
        first,_=masks(keys,kind,audit[keys[0]]['dep'] if kind=='rel'else '')
        valid=np.asarray(keys)[first].tolist()
        cond={'rel':0,'expa':1,'follow':1,'stem':2}[kind]
        for frame in ('frame1','frame23'):
            ids=valid if frame=='frame1'else [k for k in valid if earlier[k][cond]]
            gold=np.asarray([audit[k]['gold1'] if frame=='frame1' else earlier[k][-1]for k in ids])
            score={}
            for sample,i in [('old_inputs',0),('final_inputs',1),('version23_inputs',2),('linux_inputs',4)]:
                cols=np.asarray([slot[kind][k][i] for k in ids])
                assert cols.min()>=0 and cols.max()<len(answers)-1
                gen=answers[cols,0]
                score[sample]=(gen==gold[:,None]).astype(int)
                check('frozen_'+m,frame+'_'+tag,m,'generation',sample,ids,kind,arms_by[kind],
                      score[sample],np.equal(gen,None),weight='item' if kind in ('stem','expa')else 'pair')
            for sample,a,b in [('backend_only','linux_inputs','old_inputs'),
                               ('controlled_input','final_inputs','linux_inputs'),
                               ('total_input_change','final_inputs','old_inputs')]:
                check('frozen_'+m,frame+'_'+tag,m,'generation',sample,ids,kind,arms_by[kind],
                      score[a]-score[b],weight='item' if kind in ('stem','expa')else 'pair',diff=True)

def panel(m,folder):
    four=m=='qwen25_vl_7b'
    slot=defaultdict(dict)
    if four:slot['rel']=dict(read('slots4'))
    else:
        for k,t,v,_ in read('slots',folder):
            assert k not in slot[t]
            slot[t][k]=v
    raw=[]
    for j,y,z,text,tok,g,b in read(m+'_panel'):
        assert j==len(raw) and parse(text)==y and z in 'ABCD'
        raw.append([y,z])
    assert sum(1 for _ in read('inputs4'if four else 'inputs',P if four else folder))==len(raw)
    labels=np.array(raw+[[None,None]],object)
    used=set()
    for kind,db in slot.items():
        ids=list(db)
        for v in db.values():
            for arr in v:
                for ix in arr:
                    if ix is not None:used.add(ix)
        vals=np.array([[[-1 if j is None else j for j in arr] for arr in vec[:2]]for vec in db.values()])
        assert vals.max()<len(raw)
        for d in (['dependent','independent']if kind=='rel'else ['']):
            exp='rel_'+d[0].upper()if d else 'OTR_retry'if kind=='retry'else kind
            for j,metric in enumerate(['generation','first_label']):
                x,y=labels[vals[:,0],j],labels[vals[:,1],j]
                group('panel_'+m,exp,m,metric,ids,kind,arms_by[kind],matrix(ids,x,1),matrix(ids,y,2),
                      (np.equal(x,None),np.equal(y,None)),d,vals>=0)
    if not four:
        for k,split,i,j in read("retry_slots",folder):used.update(u for u in (i,j) if u is not None)
        if folder==P:verify_frozen(m,slot,labels)
    assert used==set(range(len(raw))),(len(used),len(raw))
def supplement(tab,m):
    """Independently resolve all aliases, including the original, device replay and revised span."""
    stem=tab=='stem_supplement112'
    label='Qwen3_112' if stem else tab
    suite='supplement112' if stem else tab
    req=P.parent/'resume'/suite
    ls=[]
    for i,y,z,raw,*_ in read(label+'_panel'):
        assert len(ls)==i and y==parse(raw) and z in 'ABCD'
        ls.append((y,z))
    answers=np.array(ls,dtype=object)
    a112='O R_stem F_stem LaBSE Gemma_D Hybrid LaBSE_no_margin'.split()
    span='O GUI_EXACT oracle_span_selective T R F'.split()
    ts='O TS_SEL_GUI_AUTO TS_SEL_TXT_AUTO TS_SEL_GUI_ORACLE TS_SEL_TXT_ORACLE'.split()
    retired='O T_MLX T_BF16 Current'.split()
    defs={'trials112':('stem112',a112),'TS_screen':('span_ts',ts),'retired_precision':('retired',retired)}
    by=defaultdict(dict)
    aliases={}
    index=json.loads((req/'files.json').read_text())['table']['aliases.jsonl']
    key=index['stored']
    assert len(key)==64 and all(c in '0123456789abcdef' for c in key)
    body=gzip.decompress((req/(key+'.gz')).read_bytes())
    assert hashlib.sha256(body).hexdigest()==key==index['content']
    for k,t,a,*values in map(json.loads,body.splitlines()):
        assert (k,t,a) not in aliases and k in audit
        aliases[k,t,a]=values
        assert a in defs.get(t,('span_exact',span))[1]
        assert len(values)==(2 if stem else 3)
        by[t].setdefault(k,{})[a]=values
        if t.startswith('GUI_EXACT_'):
            assert a not in by['exact'].setdefault(k,{})
            by['exact'][k][a]=values
    evidence=({(k,'trials112',a):v for k,pairs in read('slots112')for a,v in zip(a112,pairs,strict=True)}
        if stem else {(k,t,a):v for k,t,a,v in read('slot_'+tab)})
    assert evidence==aliases and len(aliases)==(3345*7 if stem else 15800 if m==M[0] else 2840)
    assert {i for row in aliases.values() for i in row}==set(range(len(ls)))
    if stem:
        edits=Counter(a for (_,_,a),(i,j)in aliases.items() if i!=j)
        assert edits=={'R_stem':168}and len(ls)==10741
    for t,g in by.items():
        kind,arms=defs.get(t,('span_exact',span))
        basic=kind in ('span_ts','span_exact')
        exp=tab if stem else 'diagnostic_'+t if basic else 'retired_710'
        if basic:
            assert all(set(arms)==set(g[k]) for k in g if audit[k]['split']=='dev')
        ids=sorted(k for k in g if not basic or (audit[k]['split']=='dev'and k!='rel::5/forest_9.jpg::zh::ru'))
        assert ids
        curr=[k for k in ids if audit[k]['keep']]
        if stem:assert (len(ids),len(curr))==(3345,2938)
        if kind=='retired':
            assert len(ids)==710 and sum(g[k]['T_BF16'][0]!=g[k]['T_MLX'][0] for k in ids)==233
        def cells(seq,j,version):
            return answers[[[g[k][a][version]for a in arms]for k in seq],j]
        for j,metric in enumerate(['generation','first_label']):
            def test(step,seq,arr,invalid=None):
                check(tab,exp,m,metric,step,seq,kind,arms,arr,invalid,diff=invalid is None)
            p=cells(ids,j,0)
            test('v1',ids,matrix(ids,p,1),np.equal(p,None))
            first,last=cells(curr,j,0),cells(curr,j,-1)
            x,y=matrix(curr,first,1),matrix(curr,last,2)
            test('common_v1',curr,x,np.equal(first,None))
            for sample in ('v2','common_v2'):test(sample,curr,y,np.equal(last,None))
            test('change',curr,y-x)
            if stem:
                test('prompt_change',curr,matrix(curr,last,1)-x)
            else:
                keyed=matrix(curr,first,2)
                replay=matrix(curr,cells(curr,j,1),2)
                test('key_only',curr,keyed-x)
                test('text_replay',curr,replay-keyed)
                test('span_only',curr,y-replay)
    assert sum(map(len,tables[tab].values()))==fixed[tab]
def main():
    args=argparse.ArgumentParser()
    args.add_argument('--partial',action='store_true',help='interim inclusion file with T pending')
    args.add_argument('--available',action='store_true',help='allow incomplete GPU experiments')
    args.add_argument('--only',choices=['static','bridge','panel','supplement'])
    args.add_argument('--model')
    args.add_argument('--write',action='store_true')
    cfg=args.parse_args()
    if not __debug__:raise SystemExit('Checks cannot run with -O')
    folder=(N/'work/v24/partial'if cfg.partial else P)
    audit.update({r['id']:r for r in read('inclusion',folder)})
    assert len(audit)==13176
    parts.update({k:tuple(k.rsplit('::',2))for k in audit})
    if cfg.only in ('static',None):
        automatic();links()
        for m in M:legacy(m)
        print('Stored decisions',dict(fixed),flush=True)
    if cfg.only in ('bridge',None):
        for m in lead:
            if cfg.model and m!=cfg.model:continue
            for e in ['23','24']:
                if cfg.available and not (D/('bridge'+e+'_'+m+'.csv.gz')).exists():continue
                bridge(m,e)
                print('Paired source',e,m,'OK',flush=True)
    if cfg.only in ('panel',None):
        for m in M+['qwen25_vl_7b']:
            if cfg.model and m!=cfg.model:continue
            if cfg.available and not (D/('panel_'+m+'.csv.gz')).exists():continue
            panel(m,folder)
            print('Paired panel',m,'OK',flush=True)
    if not cfg.partial and cfg.only in ('supplement',None):
        for tab,m in [('stem_supplement112',M[0]),('extra_'+M[0],M[0]),('extra_'+M[1],M[1])]:
            if cfg.model and m!=cfg.model:continue
            if cfg.available and not (D/(tab+'.csv.gz')).exists():continue
            supplement(tab,m)
            print('Historical supplement',tab,'OK',flush=True)
    assert fixed
    print('Verified',sum(fixed.values()),'estimates and intervals',dict(fixed))
    if cfg.write:
        assert not (cfg.partial or cfg.only or cfg.model or cfg.available)
        with (D/'independent_check.csv').open('w',encoding='utf-8')as dest:
            w=csv.writer(dest,lineterminator='\n')
            w.writerow(['table','verified_estimates_and_intervals','sha256'])
            for t,n in sorted(fixed.items()):
                w.writerow([t,n,hashlib.sha256((D/(t+'.csv.gz')).read_bytes()).hexdigest()])
if __name__=='__main__':main()
