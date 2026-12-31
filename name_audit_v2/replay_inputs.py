"""Independent, offline Python 3.11+ check of patch application, eligibility and model inputs.

Does not import any of the original experiment, auditor, GPU or result modules.
An optional --emit writes the newly assembled questions, never solver labels or media.
"""
from pathlib import Path
import sys,hashlib,json,gzip,csv,itertools,copy,re,unicodedata
from collections import defaultdict,Counter
N=Path(__file__).resolve().parent
OUT=N/'reviewed'
FINAL=OUT/'primary'
PARTIAL=N/'work/v24/partial'
PROOF=OUT/'predictions'
Q='question_stem'
F=[Q,'A','B','C','D']
LANGS=('en','zh','ru','th','fr','ja')
def pack(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def sha(x):return hashlib.sha256(x.encode()if type(x)is str else x).hexdigest()
def filehash(path):
    with path.open('rb')as h:return hashlib.file_digest(h,'sha256').hexdigest()
def contents(path):
    with (gzip.open(path,'rt',encoding='utf-8')if path.suffix=='.gz'else path.open(encoding='utf-8'))as f:
        for l in f:yield json.loads(l)
def rows(path):
    with path.open(encoding='utf-8-sig',newline='')as stream:yield from csv.DictReader(stream)
def read(path):return json.loads(path.read_bytes())
def apply(base,edits,images,inverse=False):
    res=copy.deepcopy(base)
    index={r['parallel_id']:r for r in res}
    for e in (reversed(edits)if inverse else edits):
        p,l,f,i=(e[k]for k in ['parallel_id','locale','field','occurrence'])
        src=index[p]['fields'][l][f]
        assert sha(src)==e['source_hash']and src==e['evidence']['local']
        assert e['evidence']['screen_sha']==images[p,l]
        a,b=e['old_span'],e['new_span']
        if inverse:a,b=b,a
        slots=index[p]['spans'][l][f]
        if a is None:assert i==len(slots)
        else:assert slots[i]==a
        if b is None:
            assert i==len(slots)-1
            del slots[i]
        else:
            assert 0<=b['start']<b['end']<=len(src)
            assert src[b['start']:b['end']]==b['text']
            if i==len(slots):slots.append(b)
            else:slots[i]=b
    return res
def list_parse(s,n,retry=False):
    a=s.find('[');b=s.rfind(']')
    if a<0 or b<a:return None
    try:v=json.loads(s[a:b+1])
    except ValueError:v=None
    if isinstance(v,list) and len(v)==n and all(isinstance(t,str)for t in v):return [x.strip()for x in v]
    if retry and '["'in s and '"]'in s:return [s.split('["',1)[-1].rsplit('"]',1)[0].strip()or None]
    return None
def translated(d):
    first={};fresh={};extra={};single={};tot=Counter()
    for cat,k,text,raw,out,digest,run in contents(d/'translations.jsonl.gz'):
        v=list_parse(raw,len(text),cat in ['fallback','retry'])
        assert v==out or not v and out==[None],(k,cat)
        if cat=='original':m=first;j=k
        elif cat=='Linux':m=fresh;j=k,tuple(text)
        else:
            assert len(text)==1
            m=extra if cat=='retry'else single
            j=k,text[0]
        assert j not in m
        m[j]=(text,v)
        tot[cat]+=1
    assert len(first)==10680 and sum(v is None for t,v in first.values())==1
    first={k:dict(zip(t,v if v is not None else [single[k,n][1][0]for n in t],strict=True))for k,(t,v)in first.items()}
    return first,{j:v for j,(_,v)in fresh.items()},{j:v[0]if v else None for j,(_,v)in extra.items()},tot
def retried(k,d,extra,partial=False):
    if d is None:return None
    _,q,g=k.rsplit('::',2)
    allowed={'en':{'LATIN'},'fr':{'LATIN'},'th':{'THAI'},'zh':{'CJK'},'ja':{'CJK','HIRAGANA','KATAKANA'},'ru':{'CYRILLIC'}}
    types=set.union(*allowed.values())
    if {q,g}<=set(LANGS[:4]):types-={'HIRAGANA','KATAKANA'}
    z=d.copy()
    for s,t in d.items():
        if t!=s or sum(c.isalpha()for c in t)<3:continue
        names=[unicodedata.name(c,'') for c in t if c.isalpha()]
        scripts=Counter('CJK'if 'CJK'in n else n.split(' ')[0]for n in names if any(n.startswith(x)or x=='CJK'and 'CJK'in n for x in types))
        if scripts and scripts.most_common(1)[0][0]not in allowed[g]:
            if (k,s)not in extra:
                assert partial,(k,s)
                continue
            if extra[k,s]is not None:z[s]=extra[k,s]
    n=Counter(z.values())
    return {s:t if n[t]==1 else d[s]for s,t in z.items()}
def names(m,q):
    return list(dict.fromkeys(t['text']for f in F for t in m['spans'][q][f]))
def substitute(m,q,g,trans=None,perm=None):
    """String interval stream, independently of the compiler's backward splice."""
    values={}
    for f in F:
        dst=f
        if perm and f!=Q:dst=perm[g][perm[q].index(f)]
        v=m['fields'][q][f]
        refs={r['ref_id'].split(':')[-1]:r['text'] for r in m['spans'][g][dst]}
        ss=m['spans'][q][f]
        assert len(refs)==len(ss)
        pieces=[];i=0
        used=set()
        for s in sorted(ss,key=lambda x:x['start']):
            j,h=s['start'],s['end'];name=s['text']
            role=s['ref_id'].split(':')[-1]
            assert i<=j<h and v[j:h]==name and role not in used
            used.add(role)
            pieces.extend([v[i:j],refs[role] if trans is None else trans[name]])
            i=h
        assert used==set(refs)
        values[f]=''.join([*pieces,v[i:]])
    return values
def combine(w):
    return ' '.join([w[Q]]+[c+': '+w[c]for c in F[1:]])
def duplicate(w):
    return bool(w) and len(set(w[c] for c in F[1:]))<4
def four(m,q,g,tr=None,perm=None):
    d={'O':m['fields'][q],'F':m['fields'][g],'R':substitute(m,q,g,perm=perm),'C':substitute(m,g,q,perm=perm)}
    d.update(R_stem=dict(d['O'],question_stem=d['R'][Q]),R_opts=dict(d['R'],question_stem=d['O'][Q]))
    d['T']=None if tr is None else substitute(m,q,q,tr)
    return d
def proof(d,folder,emit=None,collect=None):
    meta=read(d/'source_bundle.json')
    assert meta['partial']==(d==PARTIAL)
    assert meta['version']==filehash(N/'review_v2_4_1.lock.json')
    for t,h in meta['files'].items():assert filehash(d/(t+'.jsonl.gz'))==h,t
    raw=gzip.decompress((d/'original_mapping.jsonl.gz').read_bytes())
    assert sha(raw)==meta['mapping_sha']=='caffd602e362f349121e5e21e9cc72282624752a9ccba5a48c08d90fcc2a02ad'
    base=list(map(json.loads,raw.splitlines()))
    audit={r['pair_id']:r for r in contents(folder/'audit.jsonl')}
    u={r['id']:r for r in contents(d/'inclusion.jsonl.gz')}
    assert {f"{r['parallel_id']}::{s}::{t}" for r in base for s,t in itertools.product(LANGS,repeat=2)}==audit.keys()==u.keys()
    qa={(r['parallel_id'],r['locale']):r for r in rows(OUT/'source_checks.csv')}
    imgs={k:r['screen_hash']for k,r in qa.items()}
    assert len(base)==366 and len(qa)==2196
    edits=list(contents(FINAL/'patches.jsonl'))
    assert len(edits)==213
    final=apply(base,edits,imgs)
    assert apply(final,edits,imgs,True)==base
    try:apply(final,edits,imgs)
    except AssertionError:pass
    else:raise AssertionError('double application was accepted')
    layers=[base,final,apply(base,edits[:72],imgs),apply(base,edits[:99],imgs)]
    for layer,name in zip(layers,['original','final','2.3','boundary'],strict=True):
        assert sha(pack(layer))==meta['compiled_sha'][name]
    original,fresh,extra,count=translated(d)
    assert count==meta['input_groups']
    supplied=list(contents(d/'inputs.jsonl.gz'))
    assert len(supplied)==len({x[0]for x in supplied})
    used=set()
    slots={}
    for k,t,x,_ in contents(d/'slots.jsonl.gz'):
        assert (k,t)not in slots and len(x)==6
        slots[k,t]=x
    retry={k:(s,b,c)for k,s,b,c in contents(d/'retry_slots.jsonl.gz')}
    assert len(retry)==5004
    def check(j,v,h):
        if j is None:
            assert not v
            return
        assert v,(k,t,j)
        s=combine(v)
        assert supplied[j]==[sha(pack([h,s])),h,sha(s)],(k,t,j)
        if collect is not None:
            assert collect.setdefault(j,(h,s))==(h,s)
        used.add(j)
    counts=Counter()
    idx={m['parallel_id']:i for i,m in enumerate(base)}
    for k,r in u.items():
        p,q,g=k.rsplit('::',2)
        i=idx[p]
        a=audit[k]
        m=base[i]
        im=imgs[p,g]
        assert i==a['i']==r['index'] and im==a['image_sha']==r['sha']
        assert qa[p,q]['original']==r['gold1']==qa[p,g]['original']
        assert qa[p,q]['review_key']==r['gold2']
        keep='exclude'not in (qa[p,q]['status'],qa[p,g]['status']) and qa[p,q]['review_key']==qa[p,g]['review_key']
        assert keep==r['keep']==a['keep'],k
        if g in m['excluded_locales'] or q in m['excluded_locales']:
            counts['missing']+=1
            assert a['status_v1']=='missing' and not r['eligible1']
            continue
        issues=(m.get('source_issue'),meta['extensions'].get(p))
        reason=next((x['reason'] for x in issues if x and q!=g and {q,g}.intersection(x['languages'])),'')
        assert reason==r['reason'],(k,reason,r['reason'])
        allowed=q!=g and not reason
        assert allowed==r['eligible1'] and (allowed and keep)==r['eligible2'],k
        counts['old_eligible']+=allowed
        counts['new_eligible']+=allowed and keep
        counts['real']+=1
        tr=r['split']!='-'
        def translated_row(z,force=False):
            if not tr:return None
            inp=names(z,q)
            if not force and inp==names(m,q):
                answer=original.get(k,{})
                assert set(inp)==set(answer)
                return answer
            if (k,tuple(inp)) not in fresh:
                assert meta['partial']
                return None
            out=fresh[k,tuple(inp)]
            return None if out is None else dict(zip(inp,out,strict=True))
        mt=[translated_row(row[i])for row in layers]
        seq=[four(row[i],q,g,t)for row,t in zip(layers,mt,strict=True)]
        old,new=seq[:2]
        if tr:
            ok=r['split']=='dev' or allowed and r['dep']=='dependent'
            for ver,entry in [('1',old),('2',new)]:
                dup=[arm for arm in 'ORT'if duplicate(entry[arm])]
                assert dup==r['dup'+ver]
                inc=ok and bool(entry['T'])and ('T'not in dup or 'O'in dup)
                if ver=='2':inc=inc and keep
                assert r['primary'+ver]==inc
                counts[r['split']+ver]+=inc
            linux=translated_row(m,True) if names(m,q)!=names(final[i],q)else None
            linux_t=substitute(m,q,q,linux) if linux is not None else old['T']
        else:linux_t=None
        perms={l:qa[p,l]['canonical_to_local']or 'ABCD'for l in [q,g]}
        logical=final[i]
        choice=four(logical,q,g,mt[1],perms) if q!=g and 'optional_identity'in a else new
        seq+=[dict(old,T=linux_t),choice]
        delta={arm:[f for f in F if not new[arm] or new[arm][f]!=old[arm][f]] for arm in 'ORCF'+('T'if tr else '') if old[arm]!=new[arm]}
        assert delta==a['changes'] and 'O' not in delta and 'F'not in delta
        counts.update(list(delta))
        studies={'rel':['O','R','C','F']}
        if r['split']=='dev':studies.update(expa=['O','T','R'],stem=['O','R_stem','R_opts','R'],retry=['O','T','R','T_retry'])
        if r['split']=='follow':studies.update(OT=['O','T'],follow=['O','T','R'])
        if k in retry:
            tag,b,c=retry[k]
            for j,v in [(0,b),(1,c)]:
                results=retried(k,mt[j],extra,meta['partial'] and j==1)
                text=substitute(layers[j][i],q,q,results) if results is not None else None
                seq[j]['T_retry']=text
                check(v,text,im)
            seq[5]=dict(seq[5],T_retry=new['T_retry'])
        for t,arms in studies.items():
            order=slots.pop((k,t))
            for j,v in enumerate(order):
                for arm,n in zip(arms,v,strict=True):check(n,seq[j].get(arm),im)
        if emit:
            rec={'key':k,'sha':im,'old':{c:old[c]for c in ['O','R','C','F','T']},'new':{c:new[c]for c in ['O','R','C','F','T','R_stem','R_opts']},
               'keep':keep,'key_v1':r['gold1'],'key_v2':r['gold2'],'change':delta}
            if tr:
                rec['new']['RT']=dict(new['T'],question_stem=new['R'][Q]) if new['T'] else None
                rec['new']['TR']=dict(new['R'],question_stem=new['T'][Q]) if new['T'] else None
            emit.write(pack(rec)+'\n')
    assert not slots and len(used)==len(supplied),(len(slots),len(used),len(supplied))
    assert [counts[f]for f in ('missing','real','old_eligible','new_eligible','dev1','follow1','R','C')]==[33,13143,10714,9566,4736,4174,938,938]
    print('Reconstructed',len(used),'distinct media + MCQ slots. Counts',dict(counts))
def main():
    if not __debug__:raise SystemExit('Checks require ordinary Python without -O')
    part='--partial'in sys.argv
    d=PARTIAL if part else PROOF
    a=PARTIAL if part else FINAL
    if '--emit'in sys.argv:
        assert not part
        path=N/'work'/'replayed_questions.jsonl.gz'
        path.parent.mkdir(exist_ok=True)
        with gzip.open(path,'xt',encoding='utf-8')as f:proof(d,a,f)
    else:proof(d,a)
if __name__=='__main__':main()
