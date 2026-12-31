"""6-way role ledger. All signals are aids. Text normalization is never a replacement function."""
from base import *
from build import nor
from screen_overlay import BOX, INDEX
from layout import FULL
from decisions import PENDING,RULES
from collections import defaultdict,Counter
from itertools import permutations,product
import re,sqlite3,itertools
from contextlib import closing
ANN=M.parent/'grounding_eval/annotations_20261103'
LAYOUT={287,348,33,48,62,79,80,104,109,138,196,233,288,309,319,22,113,152,227,244,251,286,7,228,282,269,6,68,169}
CONTEXT={9:'right_of|below',85:'right_of|below',108:'right_of|below',110:'below|above',134:'below|above',202:'below|right_of',241:'below|right_of',243:'below|above',328:'right_of|left_of',18:'last_under|before',107:'between|between'}
ORDER={36:['target_tab','anchor_sort','anchor_filter'],24:['target_container','anchor_rating'],
       117:['anchor','container'],128:['anchor','container'],141:['anchor','container'],172:['anchor','container'],
       183:['target','container'],224:['path_start','path_end'],244:['container','anchor'],248:['anchor','target'],
       348:['target_distance','anchor_activity','anchor_distance']}
def role(i,f,j,n):
    if f==Q:
        if i in CONTEXT:return f'anchor{j+1}:'+CONTEXT[i].split('|')[j]
        if i in ORDER:return ORDER[i][j]
        if n==1:
            if i in [39,46,111,116,160,200,237,242,245,304,322,325,340,345,359]:return 'target'
            if i==337:return 'report_type'
            return 'anchor'
        assert n==2
        return ['target','anchor'][j]
    if n==1:return f+'-alternative'
    if i==224:return f+'-step'+str(j+1)
    if i==247:return f+'-ordered_label'+str(j+1)
    pattern={36:['sort','filter'],84:['warning','container'] if f=='B' else ['backup','apps'],122:['day','week','month','year'],
             180:['action','feature'],237:['left_mode','right_mode'],303:['fragment','header'],348:['activity','distance']}
    return f+'-'+pattern[i][j]
DIR={
 'left':r'\bleft\b|左|слева|левее|влево|左側|gauche|ซ้าย',
 'right':r'\bright\b|右|справа|правее|вправо|droite|ขวา',
 'above':r'\babove\b|\btop\b|上方|正上|上に|の上|上部|над |сверху|выше|au-dessus|en haut|ด้านบน|เหนือ',
 'below':r'\bbelow\b|\bbeneath\b|\bunder\b|\bbottom\b|下方|正下|下に|の下|下部|под |снизу|ниже|dessous|en bas|ด้านล่าง|ใต้',
 'between':r'\bbetween\b|之间|の間|между|entre |ระหว่าง',
 'negative':r'\bnot\b|\bwithout\b|不是|不在|не |sans |pas |ไม่มี|ไม่ได้|ない',
 'before':r'\bbefore\b|\bfirst\b|之前|最初|сначала|перед |avant |ก่อน',
 'after':r'\bafter\b|\blast\b|之后|最後|после |après |หลังจาก',
 'same':r'\bsame\b|同一|同じ|одном|même|เดียวกัน'}
def directions(s):
    return [k for k,v in DIR.items() if re.search(v,s.casefold())]
