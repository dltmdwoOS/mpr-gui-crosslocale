"""Additional adjudication after independent re-reading of the six source panels.
Never inspect solver scores here. 2.3 stays immutable. No synthetic source strings.
"""
from base import *
import layout, copy, sys
from decisions import intersects
from correct import render
from translation import names
from collections import Counter
INDEX=layout.INDEX
Y=X/'v24'
OUT=N/'reviewed'

# 0-based review addresses are resolved against a signed list of PIDs.
# The option-letter mapping describes *semantics*, not a permission to reorder options.
PERM={(33,'zh'):'CBAD',**{(48,l):'CBAD' for l in ['zh','fr','ja']},
      (79,'ru'):'ADCB',(80,'zh'):'DBCA',(104,'zh'):'DBCA',(138,'th'):'CABD'}

# Any bad locale invalidates either side. This changes paired inclusion, never raw O or F.
BAD={
5:('*','QABC','The tab to the left of Skating is Running in EN, Badminton in ZH/FR/JA, Cycling in TH/RU.'),
12:('zh','Q','Inbox screenshot in place of settings.'),
16:('zh','QA','Chat absent between Premium and Bookmarks.'),
20:('fr ru','D','D is the Badges row just above Hide, not Categories at bottom.'),
21:('ja','D','Display heading below Blocklist replaces Connection above it.'),
24:('zh fr ja','QABC','Mondrian rating 8.6 replaces Local Stitch 7.8. The text identifying the property does not transfer.'),
28:('ja','D','Last Light 20:05 differs from First Light 03:05.'),
29:('zh','Q','Desktop layout is below the navigation control. The intended App vault is above.'),
87:('th ja','D','Not playing in place of Do Not Disturb.'),
124:('ru','Q','Recording number 2 is a different instance than recording 1.'),
218:('th','D','Liked videos is a different collection than Your videos.'),
355:('zh','Q','Digit 9 and search method replace digit 2 and the smart search caption.'),
30:('fr ru th zh','QABCD','Swimming to right of Skiing has no choice. Walking is to its left.'),
34:('zh','Q','Jobs replaces Notifications.'),
39:('ru','Q','Inside Options instead of sharing sheet displaying icons.'),
53:('*','QB','No common evolve anchor across the six images. Even in EN vertical alignment is not unique.'),
56:('zh','Q','Language settings instead of birth and join lines in a profile.'),
62:('fr','Q','Question is in English rather than the specified FR.'),
128:('fr ja','B','Smoke in place of Fog in the weather list.'),
132:('th zh','QABC','Q uses the third grade instead of the fifth. Expert is immediately above grade five.'),
136:('zh','QA','Filter dialog instead of withdrawal confirmation.'),
154:('zh ru th fr ja','QC','No diagonal View in a 2 by 2 grid as in EN. Amenities and placement differ.'),
176:('fr','Q','Nom instead of Identifiant has a separate pencil button.'),
233:('fr','Q','Enregistrer also identifies the Record control, whereas Save is Valider. The premise is not shared.'),
246:('zh','Q','种植真树 is an upper heading, not the bottom seedling phrase next to Plant.'),
221:('fr','A','Refresh differs from Load events from 2027. Already excluded by ORCF but not in dev O/T/R.'),
271:('ja','Q','Yes/no about membership in a section instead of asking which setting.'),
284:('ja','Q','Next Schedule inside a card instead of the outer Your Schedule heading.'),
286:('ru','D','Category heading instead of Bungalows inside the card.'),
294:('ru','D','App Lock instead of System apps. Distinct rows.'),
320:('fr','Q','Different camera interface with no RAW to the right of 0.0.'),
321:('ja','Q','Yes/no about location instead of which application.'),
357:('ja','QBC','Settings is to the right of Clock in JA. Camera elsewhere.'),
362:('th','BC','Both icon names have disappeared.'),
365:('zh','Q','Share versus more icons reversed in question, original direction retained in the choices.')}
# Crossed comparisons cannot be salvaged by changing the answer; this table is for local scoring.
REKEY={(5,'zh'):'A',(5,'fr'):'A',(5,'ja'):'A',(5,'ru'):'C',(5,'th'):'C',
       (16,'zh'):'B',(20,'fr'):'D',(20,'ru'):'D',(21,'ja'):'D',
       (132,'th'):'C',(196,'th'):'B',(357,'ja'):'C'}
