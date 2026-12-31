"""Role preserving overlay. Source sentences and old IDs must match even if rows are reordered."""
from base import *
from collections import Counter
import sys,copy,unicodedata,re,importlib
def historical():
    folder=X/'pinned'
    folder.mkdir(exist_ok=True)
    for fn in ('generate_variants.py','frja_alignment.json','frja_wrap_rules.py','generate_independent.py'):
        (folder/fn).write_bytes(archive('followup_rel_6lang/'+fn))
    sys.path.insert(0,str(folder))
    import generate_variants as gen
    text=(folder/'generate_independent.py').read_text().split('def enrich(')[0]
    code=re.sub('^from prepare import .*','',text,flags=re.M)
    ns={}
    exec(compile(code,'pinned/generate_independent.py','exec'),ns)
    return gen,ns['extract']
def check_generator(maps):
    gen,ind=historical()
    index=read(N/'source_index.json')
    assert len(index)==len(set(index))==len(maps)==366
    old4={pid(r):r for r in objs(ROOT/'followup_rel_4lang/data/rel_all_366/reference_mappings.jsonl')}
    assert set(index)==set(old4)==set(map(pid,maps))
    for m in maps:
        j=index.index(pid(m))
        assert (j<302)==(m['text_dependency']=='dependent')
        v=(gen.select_spans(j,m['fields']) if j<302 else ind(j-302,m['fields']))
        assert v==(m['spans'],m['methods'],m['excluded_locales']),j
        for l in old4[pid(m)]['spans']:
            for attr in ['fields','spans']:
                assert old4[pid(m)][attr][l]==m[attr][l],(j,l,attr)
    return gen
def latin(ch):return ch.isalpha() and 'LATIN' in unicodedata.name(ch,'')
def boundary(text,s):
    """The final apostrophe must close the opening quote, skipping internal Latin apostrophes."""
    b=s['end']
    if b+1>=len(text) or text[b] not in "'’" or not latin(text[b-1]) or not latin(text[b+1]):return b
    assert s['start']>0 and text[s['start']-1]=="'"
    for j in range(b+2,len(text)):
        if text[j]=="'" and (j+1==len(text) or not (latin(text[j-1]) and latin(text[j+1]))):return j
    raise ValueError('No closing quote')
# semantic roles are in pivot order. The permutation maps each LOCAL occurrence to that role.
ORDER={
 '1/booking_5.jpg':('Free cancellation tab','Sort control','Filter control'),
 '1/podcast_1.jpg':('Edit action','Saved section'),
 '1/podcast_5.jpg':('Downloaded option','Library title'),
 '5/file_3.jpg':('Upgrade action','Storage Details section'),
 '3/settings_8.jpg':('Region','Languages & input'),
 '2/weather_2.png':('Rainbow anchor','Other Conditions container'),
 '2/calendar_4.png':('Ends anchor','Edit Event dialog'),
 '6/safari_3.jpg':('Private group','175 Tabs group'),
 '6/record_1.jpg':('Cancel','New Folder modal'),
 '6/wallet_7.jpg':('Learn More link','No Preauthorized Payments text'),
 '5/record_7.jpg':('Standard recording 1 play action','All recordings title'),
 '3/clock_6.jpg':('OK action','Cancel anchor'),
 '6/message_1.jpg':('Recently Deleted','Unread Messages')}
ROLES={('rel::'+k,'ja',Q):((1,2,0) if len(v)==3 else (1,0),v) for k,v in ORDER.items()}
for l in ('ja','zh'):
    ROLES['rel::5/file_7.jpg',l,'A']=((1,0),('Go button','WeChat Cleaner feature'))
    ROLES['rel::5/file_3.jpg',l,'B']=((1,0),('cloud full warning','cloud storage section'))
ROLES['rel::1/booking_4.jpg','ja','D']=((1,0),('fragment','whole header'))
def propose(maps):
    images=pics()
    for m in maps:
        p=pid(m)
        for l in L:
            if not m['spans'][l]:continue
            for f in F:
                v=m['fields'][l][f]
                ss=m['spans'][l][f]
                roles=ROLES.get((p,l,f))
                if roles:assert len(ss)==len(roles[0]) and m['methods'][f]=='parallel_quoted_references'
                for n,s in enumerate(ss):
                    new=copy.deepcopy(s)
                    finish=boundary(v,s)
                    if roles:
                        assert s['ref_id']==f+':'+str(n)
                        new['ref_id']=f+':'+str(roles[0][n])
                        reason='grammatical role vs surface order'
                        semantic=roles[1][roles[0][n]]
                    elif finish!=s['end']:
                        assert l=='fr'
                        new.update(end=finish,text=v[s['start']:finish])
                        reason='ASCII quote lookahead cut a Latin word before accented vowel'
                        semantic=m['spans']['en'][f][n]['text']
                    else:continue
                    yield dict(parallel_id=p,locale=l,field=f,occurrence=n,semantic_role=semantic,
                        old_span=s,new_span=new,old_ref_id=s['ref_id'],new_ref_id=new['ref_id'],
                        source_hash=sha(v),rationale=reason,evidence=dict(local=v,pivot=m['fields']['en'][f],
                        screen_sha=images[p,l]['sha'],generator=m['methods'][f]),reviewer='Codex-text+layout',version='2.0')
def apply(maps,patches,undo=False):
    out=copy.deepcopy(maps)
    lookup={pid(r):r for r in out}
    seen=set()
    for op in patches:
        name,l,f,n=[op[k] for k in ('parallel_id','locale','field','occurrence')]
        assert (name,l,f,n) not in seen
        seen.add((name,l,f,n))
        m=lookup[name]
        v=m['fields'][l][f]
        assert sha(v)==op['source_hash'] and v==op['evidence']['local']
        was,new=op['old_span'],op['new_span']
        if undo:was,new=new,was
        assert m['spans'][l][f][n]==was
        assert v[new['start']:new['end']]==new['text']
        m['spans'][l][f][n]=copy.deepcopy(new)
    return out
def render(m,ctx,names=None,tr=None):
    """Replace exactly one pass over source offsets. Translation follows the SOURCE surface."""
    result={}
    for f in F:
        refs=m['spans'][ctx][f]
        vals={s['ref_id']:s['text'] for s in m['spans'][names or ctx][f]}
        assert set(vals)=={s['ref_id'] for s in refs} and len(vals)==len(refs)
        raw=m['fields'][ctx][f]
        out=[]
        cur=0
        for s in sorted(refs,key=lambda z:z['start']):
            a,b=s['start'],s['end']
            assert cur<=a<b and raw[a:b]==s['text']
            val=tr[s['text']] if tr is not None else vals[s['ref_id']]
            out.extend([raw[cur:a],val])
            cur=b
        result[f]=''.join(out)+raw[cur:]
    return result
def baseline():
    maps=origin()
    gen=check_generator(maps)
    patches=list(propose(maps))
    assert len(patches)==42,len(patches)
    from wrappers import proposals
    patches.extend(proposals(maps))
    after=apply(maps,patches)
    assert apply(after,patches,True)==maps
    assert [pid(m) for m in maps]==read(N/'source_index.json')
    writejsonl(N/'patches.jsonl',patches)
    writejsonl(X/'mappings_v2.jsonl',after)
    print(Counter((x['locale'],x['field']) for x in patches))
if __name__=='__main__':baseline()
