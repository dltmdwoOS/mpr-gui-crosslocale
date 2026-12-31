"""Rebuild the two disjoint-item contrasts directly from the archived answers.

Read-only Python + NumPy. No imports from the selection, scoring or reporting code.
Resample per-item numerators and denominators by indexing the observations directly.
"""
from collections import Counter, defaultdict
from functools import lru_cache
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent / "reviewed"
TABLE = ROOT / "tables"
MODELS = ("qwen3_vl_8b", "qwen3_vl_4b", "internvl35_8b", "internvl35_4b",
          "internvl25_8b", "uitars_15_7b", "minicpm_v45")
DESIGNS = {
    "D-minus-I_R_O": ("dependent", "independent", 1, 0),
    "D-minus-I_C_O": ("dependent", "independent", 2, 0),
    "main-minus-follow_R_T": ("dev", "follow", 2, 1),
}
GROUPS = ("dependent", "independent")


def records(file):
    with gzip.open(ROOT / "predictions" / (file + ".jsonl.gz"), "rt", encoding="utf-8") as data:
        yield from map(json.loads, data)


def table(file, columns):
    source = {}
    with (TABLE / file).open(encoding="utf-8", newline="") as rows:
        for row in csv.DictReader(rows):
            index = tuple(row[k] for k in columns.split())
            assert index not in source, index
            source[index] = row
    return source


@lru_cache(maxsize=12)
def resamples(n, seed):
    return np.random.default_rng(seed).choice(n, size=(10000, n)).astype(np.int32)


def statistic(scores, weighting, order):
    groups = defaultdict(list)
    for key, value in scores.items():
        groups[key.rsplit("::", 2)[0]].append(value)
    items = [groups[k] for k in sorted(groups)]
    top = np.array([sum(g) for g in items], dtype=float)
    bottom = np.array([len(g) for g in items])
    if weighting == "item":
        top /= bottom
        bottom[:] = 1
    draw = resamples(len(items), (20261113 if weighting == "item" else 20261109) + order)
    samples = 100 * top[draw].sum(axis=1) / bottom[draw].sum(axis=1)
    return 100 * top.sum() / bottom.sum(), samples, set(groups)


