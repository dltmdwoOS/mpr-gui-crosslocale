"""Offline evidence checks and exploratory, paired item-cluster contrasts."""
import csv
import gzip
import json
import subprocess
from collections import defaultdict
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
ART = REPORTS.parents[1] / "artifacts"
REV = "e312f66fd906d40cb456f36c24887cb3caa161d9"
PREFIX = "followup_20261115_20261128/analysis_6lang_20261116"


def controlled():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=HERE, text=True)
    out = {}
    common = None
    for path in git("ls-tree", "--full-tree", "--name-only", REV+":"+PREFIX).splitlines():
        if not (path.startswith("out_") and path.endswith("_full6")):
            continue
        prefix = f"{REV}:{PREFIX}/{path}/"
        data = json.loads(git("show", prefix+"results.json"))
        assert data["precheck"]["passed"]
        rows = list(csv.DictReader(git("show", prefix+"expA_analyze/glmm_rows.csv").splitlines()))
        ids = {(r["pair"],r["condition"]) for r in rows}
        assert len(ids)==len(rows)==4736*3 and len({r["item"] for r in rows})==158
        if common is None:
            common = ids
        assert ids==common
        s = json.loads(git("show",prefix+"expA_analyze/summary.json"))["sets"]["primary_full|generation_correct"]
        for arm in "OTR":
            items=defaultdict(list)
            for row in rows:
                if row["condition"]==arm:
                    items[row["item"]].append(int(row["correct"]))
            scores=[np.mean(v) for v in items.values()]
            assert len(scores)==158 and abs(100*np.mean(scores)-s["acc"][arm])<1e-6
        rel = data["rel"]["generation_correct"]
        out[data["model_key"]] = dict(accuracy=s["acc"],R_T=s["R_minus_T"],
            orcf=rel["all6"]["dependent"],no_th=rel["noTH_both"]["dependent"])
    assert len(out)==7
    return out


def contrast(rows):
    # Resample the same semantic item for every model and direction together.
    rng = np.random.default_rng(20261109)
    bootstrap, estimate = {}, {}
    for dep in ("dependent","independent"):
        cells=defaultdict(list)
        for item,group,delta in rows:
            if group==dep:
                cells[item].append(delta)
        sizes,sums=np.array([(len(v),sum(v)) for _,v in sorted(cells.items())]).T
        assert len(cells)>0
        ix=rng.integers(len(sizes),size=(10000,len(sizes)))
        bootstrap[dep]=100*sums[ix].sum(1)/sizes[ix].sum(1)
        estimate[dep]=dict(n=int(sizes.sum()),items=len(cells),pp=100*sums.sum()/sizes.sum(),
                           ci=np.percentile(bootstrap[dep],[2.5,97.5]).tolist())
    estimate["interaction"]=dict(pp=estimate["dependent"]["pp"]-estimate["independent"]["pp"],
        ci=np.percentile(bootstrap["dependent"]-bootstrap["independent"],[2.5,97.5]).tolist())
    return estimate


def rel():
    table=defaultdict(dict)
    with gzip.open(ART/"mpr_gui_rel_margin010_20261201/paired_outcomes.csv.gz","rt") as f:
        for x in csv.DictReader(f):
            if x["population"]!="REL_6x6":
                continue
            k=(x["parallel_id"],x["source_language"],x["gui_language"],x["text_dependency"])
            arm=table[x["model"]].setdefault(k,{})
            assert x["condition"] not in arm
            arm[x["condition"]]=int(x["generated_correct"])
    shared=None
    full={}
    for model,rows in table.items():
        assert len(rows)==13176
        valid={k for k,v in rows.items() if "REL_O" in v}
        shared=valid if shared is None else shared & valid
        delta=[rows[k]["Current"]-rows[k]["REL_O"] for k in valid]
        full[model]=dict(n=len(valid),net=sum(delta),pp=100*sum(delta)/len(delta))
    assert len(full)==7 and len(shared)==11676
    def pooled(keys):
        return [(k[0],k[3],sum(t[k]["Current"]-t[k]["REL_O"] for t in table.values())/7)
                for k in sorted(keys)]
    mismatch=sorted(k for k in shared if k[1]!=k[2])
    cross=pooled(mismatch)
    assert len(cross)==10947
    model_effects={model:100*np.mean([rows[k]["Current"]-rows[k]["REL_O"] for k in mismatch])
                   for model,rows in table.items()}
    return dict(full=full,mean_pp=np.mean([v["pp"] for v in full.values()]),
                common_model_pp=model_effects,no_th=contrast(pooled(k for k in mismatch if "th" not in k[1:3])),
                common_mismatch=contrast(cross),common_mismatch_pp=100*np.mean([x[2] for x in cross]))


def followup():
    both=defaultdict(list)
    out={}
    for model in ("qwen3_vl_8b","internvl35_4b"):
        with gzip.open(REPORTS/"phase_b"/(model+"_heldout.json.gz")) as f:
            data=json.load(f)
        with gzip.open(REPORTS/"review"/model/"correct.json.gz") as f:
            review=json.load(f)
        delta=[]
        for item,src,dst,dep,gold,preds,*_ in data["rows"]:
            scores={arm:int(pred[0]==gold) for arm,pred in zip(data["arms"],preds,strict=True)}
            other=review[f"cross_locale::{item}::q={src}::gui={dst}"]
            assert all(scores[k]==other[k] for k in ("original","proposed"))
            diff=scores["proposed"]-scores["original"]
            delta.append((item,dep,diff))
            both[item,src,dst,dep].append(diff)
        out[model]=contrast(delta)
    assert len(both)==6200 and all(len(v)==2 for v in both.values())
    out["no_th"]=contrast([(k[0],k[3],sum(v)/2) for k,v in both.items() if "th" not in k[1:3]])
    out["mean"]=contrast([(k[0],k[3],sum(v)/2) for k,v in both.items()])
    return out


def ugif():
    out={}
    for path in sorted((REPORTS/"ugif_results").glob("*/outcomes.jsonl.gz")):
        with gzip.open(path) as f:
            rows=list(map(json.loads,f))
        assert len(rows)==len({r["id"] for r in rows})==2664 and len({r["image"] for r in rows})==104
        out[path.parent.name]={k:sum(r["labels"][k]==r["gold"] for r in rows) for k in rows[0]["labels"]}
    assert len(out)==2
    return out


if __name__=="__main__":
    assert __debug__
    print(json.dumps(dict(revision=REV,controlled=controlled(),rel=rel(),followup=followup(),ugif=ugif()),
                     indent=2,allow_nan=False))
