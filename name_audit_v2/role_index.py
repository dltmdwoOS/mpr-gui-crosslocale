"""Cross-reference every historical A1 ID at its ORIGINAL occurrence with its
reviewed semantic ID and locale-specific offsets. No answers or predictions read.
Relational refinements below are explanatory, not changes in spans or input."""
from base import *
from tables24 import OUT,gzrows,Y
from topup import FINAL,MAP,lock
from ledger24 import level
from collections import Counter,defaultdict
import re,sys,unicodedata

COLUMNS={
    (34,0):'screen_context_for_username_anchor',
    (40,2):'parent_menu',
    (70,0):'anchor2_cancel_after_generic_search_bar',
    (126,0):'app_container_for_absolute_position',
    (134,2):'parent_menu',
    (190,1):'parent_menu',
    (223,0):'anchor_day',
    (271,1):'parent_section',
    (339,0):'location_context_for_switch_anchor',
    (303,0):'anchor_illustration_label',
    (340,0):'target_owner_for_checkbox',
}
def norm(s):return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())

def write_index(partial):
    out=Y/'partial'if partial else FINAL
    rec=read(out/'audit_status.json')
    assert rec['review']==lock()and rec['partial']==partial
    check={(pid(r),r['locale']):r for r in csvrows(OUT/'source_checks.csv')}
    a1={}
    for line,r in enumerate(csvrows(ROOT/'evidence_review_20261229/A1_widget_review_ids.csv'),2):
        p,l=r['item'],r['gui']
        key=(p,l,r['field'],r['ref_id'])
        assert key not in a1 and check[p,l]['screen_hash']==r['image_sha256']
        a1[key]=line
    assert len(a1)==4284
    lines=list(objs(FINAL/'patches.jsonl'))
    lookup={(pid(r),r['locale'],r['field'],r['new_ref_id']):n for n,r in enumerate(lines,1)}
    assert len(lookup)==len(lines)
    seen=set();roles=[];struct=[];assigned=set()
    rows=list(objs(out/'items24.jsonl'))
    for i,(r,m,v1)in enumerate(zip(rows,objs(MAP),objs(X/'map1'),strict=True)):
        p=pid(r)
        assert i==r['i']and p==pid(m)==pid(v1)
        for l in L:
            z=r['locales'][l]
            reason=check[p,l]
            raw=[(f,x)for f in F for x in z['fields'][f]['ordered_spans']]
            idx=defaultdict(list)
            frame={}
            old={x['ref_id']:x for f in F for x in (v1['spans'][l]or {}).get(f,[])}
            for f,(rid,left,right,s)in raw:
                assert rid.split(':')[0]==f
                idx[norm(s)].append(rid)
            for f in F:
                loc=z['fields'][f];text=m['fields'][l][f]
                if not text:assert not loc['ordered_spans']
                prev=0;stitched=[];masked=[]
                for j,(rid,a,b,s)in enumerate(loc['ordered_spans']):
                    assert prev<=a<b and text[a:b]==s
                    stitched.append(text[prev:a]);masked.append(text[prev:a])
                    n=lookup.get((p,l,f,rid))
                    old_id=rid;kind='unchanged'
                    if n:
                        fix=lines[n-1]
                        assert n in loc['patch_lines'] and n not in seen
                        seen.add(n)
                        assert fix['new_span']==dict(start=a,end=b,text=s,ref_id=rid)
                        old_id=fix['old_ref_id']
                        assert fix['old_span']==old.get(old_id)
                        kind=level(fix)
                    else:assert old[rid]==dict(start=a,end=b,text=s,ref_id=rid)
                    ref=old.pop(old_id,None)
                    a1_line=a1.pop((p,l,f,old_id),'')
                    base=r['fields'][f]['roles'][rid]
                    refined=base
                    numbered=int(rid.split(':')[1])
                    if f==Q and (i,numbered)in COLUMNS:
                        refined=COLUMNS[i,numbered]
                        assigned.add((i,numbered))
                    if f!=Q and kind=='unquoted':refined=f+'-alternative:'+base
                    stitched.append('⟦'+rid+' '+refined+'⟧');masked.append('□')
                    prev=b
                    peers=[x for x in idx[norm(s)]if x!=rid]
                    assert dict(m['fields'][l])==dict(v1['fields'][l])
                    roles.append(dict(i=i,parallel_id=p,locale=l,field=f,reading_order=j,role=refined,semantic_id=rid,
                         text=s,start=a,end=b,old_id=old_id or '',old_text=ref['text']if ref else '',
                         old_start=ref['start']if ref else '',old_end=ref['end']if ref else '',
                         a1_original_record=a1_line,action=kind,patch_line=n or '',same_surface_peers=' '.join(peers),
                         nested=int(any(s!=x and (s in x or x in s)for _,(_,_,_,x)in raw)),
                         review=reason['status'],source_check=z['source_checks_line'],media_sha=reason['screen_hash']))
                stitched.append(text[prev:]);masked.append(text[prev:])
                assert ''.join(masked)==loc['outside_spans']
                frame[f]=''.join(stitched)
            assert not old
            struct.append(dict(i=i,parallel_id=p,locale=l,review=reason['status'],
                       proof=z['source_checks_line'],permutation=z['permutation'],**frame))
    assert not a1 and len(seen)==213 and set(COLUMNS)==assigned
    assert len(roles)==9027 and len(struct)==2196
    gzrows(out/'role_index.csv.gz',roles)
    gzrows(out/'role_frames.csv.gz',struct)
    def summary(q):
        unique=lambda attr:len({x[attr]for x in q})
        return dict(rows=len(q),items=unique('i'),screens=unique('media_sha'),
          actions=dict(Counter(x['action']for x in q)),source=dict(Counter(x['review']for x in q)),
          same_string_other_role=sum(bool(x['same_surface_peers'])for x in q),
          nested_text=sum(x['nested'] for x in q))
    stats={k:summary([x for x in roles if func(x)])for k,func in [
        ('all',lambda x:True),('A1',lambda x:x['a1_original_record']),('outside_A1',lambda x:not x['a1_original_record']),
        ('changes',lambda x:x['patch_line']),('stem',lambda x:x['field']==Q),('options',lambda x:x['field']!=Q)]}
    save(out/'role_stats.json',stats)
    print(now(),stats['A1'],stats['outside_A1'])
if __name__=='__main__':write_index('--partial' in sys.argv)