def digest(keys):
    blob = json.dumps(sorted(keys), separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


def close(row, **expected):
    for column, value in expected.items():
        assert abs(float(row[column]) - value) <= 5.01e-8, (column, row, value)


def compare(row, left, right, weighting="pair", automatic=False):
    a, x, li = statistic(left, weighting, 0)
    b, y, ri = statistic(right, weighting, 1)
    assert li.isdisjoint(ri)
    effect = x - y
    lo, hi = np.percentile(effect, [2.5, 97.5])
    close(row, lo=lo, hi=hi)
    if automatic:
        assert row["keyset"] == digest(set(left) | set(right))
        close(row, dep=a, ind=b, difference=a-b, n=len(left)+len(right))
        return
    assert (row["keys1"], row["keys2"]) == (digest(left), digest(right))
    s = np.sort(effect)
    count = min(s.searchsorted(1e-10, side="right"), len(s)-s.searchsorted(-1e-10))
    p = min(1., (2*count+2)/(1+len(s)))
    close(row, left=a, right=b, delta=a-b, n1=len(left), n2=len(right),
          items1=len(li), items2=len(ri), p=p)
    return p


def cohorts():
    with (ROOT / "primary/audit.jsonl").open(encoding="utf-8") as data:
        audit = {r["pair_id"]: r for r in map(json.loads, data)}
    assert len(audit) == 13176
    for flags in records("inclusion"):
        r = audit[flags["id"]]
        assert (r["group"], r["split"], r["answer"], r["keep"]) == (
            flags["dep"], flags["split"], [flags["gold1"], flags["gold2"]], flags["keep"])
        valid = (r["status_v1"] == "eligible", r["status_v2"] in {"retained", "open_included"})
        assert valid == (flags["eligible1"], flags["eligible2"])
        r["valid"] = valid
        if r["split"] in ("dev", "follow"):
            # The original development comparison kept all items before the T-only
            # duplicate check. The follow-up additionally required O/R eligibility.
            for i, tag in enumerate(("1", "2")):
                duplicated = flags["dup"+tag]
                ok = (i == 0 and r["split"] == "dev") or valid[i]
                r["use"+tag] = (ok and r["group"] == "dependent"
                                and not ("T" in duplicated and "O" not in duplicated))
                assert r["use"+tag] == flags["primary"+tag]
    return audit


def verify(audit):
    slots = defaultdict(dict)
    for key, study, versions, _ in records("slots"):
        r = audit[key]
        if study == "rel":
            tag = r["group"]
            valid = r["valid"]
        elif study in ("expa", "follow"):
            tag = "dev" if study == "expa" else "follow"
            assert r["split"] == tag
            valid = r["use1"], r["use2"]
        else:
            continue
        assert key not in slots[tag]
        slots[tag][key] = (versions, r["answer"], valid)
    summary = table("group_contrasts.csv", "model sample weighting experiment")
    families = defaultdict(list)
    for model in MODELS:
        answers = {}
        for idx, label, *_ in records(model+"_panel"):
            assert idx not in answers
            answers[idx] = label
        for sample in ("v1", "v2", "common_v1", "common_v2"):
            j = int(sample[-1])-1
            for name, (first, second, pos, neg) in DESIGNS.items():
                def values(tag):
                    return {key: int(answers[ids[j][pos]] == truth[j]) - int(answers[ids[j][neg]] == truth[j])
                            for key, (ids, truth, valid) in slots[tag].items()
                            if (all(valid) if sample.startswith("common") else valid[j])}
                left, right = values(first), values(second)
                for rule in ("pair", "item"):
                    row = summary.pop((model, sample, rule, name))
                    p = compare(row, left, right, rule)
                    families[sample, rule].append((p, row))
    assert not summary and len(families) == 8
    for tests in families.values():
        assert len(tests) == 21
        raw = np.asarray([p for p,_ in tests])
        order = raw.argsort()
        adjusted = np.maximum.accumulate(raw[order] * np.arange(21, 0, -1)).clip(max=1)
        for index, value in zip(order, adjusted, strict=True):
            close(tests[index][1], p_holm=value)
    print("Checked 168 group contrasts, 8 Holm families of 21 each.")


def automatic(audit):
    data = defaultdict(dict)
    for model, key, gold, original, edited in records("automatic"):
        assert gold == audit[key]["answer"][0] and key not in data[model]
        data[model][key] = (original, edited)
    baseline = table("dependency_interaction.csv", "model sample group")
    for model in MODELS:
        assert len(data[model]) == len(audit)
        for group in ("full", "mismatch"):
            for sample in ("v1", "common_v1", "v2", "change"):
                result = {tag: {} for tag in GROUPS}
                for key, (original, edited) in data[model].items():
                    r = audit[key]
                    if not original or (sample != "v1" and not r["keep"]):
                        continue
                    _, src, gui = key.rsplit("::", 2)
                    if group == "mismatch" and src == gui:
                        continue
                    old,new = [int(edited[0] == g)-int(original[0] == g) for g in r["answer"]]
                    result[r["group"]][key] = new-old if sample == "change" else new if sample == "v2" else old
                compare(baseline.pop((model, sample, group)), *[result[g] for g in GROUPS], automatic=True)
    assert not baseline
    print("Checked 56 automatic-alignment dependency contrasts.")


def contrasts(study, labels, answer):
    values = [int(x == answer) for x in labels]
    if study in ("D", "I"):
        o, r, c, _ = values
        return {"R_O": r-o, "C_O": c-o}
    if study in ("main", "follow"):
        _, t, r = values
        return {"R_T": r-t}
    if study == "stem":
        o, stem, options, _ = values
        return {"Rstem_O": stem-o, "Ropts_O": options-o}
    if study == "bridge24":
        _, rr, rt, tr, tt = values
        stem, opts = ((rr-tr)+(rt-tt))/2, ((rr-rt)+(tr-tt))/2
        return {"RR_TT": rr-tt, "stem": stem, "options": opts,
                "interaction": (rr-tr)-(rt-tt), "stem_minus_options": stem-opts}
    assert study == "auto_mismatch"
    return {"V1_O": values[1]-values[0]}


def bounds(audit):
    """For every pending case, enumerate the four possible common answer keys."""
    with (ROOT / "primary/review_pending.csv").open(encoding="utf-8") as f:
        issues = {(r["parallel_id"], r["locale"]) for r in csv.DictReader(f)}
    flagged = {pid for pid,_ in issues}
    changed = {k.rsplit("::", 2)[0] for k,r in audit.items() if r["keep"] and r["answer"][0] != r["answer"][1]}
    ids = defaultdict(dict)
    for key, study, v, _ in records("slots"):
        r = audit[key]
        if study == "rel" and r["valid"][1]:
            ids["D" if r["group"]=="dependent" else "I"][key] = v[1]
        elif study == "stem" and r["keep"]:
            ids["stem"][key] = v[1]
        elif study in ("expa", "follow") and r["use2"]:
            ids["main" if study=="expa" else "follow"][key] = v[1]
    auto = defaultdict(dict)
    for model,key,_,orig,edit in records("automatic"):
        _,src,gui = key.rsplit("::",2)
        if orig and src!=gui and audit[key]["keep"]:
            auto[model][key] = [orig[0],edit[0]]
    report = table("pending_bounds.csv", "model experiment contrast subset weight")
    n = len(report)
    assert n == (7*9+2*5)*9*2
    for model in MODELS:
        answers = {idx: label for idx,label,*_ in records(model+"_panel")}
        jobs = {t: {k: [answers[i] for i in index] for k,index in slots.items()} for t,slots in ids.items()}
        jobs["auto_mismatch"] = auto[model]
        if model in ("qwen3_vl_8b", "internvl35_4b"):
            jobs["bridge24"] = {r["id"]: r["v"]["post"][0] for r in records(model+"_bridge24") if r["primary2"]}
            assert jobs["bridge24"].keys() == ids["follow"].keys()
        for t,rows in jobs.items():
            names = {k: k.rsplit("::",2)[0] for k in rows}
            size = Counter(names.values())
            uncertain = {k for k in rows if audit[k]["open"]}
            open_items = {names[k] for k in uncertain}
            scopes = defaultdict(list)
            trials = defaultdict(dict)
            for k,labels in rows.items():
                item,src,gui = k.rsplit("::",2)
                assert src != gui
                scopes["all"].append(k)
                if k not in uncertain:
                    scopes["clear_pair"].append(k)
                if item not in open_items:
                    scopes["clear_item"].append(k)
                if size[item] == 30:
                    scopes["all_30"].append(k)
                    if item not in open_items:
                        scopes["clear_all_30"].append(k)
                if not issues.intersection(((item,src),(item,gui))):
                    scopes["clear_list_pair"].append(k)
                if item not in flagged:
                    scopes["clear_list_item"].append(k)
                    if item not in changed:
                        scopes["clear_list_original_key"].append(k)
                if item not in changed:
                    scopes["without_rekey_item"].append(k)
                actual = contrasts(t, labels, audit[k]["answer"][1])
                possible = [contrasts(t,labels,g) for g in "ABCD"] if k in uncertain else [actual]
                for test,score in actual.items():
                    variants = [d[test] for d in possible]
                    assert score in variants
                    trials[test][k] = (score,min(variants),max(variants))
            for scope,keys in scopes.items():
                tag = digest(keys)
                mult = Counter(names[k] for k in keys)
                divisor = np.array([mult[names[k]] for k in keys])
                for test,values in trials.items():
                    observed = {k: values[k][0] for k in keys}
                    _,lower,upper = np.array([values[k] for k in keys]).T
                    for w in ("pair","item"):
                        r = report.pop((model,t,test,scope,w))
                        assert r["keys"] == tag
                        point,samples,items = statistic(observed,w,0)
                        q1,q2 = np.percentile(samples, [2.5,97.5])
                        def average(arr):
                            return 100*(arr.mean() if w=="pair" else (arr/divisor).sum()/len(mult))
                        close(r, n=len(keys), items=len(items), pending=len(uncertain.intersection(keys)),
                              possible_flips=int((lower!=upper).sum()), estimate=point, lo=q1, hi=q2,
                              arbitrary_key_min=average(lower), arbitrary_key_max=average(upper))
    assert not report
    print(f"Checked {n} sensitivity intervals and common-key bounds.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    rows = cohorts()
    verify(rows)
    automatic(rows)
    bounds(rows)