OPEN={
 1:'fr',4:'*',24:'*',31:'*',42:'*',54:'*',56:'*',69:'*',71:'*',76:'*',90:'fr',93:'*',
 99:'*',103:'fr th',107:'ru',115:'fr',129:'*',131:'ja',132:'ja',138:'*',142:'*',150:'*',153:'*',160:'zh',190:'*',206:'*',
 208:'*',211:'zh',216:'*',217:'*',220:'*',223:'ru',225:'*',233:'*',234:'*',235:'*',239:'*',252:'*',
 261:'zh',262:'*',263:'*',264:'*',265:'*',268:'*',290:'*',291:'ja',292:'*',298:'*',304:'*',
 305:'*',324:'zh ja',329:'*',330:'*',331:'*',333:'*',336:'ru',341:'*',347:'*',349:'*',351:'*',353:'th',358:'*',355:'*',362:'ru',363:'*'}
def invalid(i,q,g):
    if i==5:return REKEY.get((i,q),'B')!=REKEY.get((i,g),'B')
    return layout.invalid(i,q,g) or i in BAD and intersects(BAD[i],q,g)
def pending(i,q,g):
    # Obsolete 'whole option' concerns are resolved by the boundary patch.
    return not invalid(i,q,g) and (i not in (88,97) and layout.pending(i,q,g) or i in OPEN and intersects((OPEN[i],),q,g))
def corrected(i,l,v):
    return REKEY.get((i,l),layout.corrected(i,l,v))

# These values must occur verbatim exactly once in the named field. Surface order is
# independent of ref_id order. An added role gets the next free number. No hidden hints.
EDGE={
 (3,Q):{'fr':'Blocage amélioré avec Centre national anti-fraude'},
 (38,Q):{'ja':'「マップ」に追加'},
 (57,'B'):{'fr':'Vue "Conversation"'},
 (88,'D'):{'en':'Filter recordings','zh':'筛选录音','ru':'Фильтрация записей','fr':'Filtrer les enregistrements','ja':'録音のフィルタリング'},
 (93,'B'):{'ja':'年間'},
 (94,'A'):{'fr':'Supprimées récemment'},
 (97,'C'):{'en':'Start','zh':'启动','ru':'Старт','th':'เริ่ม','fr':'Démarrer'},
 (106,'C'):{'fr':'Vidéos "J\'aime"'},
 (211,'A'):{'en':"Tap 'Enter' to create subtasks",'ru':"Нажмите 'Ввод' для создания подзадач",
            'th':'แตะ "Enter" เพื่อสร้างงานย่อย','fr':"Appuyez sur 'Entrée' pour créer des sous-tâches"},
 (274,'B'):{'en':'Video','zh':'视频','ru':'ВИДЕО','th':'วิดีโอ','fr':'vidéo','ja':'動画'},
 (274,'D'):{'ru':'Улучшение сцены ИИ'}}
