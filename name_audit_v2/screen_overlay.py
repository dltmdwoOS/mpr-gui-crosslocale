"""Version 2.2. Evidence from matched screen crops, after 2.1. No result-dependent rule."""
from base import *
from decisions import INDEX,invalid as old_invalid,pending as old_pending,corrected as old_key
from freeze import lock as old_lock
import sys
BOX={(195,'th'):'Take Photo or Video, not Scan Documents',
     (196,'th'):'Avoid Tolls, not Avoid Highways',
     (227,'th'):'Repeat, not All Day',
     (269,'th'):'จ้องมอง, not คลื่น',
     (269,'zh'):'辐射, not 海边',
     (288,'th'):'Alarm, not Call'}
LIST={'en':('By The Seaside','Chimes','A'),'fr':('Bord de mer','Carillon','A'),
      'zh':('海边','欢乐时光','A'),'th':('คลื่น','ค่อยๆ เกิด','B'),
      'ru':('Волны','Вступление',None),'ja':('さざ波','サミット','C')}
def invalid(i,q,g):
    return old_invalid(i,q,g) or (i==269 and not {q,g}<={'en','fr'})
def pending(i,q,g):
    return i!=269 and old_pending(i,q,g)
def corrected(i,l,v):
    if i==269:return LIST[l][-1] or v
    return old_key(i,l,v)
def lock(create=False):
    r=N/'review_v2_2.lock.json'
    d=dict(previous=old_lock(),sources={p:filehash(N/p) for p in ['screen_overlay.py','ground_view.py','screen_changes.csv','SCREEN_KO.md']})
    if create and not r.exists():save(r,dict(time=now(),chain=d))
    assert read(r)['chain']==d
    return filehash(r)
def screen():
    rows=[]
    gt=read(M.parent/'grounding_eval/annotations_20261103/grounding_gt_draft_170.json')['annotations']
    for rec in objs(X/'keys.jsonl'):
        i,l=rec['i'],rec['l']
        if i!=269 and (i,l) not in BOX:continue
        b=gt[INDEX[i]].get(l,{})
        if b:assert b['image_sha256']==rec['sha']
        if i==269:
            term,below,ans=LIST[l]
            assert term in rec['fields'][Q] and ((not ans and below not in rec['fields'].values()) or below==rec['fields'][ans])
        else:term=below=ans=''
        rows.append(dict(parallel_id=INDEX[i],locale=l,source_hash=rec['key_sha'],screen_hash=rec['sha'],original=rec['gold'],
            anchor=term,below=below,gold_override=ans if ans and ans!=rec['gold'] else '',box=b.get('bbox',''),
            issue=BOX.get((i,l),''),action='retain' if i==269 and l in ['en','fr'] else 'exclude_cross_both_sides',
            reviewer='Codex-crop',version='2.2'))
    writecsv(N/'screen_changes.csv',rows)
if __name__=='__main__':
    if '--init' in sys.argv:screen()
    print(lock('--init' in sys.argv))
