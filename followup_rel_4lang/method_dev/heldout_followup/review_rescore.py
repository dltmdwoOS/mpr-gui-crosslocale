"""Read-only evaluation of archived responses. No inference or reference-based parsing."""
from collections import Counter
import json
import re
import sqlite3
from pathlib import Path

import numpy as np

from .review_solver import ARMS, parse, hit, zoom
from .review_controls import OUT, OLD, READ, a, q

REPORT = Path(__file__).resolve().parents[1] / "reports/review"
MODES = ("strict", "point", "center")


def unique_dict(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate field")
    return dict(pairs)


def decode(text):
    point = parse(text)
    if point is not None:
        return "strict", point
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text.strip(), re.S | re.I)
    try:
        obj = json.loads(match[1] if match else text, object_pairs_hook=unique_dict)
    except ValueError:
        return "invalid", None
    if isinstance(obj, list) and len(obj) == 1:
        obj = obj[0]
    if isinstance(obj, dict):
        keys = set(obj) - {"label"}
        if keys not in ({"point_2d"}, {"bbox_2d"}):
            return "invalid", None
        key = keys.pop()
        obj = obj[key]
        if not isinstance(obj, list) or len(obj) != (2 if key == "point_2d" else 4):
            return "invalid", None
    if isinstance(obj, list) and all(type(v) in (int,float) and 0 <= v <= 1000 for v in obj):
        if len(obj) == 2:
            return "point", [v/1000 for v in obj]
        if len(obj) == 4 and obj[0] < obj[2] and obj[1] < obj[3]:
            return "center", [(obj[0]+obj[2])/2000, (obj[1]+obj[3])/2000]
    return "invalid", None


class View:
    def __init__(self, size, origin=(0,0)):
        self.size, self.origin = size, origin

    @property
    def width(self):
        return self.size[0]

    @property
    def height(self):
        return self.size[1]

    def crop(self, box):
        x,y,r,b = box
        return View((r-x,b-y), (self.origin[0]+x,self.origin[1]+y))


def replay(row, record, mode):
    raw = record["raw"]
    mask = MODES[:MODES.index(mode)+1]
    cache, points, kinds = {}, {}, {}
    for arm in ARMS[:-1]:
        text = row["texts"][arm]
        if text not in cache:
            assert len(raw[arm]) == 1 and raw[arm][0]["size"] == row["size"]
            cache[text] = decode(raw[arm][0]["response"])
        kind, pt = cache[text]
        kinds[arm] = kind
        points[arm] = pt if kind in mask else None
    crops = []
    def original(im):
        call = raw["zoomclick"][len(crops)]
        assert call["size"] == list(im.size)
        crops.append(((im.origin,im.size),call["response"]))
        return parse(call["response"])
    direct = zoom(View(row["size"]), record["points"]["original"], original)
    assert direct == record["points"]["zoomclick"] and len(crops) == len(raw["zoomclick"])
    saved = dict(crops)
    def alternate(im):
        kind, pt = decode(saved[im.origin,im.size])
        return pt if kind in mask else None
    try:
        points["zoomclick"] = zoom(View(row["size"]), points["original"], alternate)
    except KeyError:
        points["zoomclick"] = None  # Missing crop, not an observed failure.
    if mode == "strict":
        assert points == record["points"]
    scores = [hit(points[k],row) for k in ARMS]
    if mode == "strict":
        assert scores == record["correct"]
    return scores, kinds, points["zoomclick"] is not None


def summarize(groups, data, baseline):
    data = np.asarray(data, dtype=int)
    names = ARMS[:data.shape[1]]
    diff = data-data[:,[baseline]]
    labels, ids = np.unique(groups,return_inverse=True)
    totals = np.zeros((len(labels),len(names)+1),dtype=np.int64)
    np.add.at(totals,ids,(np.column_stack((diff,np.ones(len(groups),dtype=int)))))
    rng = np.random.default_rng(20261109)
    draws = []
    for _ in range(100):
        z = totals[rng.integers(len(labels),size=(100,len(labels)))].sum(1)
        draws.append(100*z[:,:-1]/z[:,[-1]])
    ci = np.percentile(np.vstack(draws),[2.5,97.5],axis=0)
    return dict(n=len(data),clusters=len(labels),baseline=names[baseline],arms={
        k:dict(correct=int(data[:,j].sum()),acc=round(100*data[:,j].mean(),3),
               wins=int((diff[:,j]>0).sum()), losses=int((diff[:,j]<0).sum()),
               pp_ci=np.round([100*diff[:,j].mean(),*ci[:,j]],3).tolist())
        for j,k in enumerate(names)})