WHY={3:'Spaces inside the guillemets belong to local typography.',
38:'Japanese quotes surround Maps only. The Add action belongs to the same control name.',
57:'Quotes inside the displayed label. Include Vue for the complete Conversation view setting.',
88:'The word text describes the control and is absent from its printed name.',
93:'年 alone truncates the Japanese interval 年間.',
94:'Album is a class noun, as in the other five options.',
97:'Button is a class noun, as in the original Japanese choice.',
106:'The screen title includes Vidéos before the quoted phrase.',
211:'Full hint shown in the field. A quoted key is only part of this hint in four languages.',
274:'Preserve the mode wrapper or active-state value in the original context.'}
WREATH=['Mistletoe Wreath','槲寄生花环','Рождественской омелы','พวงมาลัยมิสเซิลโท','Couronne de Gui','ヤドリギのリース']
EXTRA={
 (31,'A'):['Quick actions panel','快捷标记陌生号码','панели быстрых действий','แผงคำสั่งด่วน',"panneau d'actions rapides",'クイックアクションパネル'],
 (40,Q):['Library','资料库','Библиотека','คลัง','Bibliothèque','ライブラリ'],
 (108,'C'):['997 hPa','997百帕','997 гПа','997 hPa','997 hPa','997 hPa'],
 (134,Q):['Privacy & Security','隐私与安全性','Конфиденциальность и безопасность','ความเป็นส่วนตัวและความปลอดภัย','Confidentialité et sécurité','プライバシーとセキュリティ'],
 (167,'A'):WREATH,(167,'C'):WREATH,
 (190,Q):['General','通用','основных','ทั่วไป','généraux','一般'],
 (239,'B'):['air quality map','空气质量地图','Качество воздуха на карте','แผนที่คุณภาพอากาศ',"plan qualité de l'air",'空気質マップ'],
 (239,'C'):['10-day forecast','10日天气预报','Прогноз на 10 дней','พยากรณ์อากาศ 10 วัน','prévisions sur 10 jours','10日間天気予報'],
 (292,'A'):['10-day forecast','10日天气预报','Прогноз на 10 дней','พยากรณ์อากาศ 10 วัน','prévision sur 10 jours','10日間天気予報'],
 (292,'B'):['air quality map','空气质量地图','Качество воздуха на карте','แผนที่คุณภาพอากาศ',"carte de qualité de l'air",'空気質マップ'],
 (292,'C'):['daily summary','每日概要','Ежедневная сводка','สรุปรายวัน','résumé quotidien','日別の概要'],
 (251,'C'):['Deep focus','深度专注','Глубокая фокусировка','โฟกัสเต็มที่','concentration profonde','ディープフォーカス'],
 (252,'B'):['SLO-MO','慢动作','ЗАМЕДЛЕННО','สโลว์โม','RALENTI','スロー'],
 (271,Q):['Automatic Downloads','自动下载','Автоматические загрузки','การดาวน์โหลดอัตโนมัติ','Téléchargements automatiques','自動ダウンロード']}
def propose(ms):
    images=pics()
    for scope,table in [('boundary',EDGE),('unquoted',EXTRA)]:
        for (i,f),values in table.items():
            m=ms[i]
            p=pid(m)
            assert p==INDEX[i]
            cols=dict(zip(L,values,strict=True)) if scope=='unquoted' else values
            role=cols.get('en') or m['spans']['en'][f][0]['text']
            for l,target in cols.items():
                raw=m['fields'][l][f]
                assert target.strip()==target and raw.count(target)==1,(p,f,raw,target)
                a=raw.index(target)
                spans=m['spans'][l][f]
                n=len(spans) if scope=='unquoted' else 0
                if scope=='boundary':assert len(spans)==1
                old=spans[n] if n<len(spans) else None
                rid=old['ref_id'] if old else f+':'+str(n)
                new=dict(old or {},start=a,end=a+len(target),text=target,ref_id=rid)
                assert old!=new
                yield dict(parallel_id=p,locale=l,field=f,occurrence=n,semantic_role=role,old_span=old,
                     new_span=new,old_ref_id=old['ref_id'] if old else None,new_ref_id=rid,source_hash=sha(raw),
                     rationale=WHY.get(i,'Unquoted name, section or labelled value shared by all six original QA fields.'),
                     evidence=dict(local=raw,pivot=m['fields']['en'][f],screen_sha=images[p,l]['sha'],generator=m['methods'][f]),
                     reviewer='Codex-six-locale',version='2.4',layer=scope)

