"""Review study: internal paired controls and seven-model robustness."""
import csv
import gzip
import re
from collections import defaultdict
from pathlib import Path
import numpy as np

from .phase_b_inputs import OLD, OUT as B, CONFIG, a, p, q, w, prev
from .statistics import stats

OUT = a.ARTIFACTS / "review_v1"
SPLIT = "heldout"
READ = p.oi.read_rows


def family(key):
    return re.sub(r"_?\d+\.[a-z]+$", "", key.lower())


def audit():
    rows = {}
    for split in ["development", SPLIT]:
        rows[split] = READ(B / "qwen3_vl_8b" / split / "outcomes.jsonl.gz")
    path = a.ROOT / "followup_rel_4lang/artifacts/mpr_gui_rel_margin010_20261201/paired_outcomes.csv.gz"
    d = defaultdict(dict)
    meta = {}
    with gzip.open(path, "rt") as f:
        for x in csv.DictReader(f):
            if x["population"] != "REL_6x6" or x["gui_language"] == x["source_language"]:
                continue
            key = x["pair_id"]
            col = d[x["model"], x["condition"]]
            assert key not in col
            col[key] = int(x["generated_correct"])
            meta[key] = x
    models = sorted({m for m, _ in d})
    common = set.intersection(*(set(g) for g in d.values()))
    assert len(models) == 7 and len(common) == 10947
    rng = np.random.default_rng(20261109)

    def effect(keys, ci=True):
        groups = defaultdict(list)
        for k in sorted(keys):
            groups[meta[k]["parallel_id"]].append([d[m, "Current"][k]-d[m, "REL_O"][k] for m in models])
        x = np.array([np.sum(g, axis=0) for g in groups.values()])
        n = np.array(list(map(len, groups.values())))
        point = 100*x.sum(0)/n.sum()
        result = dict(items=len(n), pairs=len(keys), mean_pp=point.mean(), models_pp=dict(zip(models, point)))
        boot = None
        if ci:
            weights = rng.multinomial(len(n), [1/len(n)]*len(n), 10000)
            boot = 100*(weights@x.mean(1))/(weights@n)
            result["ci"] = np.percentile(boot, [2.5, 97.5]).tolist()
        return result, boot

    report = {}
    dev, held = [[x["meta"] for x in v] for v in rows.values()]
    assert not {r["image_sha256"] for r in dev} & {r["image_sha256"] for r in held}
    seen = {family(r["parallel_id"]) for r in dev}
    report["heldout_seen_family"] = sum(family(r["parallel_id"]) in seen for r in held)
    for name, keys in [("common", common), ("dev", {x["pair_id"] for x in dev}),
                       ("heldout", {x["pair_id"] for x in held})]:
        assert keys <= common
        res = report[name] = effect(keys)[0]
        res["leave_language_out"] = {
            lang: effect([k for k in keys if lang not in (meta[k]["source_language"],meta[k]["gui_language"])])[0]
            for lang in sorted({meta[k]["source_language"] for k in keys})}
        res["leave_family_out"] = {
            app: effect([k for k in keys if family(meta[k]["parallel_id"]) != app], False)[0]
            for app in sorted({family(meta[k]["parallel_id"]) for k in keys})}
        if name != "dev":
            (dep, x), (ind, y) = [effect([k for k in keys if meta[k]["text_dependency"] == t])
                                  for t in ("dependent", "independent")]
            res.update(dependent=dep, independent=ind, interaction_pp=dep["mean_pp"]-ind["mean_pp"],
                       interaction_ci=np.percentile(x-y,[2.5,97.5]).tolist())
    a.write_json(OUT / "audit.json", report)


