"""Offline integrity check and exploratory sensitivity analyses for UGIF v1."""
from collections import Counter
from contextlib import closing
import sqlite3

from . import run as u
from ..statistics import stats


def records(path, stage):
    with closing(sqlite3.connect(f"file:{path}/journal.sqlite?mode=ro", uri=True)) as db:
        return u.p.records(db, stage)


def audit():
    rows = u.ready()
    jobs, refs = u.batches(rows)
    assert len(rows) == len({r["id"] for r in rows}) == 2664
    assert u.q.read_json(u.OUT/"alignment.json") == {
        k:dict(u.sum_counts(sub)) for k,sub in u.groups(rows)}
    lang = records(u.OUT, "language")
    inventory = records(u.OUT, "ocr")
    assert set(lang) == {u.source_key(r) for r in rows}
    assert set(inventory) == {u.p.ocr_key(r) for r in rows}
    stages = Counter()
    def clean(r):
        return set(lang[u.source_key(r)]["extract"]["referents"]) == set(r["source"])
    def normalized(r, arm):
        return u.data.norm(r["texts"][arm]) == u.data.norm(r["reference"])
    for r in rows:
        rec = lang[u.source_key(r)]
        names = rec["extract"]["referents"]
        assert u.p.with_edits(r,names,rec["translation"]["strings"]) == r["texts"]["translation"]
        assert r["reference"] != r["question_stem"]
        labels = u.w.inventory_labels(inventory[u.p.ocr_key(r)]["visible_strings"])
        applied = {e["text"]:e["replacement"] for e in r["edits"]}
        for n,t in zip(r["source"],r["target"],strict=True):
            if n not in names:
                reason = "source_missing"
            elif u.w.norm(t) not in labels:
                reason = "target_missing"
            elif n not in applied:
                reason = "not_applied"
            elif u.w.norm(applied[n]) == u.w.norm(t):
                reason = "aligned"
            else:
                reason = "different"
            stages[reason] += 1
    print("jobs",len(jobs),sum(map(len,jobs.values())),len(lang),len(inventory),stages)
    print("holds",sum((Counter(r["holds"]) for r in rows),Counter()))
    print("exact", {a:sum(r["texts"][a]==r["reference"] for r in rows) for a in u.ARMS})
    print("unquoted rule changes",sum(not r["quoted"] and r["texts"]["quoted"]!=r["question_stem"] for r in rows))
    subsets = {
        "clean":clean,
        "other_extraction":lambda r:not clean(r),
        "settings":lambda r:r["package"]=="com.android.settings",
        "other":lambda r:r["package"]!="com.android.settings",
        "no_ru":lambda r:r["source_language"]!="ru",
        "other_no_ru":lambda r:r["package"]!="com.android.settings" and r["source_language"]!="ru",
        "exact":lambda r:r["diagnostics"]["exact"],
        "changed_other":lambda r:r["diagnostics"]["changed"] and not r["diagnostics"]["exact"],
        "unchanged":lambda r:not r["diagnostics"]["changed"],
    }
    outcomes = []
    for model in u.MODELS:
        root = u.OUT/model
        contract = u.q.read_json(root/"contract.json")
        assert contract["inputs"]==u.q.file_hash(u.OUT/"ready.json")
        assert contract["code"]==u.q.file_hash(u.Path(u.__file__))
        raw = records(root, "pred")
        assert raw.keys()==jobs.keys()
        assert all(len(raw[k])==len(job) and all(0<x["tokens"]<=2 for x in raw[k]) for k,job in jobs.items())
        report,preds = u.summarize(rows,raw,refs)
        assert u.q.read_json(root/"results.json")==dict(arms=list(u.ARMS),groups=report)
        assert u.READ(root/"outcomes.jsonl.gz")==[dict(id=r["id"],labels=preds[r["id"]],
                    gold=r["gold_answer"],image=r["image_sha256"]) for r in rows]
        print(model, "example",preds["a08d566ad8003456e37f485b-above-1-ja"])
        outcomes.append(preds)
        scores = {r["id"]:[int(preds[r["id"]][arm]==r["gold_answer"]) for arm in u.ARMS] for r in rows}
        for k,test in subsets.items():
            pairs = {r["id"]:r["image_sha256"] for r in rows if test(r)}
            s = stats(pairs,scores,{"V-O":(1,0)})
            print(k,s["n_items"],s["n_pairs"],s["correct"][:2],s["effects_pp"]["V-O"])
        for left,right in [("original","proposed"),("original","quoted"),("reference","proposed")]:
            same = [r["id"] for r in rows if r["texts"][left]==r["texts"][right]]
            print("identical",left,right,len(same),sum(preds[i][left]!=preds[i][right] for i in same))
        for k in ("clean","other_extraction"):
            sub = [r for r in rows if subsets[k](r)]
            print(k,len(sub),[sum(scores[r["id"]][j] for r in sub) for j in range(3)],
                  [sum(normalized(r,a) for r in sub) for a in u.ARMS[1:3]])
        for arm in u.ARMS[1:3]:
            j = u.ARMS.index(arm)
            for matched in (True,False):
                sub = [r for r in rows if normalized(r,arm)==matched and r["texts"][arm]!=r["question_stem"]]
                print(arm,"normalized",matched,len(sub),sum(scores[r["id"]][j]-scores[r["id"]][0] for r in sub))
        order = {}
        for r in rows:
            for arm in u.ARMS:
                order.setdefault((r["image_sha256"],r["texts"][arm],tuple(r["options"].items())),preds[r["id"]][arm])
        print("first identical input correct", [sum(order[r["image_sha256"],r["texts"][arm],tuple(r["options"].items())]==r["gold_answer"] for r in rows) for arm in u.ARMS])
    for want in [(False,True),(True,False)]:
        n = 0
        for r in rows:
            if all(tuple(preds[r["id"]][a]==r["gold_answer"] for a in u.ARMS[:2])==want for preds in outcomes):
                if n<2:
                    print(r["id"],r["texts"],r["options"],r["gold_answer"],[[preds[r["id"]][a] for a in u.ARMS[:2]] for preds in outcomes])
                n+=1
        print(want,n)


if __name__=="__main__":
    audit()
