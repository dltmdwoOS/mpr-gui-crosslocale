"""Screen for terminology omitted in one sibling question using only original fields.
No model responses, key, or method success are read.
"""
from revise import *
from collections import defaultdict
import re,unicodedata
def norm(t):return ' '.join(unicodedata.normalize('NFKC',t).casefold().split())
def plain(m,f,l):
    s=m['fields'][l][f]
    for v in sorted((m['spans'][l]or {}).get(f,[]),key=lambda z:-z['start']):
        s=s[:v['start']]+'∎'+s[v['end']:]
    return s
def scan(path,output):
    v=list(objs(path))
    bank=defaultdict(dict)
    for i,m in enumerate(v):
        for f in F:
            for s in m['spans']['en'][f]:
                k=(i,s['ref_id'])
                for l in L:
                    if not m['spans'][l]:continue
                    match,=[u for u in m['spans'][l][f] if u['ref_id']==k[1]]
                    bank[k][l]=norm(match['text'])
    idx={l:defaultdict(set)for l in L}
    for k,d in bank.items():
        for l,t in d.items():idx[l][t].add(k)
    hits=[]
    for i,m in enumerate(v):
        for f in F:
            candidates=defaultdict(set)
            for l in L:
                a=norm(plain(m,f,l))
                if not a:continue
                for text,links in idx[l].items():
                    if text not in a:continue
                    if l in ('en','ru','fr') and not re.search(r'(?<!\w)'+re.escape(text)+r'(?!\w)',a):continue
                    if len(text)==1 and (l not in ('zh','ja')and text!=a):continue
                    for k in links:candidates[k].add(l)
            if not candidates:continue
            prior=pid(m).split('/')[-1].rsplit('_',1)[0].casefold()
            seen=set()
            for k,d in sorted(candidates.items(),key=lambda a:-len(a[1])):
                n,t=k
                x=bank[k]['en']
                source=pid(v[n]).split('/')[-1].rsplit('_',1)[0].casefold()
                if x in seen:continue
                if len(d)<3 and not (len(x)>3 and 'en'in d and (n==i or source==prior)):continue
                seen.add(x)
                hits.append(dict(i=i,f=f,n=n,ref=t,match=len(d),langs=' '.join(sorted(d)),term=x,
                      src=plain(m,f,'en'),app=prior,other=source))
    writecsv(output,hits,keys='i f n ref match langs term src app other'.split())
    print(len(hits),Counter(r['match']for r in hits))
if __name__=='__main__':scan(Y/'mappings_v2.jsonl',Y/'omission_screen.csv')

def residual(maps):
    from historical import arc
    images=arc.js('data/rel/retrieval.json.gz')['images']
    photos=pics()
    info=[]
    for i,m in enumerate(maps):
        ocr={}
        for l in L:
            key=arc.hashed([photos[pid(m),l]['sha'],l])
            ocr[l]={norm(z).strip(':…')for z in images[key]}
        for f in F:
            hits={}
            for l in L:
                a=norm(plain(m,f,l))
                v=set()
                for z in ocr[l]:
                    if len(z)<2 or z not in a:continue
                    if re.search(r'(?<!\w)'+re.escape(z)+r'(?!\w)',a) or l in ['ja','zh','th']:v.add(z)
                if v:hits[l]='|'.join(sorted(v))
            if hits:
                info.append(dict(i=i,f=f,n=len(hits),raw=plain(m,f,'en'),**{l:hits.get(l,'')for l in L}))
    return info
if __name__=='__main__':writecsv(Y/'ocr_residual.csv',residual(list(objs(Y/'mappings_v2.jsonl'))))
