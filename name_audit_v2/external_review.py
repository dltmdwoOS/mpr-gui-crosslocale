"""Read-only audits of independently generated external probes. No MPR edits flow into either dataset."""
from tables24 import *
from PIL import Image
from followup_rel_4lang.method_dev.heldout_followup.ugif import run as u,audit as ua
from followup_rel_4lang.method_dev.heldout_followup import review_rescore as v,review_external as ve
from contextlib import closing
import base64,sys,sqlite3
def vectors(root):
    p=u.p
    paths=[p.a.ARTIFACTS/'rstem_embedding_v1/labse.npz',p.OCR/('labse-'+p.cb.SPECS['labse']['revision'][:8]+'.npz'),p.LABSE_EXTRA,root/'labse-new.npz']
    bank={}
    if root==v.OUT:
        bank=ve.bank('labse')
        # Additional review-specific vectors only fill absent keys.
    for path in paths:
        with np.load(path,allow_pickle=False) as z:
            names=z['texts'].tolist()
            matrix=z['matrix']
            p.validate_vectors('labse',names,matrix,path)
            for name,x in zip(names,matrix,strict=True):
                if root==u.OUT or name not in bank:bank[name]=x
    return bank

def ugif_raw(rows):
    data=u.data
    path=data.CACHE/'ugif-dataset.tar.gz'
    assert path.stat().st_size==data.SIZE
    with path.open('rb') as f:assert hashlib.file_digest(f,'md5').hexdigest()==data.MD5
    targets=defaultdict(set)
    for r in rows:targets[str(r['task']),r['screen']].add(r['group'])
    byid={r['id']:r for r in rows}
    seen=set()
    for tid,screens in data.tasks(path,False):
        for j,s in enumerate(screens):
            groups=targets.get((tid,j))
            if not groups:continue
            raw=base64.b64decode(s['uiScreenshotPng'])
            with Image.open(io.BytesIO(raw)) as im:
                size=im.size
                im.verify()
            for attr,els in data.columns(s,size):
                g=data.sha(u.p.compact([attr[0],[data.norm(x['en']) for x in els]]).encode())[:24]
                if g not in groups:continue
                info=dict(task=tid,screen=j,group=g,package=attr[0],elements=els,image_sha256=sha(raw))
                for r in data.questions(g,els,info):
                    old=byid[r['id']]
                    assert r['id'] not in seen
                    assert all(json.loads(pack(x))==old[k] for k,x in r.items())
                    seen.add(r['id'])
    assert seen==set(byid)
    print(now(),'UGIF raw records',len(seen),flush=True)

def ccheck(result,table,cmp):
    for k,seq in cmp.items():
        z=next(t for t in table if t['statistic']==k)
        assert all(abs(a-z[b])<=0.000501 for a,b in zip(seq,['estimate','lo','hi']))
    assert [r['correct'] for r in table if 'correct'in r]==result

def ugif(skipsource):
    rows=u.ready()
    jobs,refs=u.batches(rows)
    assert len(rows)==len({r['id']for r in rows})==2664
    assert len({r['image_sha256']for r in rows})==104
    assert len({(r['group'],r['relation']) for r in rows})==274
    assert not {p['sha']for p in pics().values()}&{r['image_sha256']for r in rows}
    if not skipsource:ugif_raw(rows)
    lang=ua.records(u.OUT,'language')
    ocr=ua.records(u.OUT,'ocr')
    vec=vectors(u.OUT)
    byref={}
    for r in rows:
        source=r['source_language']
        els=r['elements']
        ar=r['anchors']
        assert [els[j]['en']for j in ar]==r['target']
        assert [els[j]['names'][source]for j in ar]==r['source']
        assert len(set(ar+r['choices']))==len(ar)+4
        assert all(els[i]['bbox'][3]<els[i+1]['bbox'][1]for i in range(len(els)-1))
        assert all(r[Q].count(n)==1 for n in r['source'])
        ix={'above':min(ar)-1,'below':max(ar)+1,'between':min(ar)+1}[r['relation']]
        if len(ar)==2:assert max(ar)-min(ar)==2
        assert r['options'][r['gold_answer']]==els[ix]['en']
        assert byref.setdefault((r['group'],r['relation']),(ar,r['choices']))==(ar,r['choices'])
        labels=u.w.inventory_labels(ocr[u.p.ocr_key(r)]['visible_strings'])
        y=u.edits(r,lang[u.source_key(r)],labels,vec)
        assert y['texts']==r['texts'] and y['diagnostics']==r['diagnostics']
        assert all(r[Q][e['start']:e['end']]==e['text'] for e in r['edits'])
    contrasts={"V1-O":(1,0),"V1-T":(1,2),"V1-quoted":(1,3),"R-O":(4,0),
                     "R-V1":(4,1),"matched-O":(5,0),"O-masked":(0,6),"R-masked":(4,6)}
    tab=[]
    cover=[]
    for model in u.MODELS:
        root=u.OUT/model
        contract=read(root/'contract.json')
        assert contract['inputs']==filehash(u.OUT/'ready.json') and contract['code']==filehash(Path(u.__file__))
        raw=ua.records(root,'pred')
        assert set(jobs)==set(raw)
        assert all(len(raw[j])==len(job) and all(0<x['tokens']<=2 for x in raw[j]) for j,job in jobs.items())
        report,preds=u.summarize(rows,raw,refs)
        saved=M/'reports/ugif_results'/model
        assert read(saved/'results.json')==read(root/'results.json')==dict(arms=list(u.ARMS),groups=report)
        assert u.READ(saved/'outcomes.jsonl.gz')==[dict(id=r['id'],labels=preds[r['id']],
                    gold=r['gold_answer'],image=r['image_sha256']) for r in rows]
        for name,sub in u.groups(rows):
            x=[list(preds[r['id']].values()) for r in sub]
            scores=pa.score(x,[r['gold_answer']for r in sub])
            ids=[r['image_sha256']+'::'+r['id']+'::en'for r in sub]
            ts=pa.data(ids,scores,'unchanged','ugif',model,list(u.ARMS),
                      lambda x:{k:x[:,i]-x[:,j]for k,(i,j)in contrasts.items()},pa.invalid(x),
                      comparison=name,source='ugif_v1')
            for t in ts:t['directions']=len({r['source_language']for r in sub})
            ccheck(report[name]['correct'],ts,report[name]['effects_pp'])
            tab+=ts
        used=set()
        for arm in u.ARMS:
            new=0
            for r in rows:
                k,s=refs[r['id'],arm]
                new+=int((k,s)not in used)
                used.add((k,s))
            cover.append(dict(experiment='ugif',model=model,condition=arm,records=len(rows),
                             screens=104,requests=new,edited=sum(r['texts'][arm]!=r[Q]for r in rows),sha=filehash(saved/'outcomes.jsonl.gz')))
        assert len(used)==sum(map(len,jobs.values()))
    write('ugif',tab)
    writecsv(D/'ugif_check.csv',cover)
    print(now(),'UGIF verified',len(rows),len(jobs),len(used),len(tab),flush=True)

