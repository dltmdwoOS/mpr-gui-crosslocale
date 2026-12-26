"""UGIF-derived REL. Model stages are separate processes; all outputs are resumable."""
from collections import Counter
from pathlib import Path
import json
import os
import sys

from . import data
from .data import OUT, build, verify
from ..phase_b_inputs import CONFIG, a, p, q, w, prev
from .. import phase_b as b
from ..phase_b_extract import timed_batch
from ..additional_models import checkpoint, solver_predictor, text_generator
from ...stem_only import pipeline as pp
from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT

MODELS = ("qwen3_vl_8b", "internvl35_4b")
ARMS = ("original", "proposed", "translation", "quoted", "reference", "matched", "masked")
READ = p.oi.read_rows


def lock(path, contract):
    if path.exists():
        if q.read_json(path) != json.loads(json.dumps(contract)):
            raise ValueError(f"Frozen contract changed: {path}")
    else:
        a.write_json(path,contract)


def load(out=OUT):
    meta = q.read_json(out/"dataset.json")
    path = out/"items.jsonl.gz"
    if (meta["code"] != q.file_hash(Path(data.__file__)) or meta["sha"] != q.file_hash(path)
            or meta["preview"] != (out != OUT)):
        raise ValueError("Changed or wrong input split")
    rows = READ(path)
    jobs = {}
    for r in rows:
        verify(r)
        k = p.ocr_key(r)
        if k not in jobs:
            image = Path(r["image_path"])
            if image.resolve().parent != out/"images" or q.file_hash(image) != r["image_sha256"]:
                raise ValueError("Unexpected image")
            jobs[k] = {f:r[f] for f in ("image_path","image_sha256","gui_language")}
    return rows,jobs


def init():
    build()
    rows,jobs = load()
    files = [Path(__file__), Path(w.__file__), Path(p.__file__), Path(pp.__file__),
             Path(timed_batch.__code__.co_filename), Path(text_generator.__code__.co_filename)]
    lock(OUT/"contract.json",dict(inputs=q.file_hash(OUT/"dataset.json"), config=CONFIG,
                                 code={f.name:q.file_hash(f) for f in files}))
    with p.journal(OUT) as db:
        if not p.records(db,"ocr_input"):
            p.save(db,"ocr_input",jobs)
        if p.records(db,"ocr_input") != jobs:
            raise ValueError("OCR job mismatch")
    print(len(rows), "rows,",len(jobs),"images")


def ocr():
    folder = Path(os.environ["XDG_CACHE_HOME"])/CONFIG["ocr"]["model_dir"]
    pp.require_versions(CONFIG["packages"]["ocr"])
    pp.prepare_ocr(pp.ocr_config(CONFIG,folder,{"en"}),True)
    with p.journal(OUT) as db:
        if p.pending(db,"ocr"):
            b.check_space(8)
            w.ocr(db,CONFIG,folder)


def translate(generate,r,names):
    prompt = p.TRANSLATE.format(source=p.NAMES[r["source_language"]],target="English")
    prompt += p.compact({"strings":names})
    raw = []
    if names:
        for suffix in ("","\nReturn only the requested valid JSON object."):
            raw.append(generate([prompt+suffix],512)[0])
            result = p.parse_text(raw[-1],dict(family="t_stem_auto",n=len(names)))
            if result:
                return dict(strings=result,raw=raw,failed=False)
    return dict(strings=names,raw=raw,failed=bool(names))


def source_key(r):
    return p.digest(p.source_payload(r))


def language():
    rows,_ = load()
    spec = CONFIG["extractor"]
    with p.journal(OUT) as db:
        if p.pending(db,"ocr") or not p.records(db,"ocr"):
            raise RuntimeError("Missing OCR")
        done = p.records(db,"language")
        jobs = {source_key(r):p.source_payload(r) for r in rows if source_key(r) not in done}
        if not jobs:
            return
        b.check_space()
        with checkpoint(spec,OUT/"gemma") as path:
            generate = text_generator(spec,path)
            for i,(key,source) in enumerate(jobs.items()):
                if i % 25 == 0:
                    b.check_space(4)
                    print("Gemma",i,"/",len(jobs))
                results,seconds = timed_batch(generate,spec,[source])
                tr = translate(generate,source,results[0]["referents"])
                p.save(db,"language",{key:dict(extract=results[0],translation=tr,seconds=seconds)})