def prepare(vectors):
    OUT.mkdir(parents=True, exist_ok=True)
    bundle, _, held, dev, extracted, inventories, _, config = p.load_data()
    assert config == CONFIG
    original, frozen = [READ(OLD / SPLIT / (arm+".jsonl.gz")) for arm in ("original","proposed")]
    assert len(held) == len(original) == 6200
    labels = {k: w.inventory_labels(v["visible_strings"]) for k,v in inventories.items()}
    pool = defaultdict(dict)
    for row in dev + held:
        pool[row["gui_language"]][p.ocr_key(row)] = row
    arms = {"other_family": [], "same_family": []}
    donors = {}
    log = []
    def spans(x):
        return sorted((e["start"], e["end"]) for e in x["edits"])

    for row, orig, base in zip(held, original, frozen, strict=True):
        assert row["pair_id"] == orig["pair_id"] == base["pair_id"]
        key = p.ocr_key(row)
        names = extracted[p.digest(p.source_payload(row))]["referents"]
        def rewrite(k, ns):
            return w.rewrite(row, ns, labels[k], vectors, .10)
        real = rewrite(key,names)
        assert dict(orig, question_raw=real["question"]) == base
        rec = dict(pair=orig["pair_id"], real=key, n=len(labels[key]), edited=len(real["edits"]))
        for arm in arms:
            cache_key = (arm,key)
            if cache_key not in donors:
                # Assign once per image without conditioning on a question, label or prediction.
                choices = [k for k,r in pool[row["gui_language"]].items()
                           if r["image_sha256"] != row["image_sha256"]
                           and r["parallel_id"] != row["parallel_id"]
                           and (family(r["parallel_id"]) == family(row["parallel_id"])) == (arm=="same_family")]
                donors[cache_key] = min(choices, key=lambda k: (abs(len(labels[k])-len(labels[key])),
                                           p.digest([20261109,key,k])), default=None)
            target = donors[cache_key]
            result = rewrite(target, names) if target else real
            rec[arm] = dict(donor=target, n=len(labels[target]) if target else None,
                            edits=len(result["edits"]),
                            same_positions=bool(real["edits"]) and spans(real)==spans(result),
                            differing_text=real["question"] != result["question"], shared=sum(
                                w.norm(e["replacement"]) in labels[target] for e in real["edits"]) if target else None)
            arms[arm].append(dict(orig, question_raw=result["question"]))
        log.append(rec)
    assert all(x["other_family"]["donor"] for x in log)
    p.store_gzip(OUT/"donors.jsonl.gz",log)
    for k,v in arms.items():
        p.store_gzip(OUT/(k+".jsonl.gz"),v)
        print(k, "eligible",sum(bool(x[k]["donor"]) for x in log),
              "edited",sum(x!=y for x,y in zip(v,original)), "different from V1",sum(x!=y for x,y in zip(v,frozen)))


def mcq(model, adapter, spec):
    from . import phase_b as b
    from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT
    work = OUT/model
    work.mkdir(exist_ok=True)
    bundle = Path(q.read_json(B/"ready.json")["bundle"])
    inputs = prev.load_localized_inputs(OLD/SPLIT/"original.jsonl.gz",bundle,"original")
    original = READ(OLD/SPLIT/"original.jsonl.gz")
    assert [x["input_id"] for x in inputs] == [r["pair_id"] for r in original]
    def predict(batch):
        b.check_space(3)
        return adapter.generate_batch(batch,"mpr_label_only_v1",spec["generation"],
                                      system_prompt=ENGLISH_FIXED_PROMPT,score_labels=True)
    archived, known, _ = b.restore(model, SPLIT, b.controls(model)[1])
    assert archived == original
    report = {}
    scores = defaultdict(dict)
    # Restore only after checking the complete solver contract.
    for name in ["original","proposed","other_family","same_family"]:
        folder = OLD/SPLIT if name in ("original","proposed") else OUT
        rows = READ(folder/(name+".jsonl.gz"))
        assert all(dict(o,question_raw=r["question_raw"])==r for r,o in zip(rows,original,strict=True))
        keys = prev.batch_keys(rows)
        offsets = [4*i for i,k in enumerate(keys) if k not in known]
        ref = {v["pair_id"]:v for k in keys if k in known for v in known[k]}
        batch = [dict(x,question_raw=r["question_raw"]) for r,x in zip(rows,inputs)]
        print(model,name,"new rows",4*len(offsets))
        vals,_ = b.run_condition(work,name,rows,batch,offsets,predict,2,False,ref)
        for key in keys:
            known.setdefault(key,[vals[k] for k,_ in key])
        for r in rows:
            i = r["pair_id"]
            scores[i][name] = int(b.parse_label(vals[i]["response"])==r["gold_answer"])
    for arm in ("other_family","same_family"):
        donors = READ(OUT/"donors.jsonl.gz")
        items = {x["pair_id"]:x["parallel_id"] for x,y in zip(original,donors,strict=True) if y[arm]["donor"]}
        report[arm] = stats(items,{i:[scores[i][k] for k in ("original","proposed",arm)] for i in items},
                            {"V1-control":(1,2),"control-O":(2,0),"V1-O":(1,0)})
        assert all(x["pair_id"]==y["pair"] for x,y in zip(original,donors,strict=True))
        for field in ("same_positions","differing_text"):
            selected = {d["pair"]:items[d["pair"]] for d in donors if d["pair"] in items and d[arm][field]}
            report[arm][field] = stats(selected,{i:[scores[i][k] for k in ("original","proposed",arm)] for i in selected},
                                        {"V1-control":(1,2)})
        report[arm]["shared_labels"] = sum(d[arm]["shared"] for d in donors if d[arm]["donor"])
        report[arm]["real_labels"] = sum(d["edited"] for d in donors if d[arm]["donor"])
    a.write_json(work/"mcq.json",report)
    a.write_json(work/"correct.json",dict(scores))