def change(ms,patches,undo=False):
    result=copy.deepcopy(ms)
    byid={pid(m):m for m in result}
    images=pics()
    for r in (reversed(patches) if undo else patches):
        p,l,f,n=[r[k] for k in ('parallel_id','locale','field','occurrence')]
        m=byid[p]
        raw=m['fields'][l][f]
        assert sha(raw)==r['source_hash'] and r['evidence']['local']==raw and r['evidence']['screen_sha']==images[p,l]['sha']
        ss=m['spans'][l][f]
        prev,nxt=r['old_span'],r['new_span']
        if undo:prev,nxt=nxt,prev
        if prev is None:assert n==len(ss) and nxt is not None
        else:assert prev==ss[n]
        if nxt is None:
            assert n==len(ss)-1
            ss.pop()
        else:
            assert raw[nxt['start']:nxt['end']]==nxt['text']
            ss[n:n+1]=[copy.deepcopy(nxt)]
    for m in result:
        for l,ss in m['spans'].items():
            if ss:
                assert render(m,l)==m['fields'][l]
                render(m,l,'en')
    return result

def notes():
    rows=(N/'crosscheck.tsv').read_text().splitlines()
    out={}
    for i,line in enumerate(rows):
        j,hyp,obs,flag=line.split('\t')
        assert int(j)==i and hyp and obs
        out[i]=(hyp,obs,flag)
    assert len(out)==366
    return out
def sources24():
    checks=notes()
    for r in objs(X/'keys.jsonl'):
        i,l=r['i'],r['l']
        assert INDEX[i]==r['id']
        old=layout.corrected(i,l,r['gold'])
        new=corrected(i,l,r['gold'])
        bad=BAD.get(i)
        if bad and not intersects(bad,l,l):bad=None
        if (i,l) in PERM:assert set(PERM[i,l])==set('ABCD') and layout.invalid(i,l,l)
        if (i,l) in REKEY:assert new!=old and (i==5 or invalid(i,l,l))
        hyp,obs,flag=checks[i]
        yield dict(index=i,parallel_id=r['id'],locale=l,source_hash=r['key_sha'],screen_hash=r['sha'],
            initial_hypothesis=hyp,observed=obs,question=flag,original=r['gold'],prior_key=old,review_key=new,
            status='exclude' if invalid(i,l,l) else 'open' if pending(i,l,l) else 'retained',
            extra_fields=bad[1] if bad else '',extra_reason=bad[2] if bad else '',
            canonical_to_local=PERM.get((i,l),''),reviewer='Codex-layout',version='2.4')
def lock(create=False):
    f=N/'review_v2_4.lock.json'
    data=dict(previous=layout.lock(),inputs={t:filehash(N/t) for t in ['revise.py','crosscheck.tsv','compare_view.py',
        'CROSSCHECK_KO.md','REVISION_KO.md','reviewed/source_checks.csv','reviewed/patches.jsonl']},
        evidence={file:filehash(Y/file) for file in ['mappings_v2.jsonl','boundary.jsonl','translator_jobs.jsonl']})
    if create and not f.exists():save(f,dict(time=now(),chain=data))
    assert read(f)['chain']==data
    return filehash(f)
def rebuild(create=False):
    import translation
    from correct import apply
    Y.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    pri=list(objs(N/'patches.jsonl'))
    old=origin()
    prior=apply(old,pri)
    assert prior==list(objs(X/'mappings_v2.jsonl'))
    extra=list(propose(prior))
    assert not {(pid(r),r['field'],r['locale'],r['occurrence']) for r in pri}&{(pid(r),r['field'],r['locale'],r['occurrence']) for r in extra}
    edge=change(prior,[r for r in extra if r['layer']=='boundary'])
    after=change(prior,extra)
    assert change(after,extra,True)==prior and apply(prior,pri,True)==old
    try:change(after,extra)
    except AssertionError:pass
    else:raise AssertionError('double application accepted')
    assert change(old,pri+extra)==after
    assert change(after,pri+extra,True)==old
    writejsonl(Y/'mappings_v2.jsonl',after)
    writejsonl(Y/'boundary.jsonl',edge)
    writejsonl(OUT/'patches.jsonl',pri+extra)
    writecsv(OUT/'source_checks.csv',sources24())
    oldx=translation.X
    try:
        translation.X=Y
        translation.diff()
    finally:translation.X=oldx
    print(Counter(r.get('layer',r['version']) for r in pri+extra))
    print('source_status',Counter(r['status'] for r in sources24()))
    if create or (N/'review_v2_4.lock.json').exists():print(lock(create))
if __name__=='__main__':rebuild('--init' in sys.argv)
