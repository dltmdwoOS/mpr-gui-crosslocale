"""PolyChartQA OCR + LaBSE. Only the evaluation pass uses label correspondences."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import time

from . import poly_extract as pe
from .poly_extract import CONFIG, a, p, q
from ..stem_only import worker as w
from ..stem_only import pipeline as pp

OUT=a.ARTIFACTS/"poly_match_v1"


def sample():
    path=pe.OUT/"sample.jsonl.gz"
    assert q.file_hash(path)==q.read_json(pe.OUT/"plan.json")["hash"]
    rows=p.oi.read_rows(path)
    assert len(rows)==240 and len({(r["item"],r["lang"]) for r in rows})==240
    return rows


def fetch(r):
    import requests
    from PIL import Image
    lang,name=r["lang"],r["image"]
    assert lang in pe.LANGS and Path(name).name==name
    path=OUT/"images"/lang/name
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        for attempt in range(5):
            try:
                res=requests.get(f"{pe.BASE}/{lang}/image/{name}",timeout=45)
                res.raise_for_status()
                temp=path.with_suffix(".part")
                temp.write_bytes(res.content)
                with Image.open(temp) as im:
                    im.verify()
                temp.replace(path)
                break
            except (requests.RequestException,OSError):
                if attempt==4:
                    raise
                time.sleep(2**attempt)
    return dict(image_path=str(path),gui_language=lang,image_sha256=q.file_hash(path))


def images():
    OUT.mkdir(exist_ok=True)
    jobs={}
    with ThreadPoolExecutor(3) as pool:
        for i,(r,rec) in enumerate(zip(sample(),pool.map(fetch,sample()),strict=True),1):
            jobs[r["id"]]=rec
            if i%30==0:
                print("Images",i,flush=True)
    with p.journal(OUT) as db:
        if not p.records(db,"ocr_input"):
            p.save(db,"ocr_input",jobs)
        assert p.records(db,"ocr_input")==jobs


def ocr():
    from .phase_b import check_space
    pp.require_versions(CONFIG["packages"]["ocr"])
    folder=Path(os.environ["XDG_CACHE_HOME"])/CONFIG["ocr"]["model_dir"]
    pp.prepare_ocr(pp.ocr_config(CONFIG,folder,set(pe.LANGS)),True)
    with p.journal(OUT) as db:
        inputs=p.records(db,"ocr_input")
        assert len(inputs)==240
        for r in inputs.values():
            assert q.file_hash(Path(r["image_path"]))==r["image_sha256"]
        if p.pending(db,"ocr"):
            check_space(8)
            w.ocr(db,CONFIG,folder)


def align_fields(source,target):
    """Align structural slots only if keys, dimensions and numeric content agree."""
    aligned=defaultdict(set)
    def walk(x,y):
        if isinstance(x,list):
            assert isinstance(y,list) and len(x)==len(y)
            for l,r in zip(x,y,strict=True):
                walk(l,r)
        elif isinstance(x,dict):
            assert isinstance(y,dict) and x.keys()==y.keys()
            for k,v in x.items():
                walk(v,y[k])
        elif isinstance(x,str) and not x.isdigit():
            assert isinstance(y,str) and not y.isdigit()
            aligned[x.strip().casefold()].add(y.strip())
        else:
            assert x==y
    walk(source,target)
    return aligned


def proxy(r,t,charts):
    table=align_fields(charts[r["id"]],charts[t["id"]])
    out={}
    for n in r["refs"]:
        choices=table[n.casefold()]
        if len(choices)!=1:
            raise ValueError(f"Ambiguous reference {r['id']}: {n!r} -> {choices}")
        out[n]=next(iter(choices))
    return out


def pairs(rows):
    for r in rows:
        for t in rows:
            if r["item"]==t["item"] and r["lang"]!=t["lang"]:
                yield r,t


def verify_proxy():
    rows=sample()
    charts={r["id"]:pe.chart(r)["chart_data"] for r in rows}
    count=Counter()
    for r,t in pairs(rows):
        refs=proxy(r,t,charts)
        count["pairs"]+=1
        count["all"]+=len(refs)
        count["same"]+=sum(w.norm(s)==w.norm(y) for s,y in refs.items())
    print(count)


def rank(names,labels,vectors):
    import numpy as np
    choices=sorted(labels.values())
    if not choices:
        return {}
    mat=np.stack([vectors[t] for t in choices])
    out={}
    for n in names:
        scores=mat @ vectors[n]
        order=np.argsort(-scores,kind="stable")
        i=order[0]
        j=order[1] if len(order)>1 else None
        out[n]=dict(best=choices[i],score=float(scores[i]),
                    runner=choices[j] if j is not None else None,
                    gap=float(scores[i])-float(scores[j]) if j is not None else None)
    return out


def diagnose(r,t,refs,labels,names,vectors,arm):
    row=dict(question_stem=r["question"],options={k:k for k in "ABCD"})
    res=w.rewrite(row,names,labels,vectors,.10)
    relaxed=w.rewrite(row,names,labels,vectors,None)
    def changes(v):
        return {e["text"]:e["replacement"] for e in v["edits"]}
    edits,unfiltered=changes(res),changes(relaxed)
    ranked=rank(names,labels,vectors)
    def span(n):
        start=r["question"].find(n)
        return start,start+len(n)
    def contains(n,m):
        a1,b1=span(n)
        a2,b2=span(m)
        return (a1<=a2 and b1>=b2) or (a2<=a1 and b2>=b1)
    hits=[]
    for n,y in refs.items():
        # Inspect imprecise boundaries without conflating them with exact rewrites.
        near=[m for m in names if contains(n,m)]
        name=n if n in names else near[0] if len(near)==1 and sum(contains(x,near[0]) for x in refs)==1 else None
        rec=ranked.get(name,{})
        target=w.norm(y)
        def correct(value):
            return bool(value) and w.norm(value)==target
        raw=rec.get("best")
        gap=rec.get("gap")
        low=gap is not None and gap<.10
        hit=correct(raw)
        applied=name in edits
        if name is None:
            status="missing"
        elif name in edits:
            status="aligned" if correct(edits[name]) else "different"
        elif w.norm(name) in labels:
            status="source_present"
        elif low:
            status="gap"
        elif not labels:
            status="empty"
        else:
            status="validation"
        hits.append(dict(source=n,target=y,needed=w.norm(n)!=target,available=target in labels,
                         folded=target.casefold() in {k.casefold() for k in labels},
                         partial=target not in labels and any(target in k or (k in target and len(k)>=2) for k in labels),
                         kind="exact" if n in names else "boundary" if name else "missing",
                         name=name,status=status,top1=hit,applied=applied,aligned=correct(edits.get(name)),
                         raw_applied=name in unfiltered,raw_aligned=correct(unfiltered.get(name)),**rec))
    return dict(item=r["item"],src=r["lang"],dst=t["lang"],id=r["id"],arm=arm,
                original=r["question"],stem=res["question_stem"],edits=edits,holds=res["abstentions"],
                no_margin=unfiltered,hits=hits)


def match():
    rows=sample()
    inventories=pe.saved(OUT,"ocr")
    assert {r["id"] for r in rows}==set(inventories)
    print(Counter(x["status"] for x in inventories.values()))
    assert all(x["gpu_provenance"]["detector_gpu"] and x["gpu_provenance"]["recognizer_gpu"]
               for x in inventories.values())
    assert q.read_json(pe.OUT/"plan.json")["spec"]==CONFIG["extractor"]
    assert all(x["status"] in ("success","empty") for x in inventories.values())
    labels={k:w.inventory_labels(v["visible_strings"]) for k,v in inventories.items()}
    arms={arm:{k:rec["referents"] for k,rec in pe.saved(pe.OUT,arm).items()} for arm in pe.prompts()}
    arms["ref_span"]={r["id"]:r["refs"] for r in rows}
    assert all(v.keys()==labels.keys() for v in arms.values())
    texts={s for d in labels.values() for s in d.values()}
    texts.update(n for arm in arms.values() for names in arm.values() for n in names)
    assert CONFIG["embedding"]==p.cb.SPECS["labse"]
    vectors=p.vectors(OUT,"labse",texts,False)
    charts={r["id"]:pe.chart(r)["chart_data"] for r in rows}
    results=[]
    for r,t in pairs(rows):
        refs=proxy(r,t,charts)
        for arm,records in arms.items():
            results.append(diagnose(r,t,refs,labels[t["id"]],records[r["id"]],vectors,arm))
    assert len(results)==2880
    p.store_gzip(OUT/"outputs.jsonl.gz",results)


def measures(rows):
    hits=[h for r in rows for h in r["hits"] if h["needed"]]
    exact=[h for h in hits if h["kind"]=="exact"]
    boundary=[h for h in hits if h["kind"]=="boundary"]
    add=[h for h in hits if h["raw_applied"] and not h["applied"]]
    lost=[h for h in hits if h["applied"] and not h["raw_applied"]]
    unmatched=[r for r in rows if not r["hits"]]
    required=[r for r in rows if any(h["needed"] for h in r["hits"])]
    def complete(row):
        targets={h["source"]:w.norm(h["target"]) for h in row["hits"] if h["needed"]}
        return targets=={k:w.norm(v) for k,v in row["edits"].items()}
    return dict(questions_needing_change=len(required),complete_edits=sum(map(complete,required)),
                other_edits=sum(any(n not in {h["name"] for h in r["hits"]} for n in r["edits"]) for r in rows),
                rows=len(rows),changed=sum(r["stem"]!=r["original"] for r in rows),
                no_proxy=len(unmatched),changed_no_proxy=sum(r["stem"]!=r["original"] for r in unmatched),
                edits=sum(len(r["edits"]) for r in rows),all_needed=len(hits),
                available=sum(h["available"] for h in hits),folded=sum(h["folded"] for h in hits),
                partial=sum(h["partial"] for h in hits),missing=len(hits)-len(exact)-len(boundary),
                exact=len(exact),eligible=sum(h["available"] for h in exact),
                top1=sum(h["top1"] for h in exact),
                gap_good=sum(h["top1"] and h["status"]=="gap" for h in exact),
                gap_bad=sum(not h["top1"] and h["status"]=="gap" for h in exact),
                exact_status=Counter(h["status"] for h in exact),
                exact_correct=sum(h["aligned"] for h in exact),
                exact_applied=sum(h["applied"] for h in exact),
                boundary=len(boundary),boundary_available=sum(h["available"] for h in boundary),
                boundary_top1=sum(h["top1"] for h in boundary),
                boundary_correct=sum(h["aligned"] for h in boundary),
                boundary_applied=sum(h["applied"] for h in boundary),
                lost_no_margin=len(lost),extra_no_margin=len(add),correct_extra=sum(h["raw_aligned"] for h in add),
                raw_exact_correct=sum(h["raw_aligned"] for h in exact),
                raw_exact_applied=sum(h["raw_applied"] for h in exact))


def score():
    rows=p.oi.read_rows(OUT/"outputs.jsonl.gz")
    sources={r["id"]:r for r in sample()}
    assert len(rows)==len({(r["id"],r["dst"],r["arm"]) for r in rows})==2880
    for r in rows:
        assert r["src"]!=r["dst"] and r["original"]==sources[r["id"]]["question"]
        row=dict(question_stem=r["original"],options={k:k for k in "ABCD"})
        assert p.with_edits(row,list(r["edits"]),list(r["edits"].values()))==r["stem"]
        for h in r["hits"]:
            if h["applied"]:
                assert h["best"]==r["edits"][h["name"]]
                assert h["gap"] is None or h["gap"]>=.10
    report={}
    for arm in ("gui","chart","ref_span"):
        sub=[r for r in rows if r["arm"]==arm]
        assert len(sub)==960
        report[arm]={"all":measures(sub)}
        print(arm,report[arm]["all"])
        for key in ("src","dst"):
            for lang in pe.LANGS:
                report[arm][key+"_"+lang]=measures([r for r in sub if r[key]==lang])
    import numpy as np
    paired=defaultdict(Counter)
    for r in rows:
        c=paired[r["item"]]
        for h in r["hits"]:
            if not h["needed"]:
                continue
            c["count"]+=int(r["arm"]=="chart")
            c[r["arm"]]+=int(h["kind"]=="exact" and h["aligned"])
    arr=np.array([[c["count"],c["chart"]-c["gui"]] for c in paired.values() if c["count"]])
    boot=arr[np.random.default_rng(20261222).integers(len(arr),size=(10000,len(arr)))].sum(1)
    report["paired"]=dict(items=len(arr),delta_pp=100*arr[:,1].sum()/arr[:,0].sum(),
                          ci_pp=np.percentile(100*boot[:,1]/boot[:,0],[2.5,97.5]).tolist())
    print(report["paired"])
    a.write_json(OUT/"metrics.json",report)


if __name__=="__main__":
    import sys
    dict(images=images,ocr=ocr,match=match,score=score)[sys.argv[1]]()
