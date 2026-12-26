"""Paired ChartQA pilot. Prompt and image orientation vary independently."""
from pathlib import Path
import sys
import re
import os

from . import poly_match as m
from .poly_match import pe, p, q, a, w, CONFIG

OUT=a.ARTIFACTS/"poly_v2"
PROMPT=pe.prompts()["chart"].split(" No translation")[0]+(
    " Extract only the labels used to identify which entries to look up. "
    "Keep all words of a specific multiword name together. When comparing entries, "
    "leave the shared measure, unit or category description in the sentence. "
    "Keep grammatical particles and possessive endings outside the name. "
    "Skip standalone numbers, dates, percentages and arithmetic operations. "
    "For example, in ‘How do rail and air passenger counts compare in 2019?’ "
    'return {"referents":["rail","air"]}. In ‘What is the largest percentage?’ '
    'return {"referents":[]}. No translation'+pe.prompts()["chart"].split(" No translation")[1])
MODES={"base":(),"cw":("cw",),"ccw":("ccw",),"both":("cw","ccw")}


def extract():
    rows=m.sample()
    plan=dict(prompt=PROMPT,spec=CONFIG["extractor"],sample=q.file_hash(pe.OUT/"sample.jsonl.gz"),
              ocr=CONFIG["ocr"],embedding=CONFIG["embedding"],batch=1,margin=.10)
    lock=OUT/"plan.json"
    if lock.exists():
        assert q.read_json(lock)==plan
    else:
        a.write_json(lock,plan)
    pe.infer(OUT,rows,{"v2":PROMPT})


def rotate():
    from PIL import Image
    jobs={}
    inputs=pe.saved(m.OUT,"ocr_input")
    assert set(inputs)=={r["id"] for r in m.sample()}
    for key,job in inputs.items():
        src=Path(job["image_path"])
        assert q.file_hash(src)==job["image_sha256"]
        with Image.open(src) as im:
            for tag,op in [("cw",Image.Transpose.ROTATE_270),("ccw",Image.Transpose.ROTATE_90)]:
                dest=OUT/(tag+"_"+job["image_sha256"]+".png")
                if not dest.exists():
                    im.transpose(op).save(dest,compress_level=1)
                jobs[tag+key]=dict(job,image_path=str(dest),image_sha256=q.file_hash(dest))
    with p.journal(OUT) as db:
        if not p.records(db,"ocr_input"):
            p.save(db,"ocr_input",jobs)
        assert p.records(db,"ocr_input")==jobs
        m.pp.require_versions(CONFIG["packages"]["ocr"])
        folder=Path(os.environ["XDG_CACHE_HOME"])/CONFIG["ocr"]["model_dir"]
        w.ocr(db,CONFIG,folder)


def pools(rows):
    base=pe.saved(m.OUT,"ocr")
    rot=pe.saved(OUT,"ocr")
    keys={r["id"] for r in rows}
    assert set(base)==keys and set(rot)=={t+k for t in MODES["both"] for k in keys}
    for rec in rot.values():
        assert rec["status"] in ("success","empty")
        assert all(rec["gpu_provenance"][s+"_gpu"] for s in ("detector","recognizer"))
    def combine(k,tags):
        labels=w.inventory_labels(base[k]["visible_strings"])
        for tag in tags:
            for norm,name in w.inventory_labels(rot[tag+k]["visible_strings"]).items():
                labels.setdefault(norm,name)
        return labels
    return {mode:{k:combine(k,tags) for k in keys} for mode,tags in MODES.items()}


def replay(row,record):
    """Only remove one enclosing Markdown JSON fence. Replay original retry order."""
    source=dict(source_language=row["lang"],question_stem=row["question"])
    calls=iter(record["calls"])
    def read(user):
        raw=next(calls)["raw_output"].strip()
        fence=re.fullmatch(r"```(?:json)?\s*\n(.*?)\n\s*```",raw,re.DOTALL|re.I)
        return dict(raw_output=fence[1] if fence else raw)
    return w.extract_referents(source,read,CONFIG["extractor"]["retry"])