def diagnose(rows, values):
    """Post-hoc lexical proxy only. Reproduce edits without access to paired labels."""
    from .review_external import OPTIONS, bank, p, w
    with sqlite3.connect((OUT/"journal.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        lang, ocr = (p.records(db,k) for k in ("language","ocr"))
    vectors = bank("labse")
    with np.load(OUT/"labse-new.npz", allow_pickle=False) as z:
        vectors.update(zip(z["texts"].tolist(), z["matrix"], strict=True))
    assert len(lang)==1029 and len(ocr)==754
    groups = {}
    for i,row in enumerate(rows):
        text = row["texts"]
        names = lang[row["id"]]["extract"]["referents"]
        labels = w.inventory_labels(ocr[p.ocr_key(row)]["visible_strings"])
        edit = w.rewrite(dict(question_stem=text["original"],options=OPTIONS),names,labels,vectors,.10)
        assert edit["question_stem"] == text["proposed"]
        if not edit["edits"]:
            continue
        aligned = all(e["replacement"].casefold() in text["matched"].casefold() for e in edit["edits"])
        for k in ("all_in_matched" if aligned else "not_all_in_matched",
                  "same_as_quoted" if text["proposed"]==text["quoted"] else "diff_quoted"):
            groups.setdefault(k, []).append(i)
    return {k:summarize([rows[i]["image_sha256"] for i in idx],values[idx,:4],0)
            for k,idx in groups.items()}


def spatial():
    root = OUT/"qwen3_vl_8b"
    rows = READ(OUT/"external.jsonl.gz")
    with sqlite3.connect((root/"journal.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        records = {k:json.loads(v) for k,v in db.execute("select id,value from records where stage='spatial'")}
    assert len(rows)==len(records)==1029 and {r["id"] for r in rows}==set(records)
    old = q.read_json(root/"spatial.json")
    assert ARMS == old["arms"]
    out = {}
    edited = [r["texts"]["original"] != r["texts"]["proposed"] for r in rows]
    for mode in MODES:
        results = [replay(r,records[r["id"]],mode) for r in rows]
        size = 9 if mode=="strict" else 8
        values = np.array([v[:size] for v,_,_ in results])
        if mode=="strict":
            assert values.sum(0).tolist()==old["all"]["correct"]
        info = out[mode] = {}
        if mode == "center":
            info["diagnostics"] = diagnose(rows, values)
        info["zoom_missing"] = [r["id"] for r,(_,_,ok) in zip(rows,results) if not ok]
        info["zoom_known_hits"] = sum(v[-1] for v,_,_ in results)
        for lang in ("all","en","zh","edited"):
            idx = [i for i,r in enumerate(rows) if lang in ("all",r["gui_language"]) or (lang=="edited" and edited[i])]
            groups = [rows[i]["image_sha256"] for i in idx]
            info[lang] = summarize(groups,values[idx],0)
            if lang=="all":
                info["vs_proposed"] = summarize(groups,values,2)
            for arm in ARMS[:-1]:
                info[lang]["arms"][arm]["invalid"] = sum(
                    results[i][1][arm] not in MODES[:MODES.index(mode)+1] for i in idx)
            if mode=="center":
                info[lang]["flips"] = {direction:[rows[i]["id"] for i in idx
                    if values[i,2]-values[i,0]==delta] for direction,delta in (("win",1),("loss",-1))}
        if mode=="strict":
            out["formats"] = {k:dict(Counter(t[k] for _,t,_ in results)) for k in ARMS[:-1]}
    return out


def internal(model):
    root = OUT/model
    report = q.read_json(root/"mcq.json")
    scores = q.read_json(root/"correct.json")
    orig = READ(OLD/"heldout/original.jsonl.gz")
    real = READ(OLD/"heldout/proposed.jsonl.gz")
    donors = READ(OUT/"donors.jsonl.gz")
    assert len(orig)==len(scores)==6200
    for name, res in report.items():
        ctrl = READ(OUT/(name+".jsonl.gz"))
        changes = Counter()
        vals = []
        for o,v,c,d in zip(orig,real,ctrl,donors,strict=True):
            key = o["pair_id"]
            assert key == d["pair"] == v["pair_id"] == c["pair_id"]
            assert d[name]["donor"] and d[name]["donor"]!=d["real"]
            x,y,z = (scores[key][k] for k in ("original","proposed",name))
            vals.append([x,y,z])
            changes.update(v1_edits=int(v!=o), control_edits=int(c!=o), wins=int(y>z),losses=int(z>y),
                           v1_wins=int(y>x), v1_losses=int(x>y))
        assert np.sum(vals,axis=0).tolist()==res["correct"]
        res["counts"] = dict(changes)
    return report


def main():
    for k,h in q.read_json(OUT/"ready.json").items():
        assert q.file_hash(OUT/k)==h
    out = {}
    for m in ("qwen3_vl_8b","internvl35_4b"):
        assert q.read_json(OUT/m/"complete.json")==q.read_json(OUT/m/"contract.json")
        out[m] = internal(m)
    out["spatial"] = spatial()
    a.write_json(REPORT/"rescore.json",out)


if __name__=="__main__":
    main()