def checks():
    orig=list(objs(X/'map1')); maps=list(objs(X/'mappings_v2.jsonl'))
    signs=defaultdict(set); photo=pics()
    crops=read(ANN/'grounding_gt_draft_170.json')['annotations']
    sample={r['item']:r for r in csvrows(ROOT/'evidence_review_20261229/A4_selection.csv')}
    seed={keys(k)[0] for k in subset()}
    sem=defaultdict(list)
    for r in csvrows(X/'semantic.csv'):sem[int(r['index']),r['locale'],r['field'].split(':')[0]].append(r)
    result=[]
    warnings=[]
    for i,m in enumerate(maps):
        p=pid(m)
        assert p==INDEX[i]
        record=dict(parallel_id=p,index=i,dependency=m['text_dependency'],selection=sample[p]['selection'],
                    multi=[f for f in F if len(m['spans']['en'][f])>1],fields={},locales={})
        for f in F:
            spans=m['spans']['en'][f]
            roles={s['ref_id']:role(i,f,int(s['ref_id'].split(':')[-1]),len(spans)) for s in spans}
            txt=m['fields']['en'][f]
            record['fields'][f]=dict(roles=roles,pivot=txt,relation_cues=directions(txt),method=m['methods'][f],
                task=('query' if f==Q else 'ordered_choice_'+f),fallback='visual/context' if not spans else None)
        for l in L:
            im=photo[p,l]
            assert im['fields']==m['fields'][l]
            note=dict(source=im['key_sha'],image=im['sha'],size=im['wh'],codex_layout=p in seed or i in LAYOUT or i in FULL or l=="en",
                      crop=p in crops and l in L[:4],box_risk=BOX.get((i,l)),checks={})
            record['locales'][l]=note
            if not m['spans'][l]:
                assert l in m['excluded_locales']
                note['excluded']='v1_no_mapping'
                continue
            for f in F:
                col=m['fields'][l][f]
                ss=sorted(m['spans'][l][f],key=lambda s:s['start'])
                rids=record['fields'][f]['roles']
                assert sorted(rids)==sorted(s['ref_id'] for s in ss)
                end=0; out=[]; leftovers=[]; flags=[]
                for s in ss:
                    a,b=s['start'],s['end']
                    text=s['text']
                    assert end<=a<b and col[a:b]==text
                    assert col.encode()[len(col[:a].encode()):len(col[:b].encode())].decode()==text
                    if text!=text.strip():flags.append('space')
                    if col.count(text)>1:flags.append('repeat')
                    if any(text in z['text'] and text!=z['text'] for z in ss):flags.append('nested_string')
                    out.append((s['ref_id'],a,b,text))
                    leftovers.append(col[end:a]);end=b
                leftovers.append(col[end:])
                non=' '.join(leftovers)
                if any(re.search(r"""“[^”]+”|「[^」]+」|«[^»]+»|‘[^’]+’|(?<!\w)(["'])[^"' ]+[^"']*\1(?!\w)""",part) for part in leftovers):flags.append('residual_quote')
                if re.search(r"(?<=[^\W\d_])['’](?=[^\W\d_])",col):flags.append('apostrophe')
                if re.search(r'…|\.\.\.',col):flags.append('ellipsis')
                if re.search(r'\d|\b(monday|tuesday|wednesday|thursday|saturday|sunday|friday|km|bpm)\b',col,re.I):flags.append('number_unit_or_day')
                if sem[i,l,f]:flags.append('labse_v1')
                if orig[i]['spans'][l][f]!=m['spans'][l][f]:flags.append('patch')
                cues=directions(col)
                ref=record['fields'][f]['relation_cues']
                for d,e in [('left','right'),('above','below'),('before','after')]:
                    if set(ref)&{d,e} and set(cues)&{d,e} and not set(cues)&set(ref)&{d,e}:flags.append('opposite_'+d)
                if any(z.startswith('opposite') for z in flags):
                    warnings.append((i,l,f,str(flags),record['fields'][f]['pivot'],col))
                signs[i,l,f].update(flags)
                note['checks'][f]=dict(count=len(out),spans=out,flags=flags,relations=cues)
        result.append(record)
    writejsonl(N/'items.jsonl',result)
    assert len(result)==366 and sum(bool(r['multi']) for r in result)==82
    writecsv(X/'direction_check.csv',warnings and (dict(zip(['i','l','f','test','en','field'],v))for v in warnings),keys=['i','l','f','test','en','field'])
    print('roles',len(result),'directions',len(warnings),'signals',Counter(k for v in signs.values() for k in v))
    return result
if __name__=='__main__':checks()