def extractors(rows):
    arms={"ref_span":{r["id"]:r["refs"] for r in rows}}
    for arm,root,stage in [("v1",pe.OUT,"chart"),("v2",OUT,"v2")]:
        records=pe.saved(root,stage)
        assert records.keys()==arms["ref_span"].keys()
        arms[arm]={k:v["referents"] for k,v in records.items()}
        normalized={r["id"]:replay(r,records[r["id"]]) for r in rows}
        if arm=="v1":
            assert all(normalized[k]["referents"]==arms[arm][k] for k in records)
        else:
            arms["clean"]={k:v["referents"] for k,v in normalized.items()}
    return arms


def match():
    import shutil
    rows=m.sample()
    labels=pools(rows)
    arms=extractors(rows)
    texts={s for group in labels.values() for d in group.values() for s in d.values()}
    texts.update(n for arm in arms.values() for names in arm.values() for n in names)
    local=OUT/"labse-new.npz"
    if not local.exists():
        shutil.copyfile(m.OUT/local.name,local)
    vectors=p.vectors(OUT,"labse",texts,False)
    charts={r["id"]:pe.chart(r)["chart_data"] for r in rows}
    results=[]
    for r,t in m.pairs(rows):
        refs=m.proxy(r,t,charts)
        for mode,group in labels.items():
            for arm,records in arms.items():
                results.append(m.diagnose(r,t,refs,group[t["id"]],records[r["id"]],vectors,arm+"_"+mode))
    assert len(results)==15360
    p.store_gzip(OUT/"outputs.jsonl.gz",results)


def delta(events):
    import numpy as np
    groups=m.defaultdict(lambda:[0,0,0])
    for item,x,y in events:
        c=groups[item]
        c[0]+=1
        c[1]+=int(y and not x)
        c[2]+=int(x and not y)
    arr=np.array(list(groups.values()))
    boot=arr[np.random.default_rng(20261222).integers(len(arr),size=(10000,len(arr)))].sum(1)
    n,g,l=map(int,arr.sum(0))
    return dict(n=n,gain=g,loss=l,pp=round(100*(g-l)/n,2),
                ci=np.percentile(100*(boot[:,1]-boot[:,2])/boot[:,0],[2.5,97.5]).round(2).tolist())


def compare(left,right):
    def strict(h):
        return h["kind"]=="exact" and h["aligned"]
    def complete(r):
        return {h["source"]:w.norm(h["target"]) for h in r["hits"] if h["needed"]}=={
            k:w.norm(v) for k,v in r["edits"].items()}
    cover,good,full=[],[],[]
    for x,y in zip(left,right,strict=True):
        assert (x["id"],x["dst"])==(y["id"],y["dst"])
        if any(h["needed"] for h in x["hits"]):
            full.append((x["item"],complete(x),complete(y)))
        for h,j in zip(x["hits"],y["hits"],strict=True):
            assert (h["source"],h["target"])==(j["source"],j["target"])
            if h["needed"]:
                cover.append((x["item"],h["available"],j["available"]))
                good.append((x["item"],strict(h),strict(j)))
    return dict(coverage=delta(cover),strict=delta(good),full=delta(full))

def rotation_audit(groups,mode):
    """Separate new OCR matches from competition with old candidates."""
    transitions={}
    changes=[]
    for arm in ("v1","clean","ref_span"):
        counts=m.Counter()
        for x,y in zip(groups[arm+"_base"],groups[arm+"_"+mode],strict=True):
            for h,j in zip(x["hits"],y["hits"],strict=True):
                if not h["needed"]:
                    continue
                assert h["kind"]==j["kind"] and (not h["available"] or j["available"])
                recovered=j["available"] and not h["available"]
                if recovered:
                    counts["new"]+=1
                if h["kind"]!="exact":
                    continue
                if recovered:
                    counts["new_exact"]+=1
                    counts["new_top1"]+=j["top1"]
                    counts["new_applied_correct"]+=j["aligned"]
                if h["aligned"] and not j["aligned"]:
                    counts["lost_"+j["status"]]+=1
                if j["aligned"] and not h["aligned"] and not recovered:
                    counts["other_gained"]+=1
                if recovered or j["aligned"]!=h["aligned"]:
                    changes.append(dict(arm=arm,id=x["id"],dst=x["dst"],old=h,new=j,
                                        original=x["original"],before=x["stem"],after=y["stem"]))
        transitions[arm]=counts
    p.store_gzip(OUT/("rotation_"+mode+".jsonl.gz"),changes)
    return transitions