def edits(r,rec,labels,vectors):
    names = rec["extract"]["referents"]
    tr = rec["translation"]
    stem = r["question_stem"]
    row = dict(question_stem=stem,options=r["options"])
    result = w.rewrite(row,names,labels,vectors,.10)
    rule = w.rewrite(row,p.quoted(stem),labels,vectors,.10)
    masked = stem
    for i,name in sorted(enumerate(r["source"]),key=lambda x:-len(x[1])):
        masked = masked.replace(name, f"[{i+1}]")
    texts = dict(original=stem,proposed=result["question_stem"],
                 translation=p.with_edits(row,names,tr["strings"]),quoted=rule["question_stem"],
                 reference=r["reference"],matched=r["matched"],masked=masked)
    # Reference-only diagnostics. No access to these fields in the model calls.
    gold = dict(zip(r["source"],r["target"],strict=True))
    changes = {e["text"]:e["replacement"] for e in result["edits"]}
    counts = dict(rows=1,needed=len(gold), extracted=len(names), found=len(set(names)&gold.keys()),
                  available=sum(w.norm(t) in labels for t in gold.values()),
                  applied=len(changes), correct=sum(w.norm(t)==w.norm(gold[n]) for n,t in changes.items() if n in gold),
                  exact=int(texts["proposed"]==texts["reference"]), changed=int(texts["proposed"]!=stem),
                  extraction_failure=int(rec["extract"]["parse_failed"]), translation_failure=int(tr["failed"]))
    choices = sorted(labels.values())
    counts.update(eligible=0,top1=0)
    if choices:
        import numpy as np
        matrix = np.stack([vectors[t] for t in choices])
        for n,t in gold.items():
            if n in names and w.norm(t) in labels:
                counts["eligible"] += 1
                counts["top1"] += int(w.norm(choices[(matrix @ vectors[n]).argmax()]) == w.norm(t))
    return dict(r,texts=texts,diagnostics=counts,edits=result["edits"],holds=result["abstentions"])


def finish():
    if (OUT/"ready.json").exists():
        ready()
        return
    rows,jobs = load()
    with p.journal(OUT) as db:
        lang,ocr_data = p.records(db,"language"),p.records(db,"ocr")
    if set(jobs)!=set(ocr_data) or any(v["status"] not in ("success","empty") for v in ocr_data.values()):
        raise ValueError("OCR not complete")
    labels = {k:w.inventory_labels(v["visible_strings"]) for k,v in ocr_data.items()}
    required = {s for inv in labels.values() for s in inv.values()}
    for r in rows:
        required.update(lang[source_key(r)]["extract"]["referents"])
        required.update(p.quoted(r["question_stem"]))
    b.check_space(12)
    vectors = p.vectors(OUT,"labse",required,False)
    prepared = [edits(r,lang[source_key(r)],labels[p.ocr_key(r)],vectors) for r in rows]
    p.store_gzip(OUT/"inputs.jsonl.gz",prepared)
    report = {k:dict(sum_counts(sub)) for k,sub in groups(prepared)}
    a.write_json(OUT/"alignment.json",report)
    print(report["all"])
    jobs,_ = batches(prepared)
    print("Unique batches and solver rows per model",len(jobs),sum(map(len,jobs.values())))
    lock(OUT/"ready.json",{f:q.file_hash(OUT/f) for f in ("inputs.jsonl.gz","contract.json","alignment.json")})


def sum_counts(rows):
    result = Counter()
    for r in rows:
        result.update(r["diagnostics"])
    return result


def groups(rows):
    yield "all",rows
    sizes = Counter(r["parallel_id"] for r in rows)
    complete = [r for r in rows if sizes[r["parallel_id"]] == len(data.LANGS)]
    if complete:
        yield "common_five",complete
    for k in ("source_language","quoted","relation"):
        for value in sorted({r[k] for r in rows}):
            yield f"{k}={value}",[r for r in rows if r[k]==value]


def ready():
    meta = q.read_json(OUT/"ready.json")
    if any(q.file_hash(OUT/f)!=v for f,v in meta.items()):
        raise ValueError("Prepared data changed")
    base,_ = load()
    rows = READ(OUT/"inputs.jsonl.gz")
    for r,x in zip(base,rows,strict=True):
        if any(r[k]!=x[k] for k in r) or set(x["texts"])!=set(ARMS):
            raise ValueError("Invalid prepared row")
    return rows


def model_input(r,arm):
    stem = r["texts"][arm]
    question = stem+" "+" ".join(f"{k}: {r['options'][k]}" for k in "ABCD")
    key = p.digest([r["image_sha256"],question])
    return dict(input_id=key,gold_label=r["gold_answer"],question_raw=question,image_paths=[r["image_path"]],
                num_images=1,frame_order="single_image",dimension="rel",
                question_language="en" if arm=="matched" else r["source_language"],gui_language="en")


def batches(rows):
    # Identical complete batches only. Last batch may be shorter.
    jobs,refs = {},{}
    for arm in ARMS:
        for start in range(0,len(rows),4):
            part = rows[start:start+4]
            batch = [model_input(r,arm) for r in part]
            key = p.digest([x["input_id"] for x in batch])
            jobs.setdefault(key,batch)
            for j,r in enumerate(part):
                refs[r["id"],arm] = key,j
    return jobs,refs