def venus():
    root=v.OUT
    assert all(filehash(root/k)==h for k,h in read(root/'ready.json').items())
    assert read(root/QW/'contract.json')==read(root/QW/'complete.json')
    rows=v.READ(root/'external.jsonl.gz')
    assert len(rows)==len(set(r['id']for r in rows))==1029
    assert len({r['image_sha256']for r in rows})==754
    assert not {p['sha']for p in pics().values()}&{r['image_sha256']for r in rows}
    lang=ua.records(root,'language')
    ocr=ua.records(root,'ocr')
    images={}
    clipped=[]
    vec=vectors(root)
    c=ve.DATA_CACHE/'snapshots'/ve.REV
    assert (c/'meta.json').exists() and (c/'instruction/spatial_grounding.json').exists()
    def local(name):return ve.checked_path(c/name)
    orig=ve.fetch
    try:
        ve.fetch=local
        original=ve.metadata()
    finally:ve.fetch=orig
    for a,r in zip(original,rows,strict=True):
        assert all(r[k]==x for k,x in a.items())
        path=local(ve.image_name(r['file']))
        if path not in images:
            with Image.open(path)as im:images[path]=(filehash(path),list(im.size))
        assert images[path]==(r['image_sha256'],r['size'])
        if r['bbox']!=ve.visible_bbox(r):clipped.append(r['id'])
        rec=lang[r['id']]
        labels=u.w.inventory_labels(ocr[u.p.ocr_key(r)]['visible_strings'])
        y=ve.build_text(r,rec['extract']['referents'],rec['translation']['strings'],labels,vec,rec['full']['strings'][0])
        assert y==r['texts']
    print(now(),'VenusBench-GD inputs',len(rows),'clipped',len(clipped),flush=True)
    report=v.spatial()
    assert read(M/'reports/review/rescore.json')['spatial']==json.loads(pack(report))
    raw=ua.records(root/QW,'spatial')
    tab=[]
    for mode in v.MODES:
        n=len(v.ARMS)-(mode!='strict')
        arms=v.ARMS[:n]
        replay=[v.replay(r,raw[r['id']],mode)for r in rows]
        x=np.array([y[:n]for y,_,_ in replay])
        bad=[[k[a]not in v.MODES[:v.MODES.index(mode)+1]for a in v.ARMS[:-1]]+[not ok]for _,k,ok in replay]
        bad=np.asarray(bad)[:,:n]
        info=report[mode]['all']['arms']
        for name,ix in [('all',np.arange(len(rows))),('unclipped',np.where([r['id']not in clipped for r in rows])[0])]:
            ids=[rows[j]['image_sha256']+'::'+rows[j]['id']+'::'+rows[j]['gui_language']for j in ix]
            ts=pa.data(ids,x[ix],'unchanged','venus_spatial',QW,arms,
                    lambda x:{k+'_O':x[:,i]-x[:,0]for i,k in enumerate(arms[1:],1)},
                    bad[ix],metric='bbox_'+mode,comparison=name,source='review_v1')
            for t in ts:t['directions']=2
            if name=='all':
                ccheck([info[k]['correct']for k in arms],ts,{k+'_O':info[k]['pp_ci']for k in arms[1:]})
            tab+=ts
    cover=[]
    for arm in v.ARMS:
        cover.append(dict(experiment='venus_spatial',model=QW,condition=arm,records=len(rows),screens=754,
                requests=sum(len(raw[r['id']]['raw'].get(arm,[]))for r in rows),
                edited=sum(r['texts'].get(arm,r[Q])!=r[Q]for r in rows),sha=filehash(root/'external.jsonl.gz')))
    write('venus',tab)
    writecsv(D/'venus_check.csv',cover)
    save(D/'zoom_paths.json',dict(reviewed=1029,images=len(images),clipped=clipped,
         zoom={m:dict(known_hits=report[m]['zoom_known_hits'],unknown=report[m]['zoom_missing']) for m in v.MODES}))
    print(now(),'Venus outcomes',[(m,len(report[m]['zoom_missing'])) for m in v.MODES])
if __name__=='__main__':
    if '--venus'not in sys.argv:ugif('--skip-source'in sys.argv)
    if '--ugif'not in sys.argv:venus()
