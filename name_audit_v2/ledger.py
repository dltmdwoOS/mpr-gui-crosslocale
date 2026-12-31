"""Account for each theoretical cell. Link to the 366-item role ledger instead of copying source images."""
from base import *
from build import cross,stems, FIVE
from layout import invalid,pending,corrected,lock,INDEX
from decisions import RULES
from collections import Counter,defaultdict
from itertools import product
from contextlib import closing
import sqlite3,re,sys
def universe(folder='final'):
    rows={r['id']:r for r in objs(X/folder/'pairs.jsonl.gz')}
    source={(r['id'],r['l']):r for r in objs(X/'keys.jsonl')}
    maps=list(objs(X/'map1'))
    for i,p in enumerate(INDEX):
        for q,g in product(L,repeat=2):
            k='::'.join((p,q,g))
            if k in rows:
                assert rows[k]['index']==i
                continue
            assert 'ja' in (q,g) and maps[i]['excluded_locales']==['ja']
            a,b=source[p,q],source[p,g]
            assert a['gold']==b['gold']
            rows[k]=dict(id=k,index=i,category='outside',split='-',dep=maps[i]['text_dependency'],reason='JA lacks container mention, no source slot',
               keep=not invalid(i,q,g),pending=pending(i,q,g),eligible1=False,eligible2=False,diagonal=q==g,
               gold1=a['gold'],gold2=corrected(i,q,a['gold']),asset=b['asset'],sha=b['sha'],v1={},v2={})
    assert len(rows)==13176
    return rows
def machine():
    guesses={}
    with closing(sqlite3.connect((X/'triage.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        for n,a in db.execute('select n,answers from batches order by n'):
            for i,l,t,h in json.loads(a):
                assert (i,l) not in guesses
                m=re.match(r'^\s*([A-D])(?=[ :|.\n]|$)',t)
                guesses[i,l]=(m[1] if m else '?',sha(t),n)
    assert len(guesses)==2196
    return guesses
def issues():
    seen=defaultdict(list)
    for name in ['source_decisions','gold_overlay','screen_changes','layout_changes']:
        for i,r in enumerate(csvrows(N/(name+'.csv')),2):
            if name=='source_decisions' and INDEX.index(pid(r))==269:continue
            seen[pid(r),r['locale']].append((name,i,r))
    return seen
def build():
    lock()
    entries=list(objs(N/'items.jsonl'))
    maps=list(objs(X/'map1'))
    raw=list(objs(X/'keys.jsonl'))
    gold={(r['i'],r['l']):r['gold'] for r in raw}
    test=machine()
    lookup=issues()
    out=[]
    pend=[]
    quality=[]
    for r in raw:
        i,l,p=r['i'],r['l'],r['id']
        key=corrected(i,l,r['gold'])
        v,hh,n=test[i,l]
        a=entries[i]['locales'][l]
        assert (r['key_sha'],r['sha'])==(a['source'],a['image'])
        status='exclude' if invalid(i,l,l) else 'unresolved' if pending(i,l,l) else 'rekey' if key!=r['gold'] else 'no_confirmed_conflict'
        quality.append(dict(parallel_id=p,locale=l,source=a['source'],screen=r['sha'],contact=a['codex_layout'],anchor_crop=a['crop'],
           review=status,old=r['gold'],overlay=key,machine_flag='unclear' if v=='?' else 'check' if v!=key else 'compatible',
           machine_batch=n,response_digest=hh))
        def flag(f,reason,level='manual_resolution',request='inspect original text and full screen in locale'):
            pend.append(dict(parallel_id=p,locale=l,fields=f,kind=level,review_reason=reason,needed=request,
                source_hash=a['source'],screen_sha=r['sha'],source_action=status))
        for name,j,row in lookup[p,l]:
            if row.get('decision')=='unresolved' and status!='exclude':flag(row['fields'],row['reason'])
        if not maps[i]['spans'][l]:
            flag('Q','JA lacks the second mention','mapping_missing','parallel QA containing the missing referent or separate protocol')
        if v!=key and status=='no_confirmed_conflict':
            flag('QABCD','Auxiliary local check did not identify a unique matching answer. Not an exclusion.','machine_only')
        if a.get('box_risk'):flag('bbox',a['box_risk'],'excluded','new validated anchor box and equivalent source QA')
        for f,d in a['checks'].items():
            if 'residual_quote' in d['flags'] and not d['spans']:
                flag(f,'Quoted residue in zero-span field, localized description or label','text_ambiguity')
    writecsv(N/'review_pending.csv',pend)
    writecsv(N/'screen_status.csv',quality)
    pat=defaultdict(list)
    for j,r in enumerate(objs(N/'patches.jsonl'),1):pat[pid(r),r['locale']].append((j,r['field']))
    counts=Counter()
    for k,r in sorted(universe().items()):
        p,q,g=keys(k)
        i=r['index']
        prior=r['v1']
        after=r['v2']
        tags=sorted(set((q,g)))
        issue=[name+'.csv#'+str(j) for l in tags for name,j,v in lookup[p,l]]
        pp=[(j,f) for l in tags for j,f in pat[p,l]]
        diff={a:[f for f in F if not after[a] or prior[a][f]!=after[a][f]]for a in prior if prior[a]!=after[a]}
        notes=dict(pair_id=k,i=i,category=r['category'],split=r['split'],group=r['dep'],selection=entries[i]['selection'],
             before='missing' if not prior else 'diagonal' if q==g else 'eligible' if r['eligible1'] else 'v1_filter',
             cause=r['reason'],after='eligible' if r['eligible2'] else 'outside',
             issue_rows=issue,patch_rows=[j for j,f in pp],diff=diff,
             fields={f:'patch' if f in [x[1] for x in pp] else 'no_map' if not prior else
                     'role_join' if entries[i]['fields'][f]['roles'] else 'context' for f in F},
             review='items.jsonl#'+str(i+1),pending=r['pending'],qa_keep=r['keep'],answer=[r['gold1'],r['gold2']],
             otr=[r.get('primary1'),r.get('primary2')],translation=r.get('translation'))
        assert pid(entries[i])==p and all(x in 'RCT' for x in diff)
        if r['split']=='follow':
            assert prior and all(join(x) for x in cross(prior).values())
            notes['five']=[a for a in FIVE if cross(prior)[a]!=cross(after)[a]]
        elif r['split']=='dev':
            notes['scope']=[a for a in stems(prior) if stems(prior)[a]!=stems(after)[a]]
        out.append(notes)
        counts[notes['before']]+=1
        counts[r['category']]+=1
    assert (counts['seed100'],counts['extra212'],counts['missing'],counts['eligible'],counts['v1_filter'])==(100,212,33,10714,236)
    writejsonl(N/'audit.jsonl',out)
    print(counts,Counter(p['kind'] for p in pend),Counter(q['review'] for q in quality))
if __name__=='__main__':build()
