"""Small PolyChartQA source-only pilot. No OCR, answers, or chart data sent to Gemma."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import html
import json
import os
import re
import sqlite3
import sys
import time

from . import archive as a, additional_prep as p, qgo_baseline as q
CONFIG = q.read_json(a.ROOT/"followup_rel_4lang/artifacts/mpr_gui_6x6_margin010_20261201/inputs/manifest.json")["config"]
from .diagnostics import mappings, stem_spans

OUT = a.ARTIFACTS/"poly_extract_v1"
REV = "b0fd2772f586fb3ca0d11f13171117c314b6f0ed"
BASE = f"https://huggingface.co/datasets/Mike33/PolyChartQA/resolve/{REV}/PolyChartQA-Test"
LANGS = ("en","fr","ja","ru","zh")
SPEC = CONFIG["extractor"]


def get(path,dest):
    import requests
    if not dest.exists():
        dest.parent.mkdir(parents=True,exist_ok=True)
        for attempt in range(4):
            try:
                res=requests.get(f"{BASE}/{path}",timeout=40)
                res.raise_for_status()
                if path.endswith("jsonl"):
                    for line in res.content.splitlines():
                        json.loads(line)
                else:
                    json.loads(res.content)
                temp = dest.with_suffix(".tmp")
                temp.write_bytes(res.content)
                temp.replace(dest)
                break
            except (ValueError,requests.RequestException):
                if attempt==3:
                    raise
                time.sleep(2**attempt)
    return dest


def sample():
    tables=[]
    for lang in LANGS:
        qa=get(f"{lang}/qa/annotations.jsonl",OUT/"qa"/(lang+".jsonl"))
        d=defaultdict(list)
        for line in qa.read_bytes().splitlines():
            x=json.loads(line)
            d[x["qa_id" if lang=="en" else "matched_en_qa_id"]].append(x)
        tables.append(d)
    found=defaultdict(list)
    for k in set.intersection(*(set(t) for t in tables)):
        if not all(len(t[k])==1 for t in tables):
            continue
        rows=[t[k][0] for t in tables]
        en=rows[0]
        if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?%?",str(en["label"])):
            continue
        if len({(x["imgname"],str(x["label"])) for x in rows})!=1:
            continue
        assert all(x["matched_en_query"]==en["query"] and x["matched_en_label"]==en["label"] for x in rows[1:])
        found[en["qa_level"]].append(rows)
    assert sum(map(len,found.values()))==621
    used=set()
    for level,n in [("Retrieval",24),("Arithmetic",18),("Comparison",6)]:
        for rows in sorted(found[level],key=lambda r:p.digest([20261222,r[0]["qa_id"]])):
            image=rows[0]["imgname"]
            if image in used:
                continue
            used.add(image)
            for x,lang in zip(rows,LANGS,strict=True):
                assert x["language"]==lang and Path(image).name==image
                yield dict(item=rows[0]["qa_id"],level=level,lang=lang,id=x["qa_id"],
                           image=image,question=x["query"])
            n-=1
            if not n:
                break
        assert n==0


def chart(row):
    name=Path(row["image"]).stem+".json"
    return json.loads(get(f"{row['lang']}/json/{name}",OUT/"charts"/row["lang"]/name).read_bytes())


def prepare():
    rows=list(sample())
    print("Selected",len(rows),flush=True)
    with ThreadPoolExecutor(3) as pool:
        for i,_ in enumerate(pool.map(chart,rows),1):
            if i%40==0:
                print("Downloaded chart annotations",i,flush=True)


def candidates(doc):
    """Structured strings only, excluding titles, annotations, years and quantities."""
    def strings(x):
        if isinstance(x,str):
            yield x
        if isinstance(x,list):
            for child in x:
                yield from strings(child)
        if isinstance(x,dict):
            for key,child in x.items():
                if key.lower() not in {"color","colors","data_labels","unit","units","style"}:
                    yield from strings(child)
    texts=doc.get("texts") or {}
    fields=[doc["chart_data"],texts.get("legend_labels"),texts.get("category_labels")]
    labels=set()
    for s in strings(fields):
        s=html.unescape(re.sub("<[^>]+>"," ",s)).strip()
        if not s or any(c.isdigit() for c in s) or not any(c.isalpha() for c in s):
            continue
        labels.add(s)
    return sorted(labels)


def references(row,labels):
    """Longest non-overlapping literal matches, with original question spelling."""
    text=row["question"]
    spans=[]
    for s in sorted(labels,key=lambda t:(-len(t),t)):
        pat=re.escape(s)
        if row["lang"] not in ("ja","zh"):
            pat=r"(?<!\w)"+pat+r"(?!\w)"
        flags=0 if s.isupper() and len(s)<=3 else re.I
        for m in re.finditer(pat,text,flags):
            if not any(m.start()<j and i<m.end() for i,j in spans):
                spans.append(m.span())
    return list(dict.fromkeys(text[i:j] for i,j in sorted(spans)))


def prompts():
    old=SPEC["prompt"]
    new=("A chart name is the actual written name of a category, series, legend entry, "
         "axis label or named entity in a chart. "+old.split(". ",1)[1]).replace("in the stem alone","in the question alone")
    assert new!=old
    return {"gui":old,"chart":new}


def freeze():
    rows=list(sample())
    for r in rows:
        labels=candidates(chart(r))
        r.update(candidates=labels,refs=references(r,labels))
    assert len(rows)==len({r["id"] for r in rows})==240
    p.store_gzip(OUT/"sample.jsonl.gz",rows)
    plan=dict(revision=REV, hash=q.file_hash(OUT/"sample.jsonl.gz"),spec=SPEC,prompts=prompts(),batch=1)
    lock=OUT/"plan.json"
    if lock.exists() and q.read_json(lock)!=plan:
        raise ValueError("Pilot contract changed")
    a.write_json(lock,plan)
    print("Sample rows, rows with labels, names:",len(rows),sum(bool(r['refs']) for r in rows),
          sum(len(r['refs']) for r in rows))
    return rows


def infer(root=OUT, rows=None, variants=None):
    from .additional_models import text_generator
    from .phase_b_extract import timed_batch
    from .phase_b import check_space
    from huggingface_hub import snapshot_download
    rows=freeze() if rows is None else rows
    with p.journal(root) as db:
        pending=[]
        for key,prompt in (variants or prompts()).items():
            done=p.records(db,key)
            assert done.keys() <= {r["id"] for r in rows}
            pending.extend((key,dict(SPEC,prompt=prompt),r) for r in rows if r["id"] not in done)
        if not pending:
            return
        check_space()
        # Deliberately use the persistent HF snapshot, outside automatic stage cleanup.
        path=Path(snapshot_download(SPEC["model_id"],revision=SPEC["revision"],local_files_only=True))
        if path.name != SPEC["revision"] or not path.is_relative_to(Path(os.environ["HF_HUB_CACHE"])):
            raise ValueError("Unexpected checkpoint")
        generate=text_generator(SPEC,path)
        for i,(key,spec,r) in enumerate(pending):
            if i%20==0:
                print(key,i,"/",len(pending),flush=True)
                check_space(4)
            payload=dict(source_language=r["lang"],question_stem=r["question"])
            result,sec=timed_batch(generate,spec,[payload])
            p.save(db,key,{r["id"]:dict(result[0],seconds=sec)})
        print("Completed extraction, retained",path)


def saved(root,stage):
    with closing(sqlite3.connect(f"file:{root}/journal.sqlite?mode=ro",uri=True)) as db:
        return p.records(db,stage)


def previous():
    refs=mappings()
    mpr=saved(p.oi.OCR_RUN,"extract")
    for split in ("main","heldout"):
        seen=set()
        for row in a.inputs(split).values():
            item,lang=row["parallel_id"],row["source_language"]
            if (item,lang) in seen:
                continue
            seen.add((item,lang))
            text=row["question_stem"]
            spans=stem_spans(refs[item],lang)
            assert all(text[s["start"]:s["end"]]==s["text"] for s in spans)
            rec=mpr[p.digest(p.source_payload(row))]
            yield dict(item=item,lang=lang,split=split,question=text,refs=[s["text"] for s in spans],
                       names=rec["referents"])
    root=a.ARTIFACTS/"ugif_v1"
    assert q.read_json(root/"contract.json")["config"]["extractor"]==SPEC
    lang=saved(root,"language")
    for row in p.oi.read_rows(root/"items.jsonl.gz"):
        rec=lang[p.digest(p.source_payload(row))]["extract"]
        yield dict(item=row["parallel_id"],lang=row["source_language"],split="ugif",
                   question=row["question_stem"],refs=row["source"],names=rec["referents"])


def metrics(rows):
    hits=total=extra=all_found=positive=any_found=0
    for r in rows:
        gold=set(r["refs"])
        found=set(r["names"])
        hits+=len(gold&found)
        total+=len(gold)
        extra+=len(found-gold)
        all_found+=bool(gold) and gold<=found
        positive+=bool(gold)
        any_found+=bool(found)
    return dict(n=len(rows),positive=positive,hits=hits,needed=total,
                recall=round(100*hits/total,2) if total else None,all_found=all_found,
                extra=extra,nonempty=any_found)


def is_quoted(r):
    return bool(r["refs"]) and all(any(left+name+right in r["question"] for left,right in p.w.QUOTES)
                                    for name in r["refs"])


def breakdown(rows):
    filters={"all":rows, "common4":[r for r in rows if r["lang"] in ("ja","zh","fr","ru")],
             "quoted":[r for r in rows if is_quoted(r)],
             "not_all_quoted":[r for r in rows if r["refs"] and not is_quoted(r)],
             "single":[r for r in rows if len(set(r["refs"]))==1],
             "multiple":[r for r in rows if len(set(r["refs"]))>1],
             "no_proxy":[r for r in rows if not r["refs"]]}
    for k in ("lang","level"):
        for val in sorted({r[k] for r in rows if k in r}):
            filters[val]=[r for r in rows if r[k]==val]
    report={key:metrics(sub) for key,sub in filters.items() if sub}
    for scope,sub in (("all",rows),("common4",filters["common4"])):
        for quoted in (False,True):
            refs=[(n,r) for r in sub for n in set(r["refs"])
                  if any(l+n+z in r["question"] for l,z in p.w.QUOTES)==quoted]
            if refs:
                hits=sum(n in r["names"] for n,r in refs)
                report[f"{scope}_quote_{quoted}"]=dict(hits=hits,needed=len(refs),
                                                        recall=round(100*hits/len(refs),2))
    return report


def score():
    import numpy as np
    rows=freeze()
    baseline=list(previous())
    results={k:breakdown([r for r in baseline if r["split"] in splits])
             for k,splits in {"main":["main"],"heldout":["heldout"],"MPR":["main","heldout"],
                              "UGIF":["ugif"]}.items()}
    outputs={}
    for key in prompts():
        records=saved(OUT,key)
        assert set(records)=={r["id"] for r in rows}
        outputs[key]=[dict(r,names=records[r["id"]]["referents"]) for r in rows]
        results[key]=dict(breakdown(outputs[key]), parse_failed=sum(x["parse_failed"] for x in records.values()),
                          retries=sum(len(x["calls"])>1 for x in records.values()),
                          seconds=sum(x["seconds"] for x in records.values()))
        complete=Counter(r["item"] for r in rows if r["refs"])
        results[key]["all_five_proxy"]=metrics([r for r in outputs[key] if complete[r["item"]]==5])
        candidates_all=[name for row in outputs[key] for name in row["names"]]
        results[key]["outputs"]=dict(count=len(candidates_all),
            digits=sum(any(c.isdigit() for c in name) for name in candidates_all),
            no_letters=sum(not any(c.isalpha() for c in name) for name in candidates_all))
        failure=Counter()
        for r in outputs[key]:
            for n in set(r["refs"])-set(r["names"]):
                if not r["names"]:
                    failure["empty"]+=1
                elif any(n in t or t in n for t in r["names"]):
                    failure["boundary"]+=1
                else:
                    failure["other"]+=1
        results[key]["failure"]=dict(failure)
    groups=defaultdict(Counter)
    cases=[]
    for l,r in zip(outputs["gui"],outputs["chart"],strict=True):
        assert l["id"]==r["id"]
        ref,gui,chart_names=map(set,(l["refs"],l["names"],r["names"]))
        groups[l["item"]].update(total=len(ref),both=len(ref & gui & chart_names),
                                gui_only=len((ref & gui)-chart_names),
                                chart_only=len((ref & chart_names)-gui),neither=len(ref-gui-chart_names))
        cases.append(dict(id=l["id"],question=l["question"],refs=l["refs"],gui=l["names"],chart=r["names"]))
    table=np.array([[v["chart_only"]-v["gui_only"],v["total"]] for v in groups.values() if v["total"]])
    assert len(table)>0
    boot=table[np.random.default_rng(20261222).integers(0,len(table),(10000,len(table)))].sum(1)
    results["paired"]=dict(sum(groups.values(),Counter()),items=len(table),
                            ci_pp=np.percentile(100*boot[:,0]/boot[:,1],[2.5,97.5]).tolist())
    p.store_gzip(OUT/"review.jsonl.gz",cases)
    a.write_json(OUT/"results.json",results)
    for k,v in results.items():
        print(k,v.get("all",v))
    print("Both prompts share the same partial labels. Extra outputs are not verified false positives.")


if __name__=="__main__":
    if sys.argv[1]=="all":
        prepare()
        infer()
        score()
    else:
        {"prepare":prepare,"freeze":freeze,"infer":infer,"score":score}[sys.argv[1]]()