def solve(model):
    spec = prev.load_yaml(a.ROOT/"01_code/configs/models"/prev.MODELS[model])
    rows = ready()
    jobs,_ = batches(rows)
    work = OUT/model
    work.mkdir(exist_ok=True)
    lock(work/"contract.json",dict(inputs=q.file_hash(OUT/"ready.json"),spec=spec,
         prompt=ENGLISH_FIXED_PROMPT,batch=4,seed=42,software=prev.software_versions(),
         hardware=prev.hardware_metadata(),code=q.file_hash(Path(__file__))))
    with p.journal(work) as db:
        done = p.records(db,"pred")
        missing = [k for k in jobs if k not in done]
        print(model,"remaining batches",len(missing),"/",len(jobs))
        if not missing:
            return
        b.check_space()
        with checkpoint(spec,work) as path:
            predict = solver_predictor(spec,path)
            for i,key in enumerate(missing):
                if i%25==0:
                    print(model,i,"/",len(missing))
                b.check_space(3)
                outputs = predict(jobs[key])
                records = [dict(input_id=x["input_id"],response=y.raw_output,tokens=y.output_token_count)
                           for x,y in zip(jobs[key],outputs,strict=True)]
                if any(not 0 < v["tokens"] <= 2 for v in records):
                    raise ValueError("Invalid output length")
                p.save(db,"pred",{key:records})


def summarize(rows,results,refs):
    from ..statistics import stats
    labels = {}
    for r in rows:
        values = {}
        for arm in ARMS:
            key,index = refs[r["id"],arm]
            item = results[key][index]
            if item["input_id"] != model_input(r,arm)["input_id"]:
                raise ValueError("Prediction mismatch")
            values[arm] = b.parse_label(item["response"])
        labels[r["id"]] = values
    report = {}
    for name,sub in groups(rows):
        pairs = {r["id"]:r["image_sha256"] for r in sub}
        scores = {r["id"]:[int(labels[r["id"]][k]==r["gold_answer"]) for k in ARMS] for r in sub}
        contrasts = {"V1-O":(1,0),"V1-T":(1,2),"V1-quoted":(1,3),"R-O":(4,0),
                     "R-V1":(4,1),"matched-O":(5,0),"O-masked":(0,6),"R-masked":(4,6)}
        entry = stats(pairs,scores,contrasts)
        entry["n_screens"] = entry.pop("n_items")
        entry["accuracy"] = {k:round(100*n/len(sub),3) for k,n in zip(ARMS,entry["correct"])}
        entry["unparsed"] = {k:sum(labels[i][k] is None for i in pairs) for k in ARMS}
        entry["recovery_regression"] = {c:[sum(v[i]>v[j] for v in scores.values()),
                                         sum(v[i]<v[j] for v in scores.values())]
                                         for c,(i,j) in contrasts.items()}
        report[name] = entry
    return report,labels


def score(model):
    rows = ready()
    jobs,refs = batches(rows)
    work = OUT/model
    if q.read_json(work/"contract.json")["inputs"] != q.file_hash(OUT/"ready.json"):
        raise ValueError("Solver contract mismatch")
    with p.journal(work) as db:
        results = p.records(db,"pred")
    if set(jobs)!=set(results):
        raise RuntimeError(f"{model} incomplete {len(results)}/{len(jobs)}")
    report,labels = summarize(rows,results,refs)
    p.store_gzip(work/"outcomes.jsonl.gz",[dict(id=r["id"],labels=labels[r["id"]],
                    gold=r["gold_answer"],image=r["image_sha256"]) for r in rows])
    a.write_json(work/"results.json",dict(arms=ARMS,groups=report))
    print(model,report["all"])


def check():
    pp.require_versions(CONFIG["packages"]["inference"])
    if CONFIG["embedding"]!=p.cb.SPECS["labse"]:
        raise ValueError("LaBSE contract mismatch")
    for model in MODELS:
        spec = prev.load_yaml(a.ROOT/"01_code/configs/models"/prev.MODELS[model])
        if spec["generation"]["max_new_tokens"]!=2 or spec["prompt_profile"]!="mpr_label_only_v1":
            raise ValueError(model)
    build(True)
    rows,_ = load(OUT/"sample")
    print("Preview checked:",len(rows))


if __name__ == "__main__":
    stage = sys.argv[1]
    if stage in ("solve","score") and sys.argv[2] in MODELS:
        (solve if stage=="solve" else score)(sys.argv[2])
    else:
        dict(check=check,data=init,ocr=ocr,language=language,finish=finish)[stage]()
