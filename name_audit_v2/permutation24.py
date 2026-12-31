"""Separate invertible choice-identity sensitivity, with all original QA fields left in place."""
from revise import *
from build import cross,stems
AB='ABCD'
def order(i,l):return PERM.get((i,l),AB)
def to_local(i,l,k):return order(i,l)[AB.index(k)] if k in list(AB) else None
def to_canonical(i,l,k):return AB[order(i,l).index(k)] if k in list(AB) else None
def transfer(i,a,b,k):return to_local(i,b,to_canonical(i,a,k))
def annotate():
    out=[]
    src={(v['i'],v['l']):v for v in objs(X/'keys.jsonl')}
    from decisions import RULES
    for (i,l),seq in sorted(PERM.items()):
        r=src[i,l]
        v=src[i,'en']
        consensus=corrected(i,'en',v['gold'])
        assert consensus==to_canonical(i,l,corrected(i,l,r['gold']))
        assert all(to_local(i,l,to_canonical(i,l,k))==k for k in AB)
        for a,sub in zip(AB,seq,strict=True):
            out.append(dict(i=i,parallel_id=r['id'],locale=l,canonical=a,source=sub,pivot=v['fields'][a],raw=r['fields'][sub],
                source_hash=r['key_sha'],screen_sha=r['sha'],evidence=RULES[i][2],version='2.4-choice',reviewer='Codex'))
    return out
def changed(r):
    _,q,g=keys(r['id'])
    return order(r['index'],q)!=order(r['index'],g)
def applies(r):
    _,q,g=keys(r['id'])
    i=r['index']
    return q!=g and ((i,q) in PERM or (i,g) in PERM)
def remap(m,i,q,g):
    assert pid(m)==INDEX[i]
    # Rename references on the name-provider side by semantic identity.
    z={}
    for f in F:
        guest=transfer(i,q,g,f) if f!=Q else Q
        raw=m['fields'][q][f]
        slots=m['spans'][q][f]
        refs=m['spans'][g][guest]
        assert len(slots)==len(refs)
        for v in sorted(slots,key=lambda v:-v['start']):
            r,=[t for t in refs if t['ref_id'].split(':')[1]==v['ref_id'].split(':')[1]]
            assert raw[v['start']:v['end']]==v['text']
            raw=raw[:v['start']]+r['text']+raw[v['end']:]
        z[f]=raw
    return z
def repair(r,m):
    i=r['index']
    p,q,g=keys(r['id'])
    assert applies(r) and not r['keep'] and pid(m)==p
    ans=[to_canonical(i,l,corrected(i,l,r['gold1']))for l in L]
    assert len(set(ans))==1
    z=dict(r['v2'],R=remap(m,i,q,g),C=remap(m,i,g,q))
    assert z['O']==r['v1']['O'] and z['F']==r['v1']['F'] and z.get('T')==r['v2'].get('T')
    assert z['R'][Q]==r['v2']['R'][Q] and z['C'][Q]==r['v2']['C'][Q]
    for a in 'RC':
        delta={f for f in AB if r['v2'][a][f]!=z[a][f]}
        assert delta=={f for f in AB if transfer(i,q,g,f)!=f}
    return z
def write(scope):
    from compile24 import maps
    m=maps()[-1]
    rows=[]
    for k,r in scope.items():
        if not applies(r):continue
        p,q,g=keys(k)
        i=r['index']
        z=repair(r,m[i])
        rev=scope['::'.join((p,g,q))]
        assert repair(rev,m[i])['C']==z['R']
        assert to_canonical(i,q,r['gold2'])==to_canonical(i,g,rev['gold2'])
        assert r['eligible1']
        rows.append(dict(pair_id=k,changes=changed(r),canonical_to_query=order(i,q),canonical_to_gui=order(i,g),
            canonical_gold=to_canonical(i,q,r['gold2']),query_gold=r['gold2'],gui_gold=rev['gold2'],
            R=sha(join(z['R'])),C=sha(join(z['C'])),status='sensitivity_only'))
    writecsv(OUT/'choice_repair.csv',sorted(rows,key=lambda a:a['pair_id']))
    writecsv(OUT/'choice_identity.csv',annotate())
    return rows
if __name__=='__main__':
    from compile24 import universe,output
    rows=write(universe(not (output()/'counts.json').exists()))
    print(now(),len(rows),sum(r['changes']for r in rows))