def score():
    rows=m.sample()
    raw=p.oi.read_rows(OUT/"outputs.jsonl.gz")
    assert len(raw)==len({(r["arm"],r["id"],r["dst"]) for r in raw})==15360
    for r in raw:
        row=dict(question_stem=r["original"],options={k:k for k in "ABCD"})
        assert p.with_edits(row,list(r["edits"]),list(r["edits"].values()))==r["stem"]
        for h in r["hits"]:
            if h["applied"]:
                assert h["best"]==r["edits"][h["name"]]
                assert h["gap"] is None or h["gap"]>=.10
    old=p.oi.read_rows(m.OUT/"outputs.jsonl.gz")
    arms=extractors(rows)
    labels=pools(rows)
    report=dict(extraction={},conditions={},paired={},labels={k:sum(map(len,v.values())) for k,v in labels.items()})
    for arm in ("v1","v2","clean"):
        values=[dict(r,names=arms[arm][r["id"]]) for r in rows]
        report["extraction"][arm]=dict(all=pe.metrics(values),**{
            l:pe.metrics([r for r in values if r["lang"]==l]) for l in pe.LANGS})
        records=pe.saved(OUT,"v2") if arm!="v1" else pe.saved(pe.OUT,"chart")
        if arm=="clean":
            records={r["id"]:dict(replay(r,records[r["id"]]),seconds=records[r["id"]]["seconds"]) for r in rows}
        names=[n for r in values for n in r["names"]]
        report["extraction"][arm].update(
            seconds=sum(x["seconds"] for x in records.values()),
            parse_failed=sum(x["parse_failed"] for x in records.values()),
            retries=sum(len(x["calls"])>1 for x in records.values()),
            outputs=len(names),digits=sum(any(c.isdigit() for c in n) for n in names))
    report["extraction"]["clean_delta"]=delta((r["item"],s in arms["v1"][r["id"]],s in arms["clean"][r["id"]])
                                          for r in rows for s in r["refs"])
    report["ocr_seconds"]={mode:sum(v["runtime_ms"] for k,v in pe.saved(root,"ocr").items()
                              if mode=="base" or k.startswith(mode))/1000
                           for root,mode in [(m.OUT,"base"),(OUT,"cw"),(OUT,"ccw")]}
    report["extraction"]["delta"]=delta((r["item"],s in arms["v1"][r["id"]],s in arms["v2"][r["id"]])
                                          for r in rows for s in r["refs"])
    groups={}
    for arm in arms:
        for mode in MODES:
            key=arm+"_"+mode
            sub=groups[key]=[r for r in raw if r["arm"]==key]
            assert len(sub)==960
            totals=m.measures(sub)
            assert totals["all_needed"]==720
            if mode=="base" and arm in ("v1","ref_span"):
                previous=[r for r in old if r["arm"]==("chart" if arm=="v1" else arm)]
                assert [(r["id"],r["dst"],r["stem"]) for r in previous]==[(r["id"],r["dst"],r["stem"]) for r in sub]
                assert totals==m.measures(previous)
            report["conditions"][key]=dict(all=totals,**{
                l:m.measures([r for r in sub if r["dst"]==l]) for l in pe.LANGS})
            print(key,*[totals[k] for k in ("available","exact","boundary","eligible","top1","exact_correct",
                  "exact_applied","complete_edits","changed_no_proxy","edits")])
    for x,y in [("v1_base","v2_base"),("v1_base","v2_both"),("v1_base","clean_base"),("v1_base","clean_both"),("v1_base","clean_cw"),("v1_cw","clean_cw")]+[
            (arm+"_base",arm+"_"+k) for arm in arms for k in ("cw","ccw","both")]:
        report["paired"][x+"-"+y]=compare(groups[x],groups[y])
    report["rotation_audit"]={mode:rotation_audit(groups,mode) for mode in ("cw","both")}
    a.write_json(OUT/"metrics.json",report)


if __name__=="__main__":
    dict(extract=extract,rotate=rotate,score=score,match=match)[sys.argv[1]]()
