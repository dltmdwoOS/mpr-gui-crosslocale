"""An additive 2.4.1 supplement without altering any 2.4 evidence or key."""
from revise import Y,OUT,INDEX,change
from base import *
from translation import cache,names
import revise,cross_name,sys
FINAL=OUT/'primary'
BASE=Y/'residual'
MAP=BASE/'mappings_v2.jsonl'
JOBS=BASE/'translator_jobs.jsonl'
NEW={
 (11,'A'):('Move','移动','перемещений','เคลื่อนไหว','mouvement','ムーブ'),
 (11,'D'):('Exercise','锻炼','упражнений','ออกกำลังกาย',"exercice",'エクササイズ'),
 (239,'A'):('hourly forecast','每小时天气预报','Почасовой прогноз','พยากรณ์รายชั่วโมง','prévisions heure par heure','1時間ごとの天気予報'),
 (344,'D'):('daily summary','每日概要','ежедневной сводки','สรุปรายวัน','résumé quotidien','日別の概要')}
WHY={11:'Two distinct headings over two activity charts; preserve graph as a descriptor. The local wording is a proxy.',
     239:'Hourly heading at left of the air-quality map. The other named weather cards already have spans.',
     344:'Daily summary heading under the chart, also identified in weather items 130 and 292. Preserve the section wrapper.'}
def lock(create=False):
    p=N/'review_v2_4_1.lock.json'
    records=dict(previous=revise.lock(),sources={n:filehash(N/n)for n in ['topup.py','cross_name.py','RESIDUAL_KO.md']},
         evidence={n:filehash(BASE/n)for n in ['omission_screen.csv','ocr_residual.csv','mappings_v2.jsonl','translator_jobs.jsonl']},
         patches=filehash(FINAL/'patches.jsonl'))
    if create and not p.exists():save(p,dict(time=now(),chain=records))
    assert read(p)['chain']==records
    return filehash(p)
def add():
    ms=list(objs(Y/'mappings_v2.jsonl'))
    img=pics()
    for (i,f),texts in NEW.items():
        m=ms[i]
        p=pid(m)
        assert INDEX[i]==p
        for locale,text in zip(L,texts,strict=True):
            source=m['fields'][locale][f]
            assert not m['spans'][locale][f] and source.count(text)==1,(i,locale,text,source)
            at=source.index(text)
            v=dict(start=at,end=at+len(text),text=text,ref_id=f+':0')
            yield dict(parallel_id=p,locale=locale,field=f,occurrence=0,semantic_role=texts[0],
                       old_span=None,new_span=v,old_ref_id=None,new_ref_id=v['ref_id'],source_hash=sha(source),
                       rationale=WHY[i],evidence=dict(local=source,pivot=m['fields']['en'][f],screen_sha=img[p,locale]['sha'],
                       generator=m['methods'][f]),reviewer='Codex-six-locale',version='2.4.1',layer='unquoted')
def build(create=False):
    revise.lock()
    raw=list(objs(X/'map1'))
    m=list(objs(Y/'mappings_v2.jsonl'))
    BASE.mkdir(exist_ok=True)
    FINAL.mkdir(exist_ok=True)
    cross_name.scan(Y/'mappings_v2.jsonl',BASE/'omission_screen.csv')
    writecsv(BASE/'ocr_residual.csv',cross_name.residual(m))
    extra=list(add())
    patches=list(objs(OUT/'patches.jsonl'))+extra
    z=change(raw,patches)
    assert z==change(m,extra) and change(z,patches,True)==raw
    assert [i for i in range(len(m))if m[i]!=z[i]]==[11,239,344]
    assert len(patches)==213 and len(list(csvrows(BASE/'ocr_residual.csv')))==170
    writejsonl(FINAL/'patches.jsonl',patches)
    writejsonl(MAP,z)
    old=cache()
    byid={pid(item):item for item in z}
    new=[]
    for v in ['before','after']:
        for k,rec in sorted(old.items()):
            p,q,_=keys(k)
            a=rec['inputs']
            b=names(byid[p],q)
            if a!=b:new.append(dict(key=k,version=v,inputs=a if v=='before'else b))
    writejsonl(JOBS,new)
    print(now(),lock(create),len(new)//2)
if __name__=='__main__':build('--lock'in sys.argv)
