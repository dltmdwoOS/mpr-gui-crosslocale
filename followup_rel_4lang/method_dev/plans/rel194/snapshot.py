"""Rebuild the REL-194 planning snapshot locally. No models or network required."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = "1f557c07c0702363464c450134cb747fe8a22c58"
DIGESTS = {
    "inclusion": "76314c972b4128f7247580702ac18949ce997efeb170dd83981eafa1e2f4af3b",
    "automatic": "5fb7457bd15d2ddaa94a2b5b9de76b1ff71cfc9c088e3af22be75d5c6f3ff68c",
    "controls": "7cd8e26e9e00dfac311ec6e7dafed7a3bbf442d155810d6ea8ea35d8bea1efe6",
}
KEY_HASH = "b40344af5ea1bf37d58afe0765497746c04e33a01c59c8f6f14698dc0f3c95f8"
MODELS = {
    "qwen3_vl_8b": "Qwen3-VL-8B",
    "qwen3_vl_4b": "Qwen3-VL-4B",
    "internvl35_8b": "InternVL3.5-8B",
    "internvl35_4b": "InternVL3.5-4B",
    "internvl25_8b": "InternVL2.5-8B",
    "uitars_15_7b": "UI-TARS-1.5-7B",
    "minicpm_v45": "MiniCPM-V 4.5",
}
PHASE_B = ("qwen3_vl_8b", "internvl35_4b")
# A shared arm ID denotes the same predictions in every view.
FINAL = "replace_both"
ARMS = {
    "original": "Original",
    "full_translate_gui": "Full translation",
    "stem_translate_gui": "Stem translation",
    "t_stem_auto": "Name translation (stem)",
    "t_matched_positions": "Same-position translation (stem)",
    "translate_test_en": "Translate-Test (GUI adaptation)",
    "clp_gui": "CLP (GUI adaptation)",
    FINAL: "Selective alignment (replacement, both)",
    "replace_stem": "Stem only",
    "replace_options": "Options only",
    "inline_both": "Inline (both)",
    "gap000": "Margin 0.00",
    "gap005": "Margin 0.05",
    "gap015": "Margin 0.15",
    "gap020": "Margin 0.20",
    "bge_both": "BGE-M3",
    "e5_both": "Multilingual E5 base",
    "matched_both": "Same-position translation (both)",
}
VIEWS = {
    "main": list(ARMS)[:8],
    "scope": ["original", "replace_stem", "replace_options", FINAL],
    "presentation": [FINAL, "inline_both"],
    "margin": ["gap000", "gap005", FINAL, "gap015", "gap020"],
    "embedding": [FINAL, "bge_both", "e5_both"],
    "position_control": [FINAL, "matched_both"],
}
OLD = {"original":"original", "replace_stem":"proposed",
       **{a:a for a in VIEWS["main"][1:5]}}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(folder, name):
    file = folder / (name + ".jsonl.gz")
    require(hashlib.sha256(file.read_bytes()).hexdigest() == DIGESTS[name],
            f"Source drift in {file}, expected the archive at {PIN}")
    with gzip.open(file, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def cohort(folder):
    rows = {}
    for r in load(folder, "inclusion"):
        if r["split"] == "follow" and r["eligible2"] and not r["dup2"]:
            k = r["id"]
            require(k not in rows and not r["diagonal"] and r["gold2"] in set("ABCD"), k)
            rows[k] = r
    keys = sorted(rows)
    digest = hashlib.sha256(json.dumps(keys, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    require(digest == KEY_HASH and len(rows) == 5213, "Follow-up key set changed")
    groups = []
    for group, n, items in [("dependent",3545,132), ("independent",1668,62)]:
        ks = [k for k in keys if rows[k]["dep"] == group]
        groups.append({k.rsplit("::",2)[0] for k in ks})
        require(len(ks)==n and len(groups[-1])==items, group)
    require(groups[0].isdisjoint(groups[1]), "Mixed item labels")
    return rows


def read_predictions(folder, rows):
    cells = {}
    def add(model, arm, key, answer):
        pred = cells.setdefault((model,arm), {})
        require(key not in pred and (answer is None or answer in set("ABCD")), (model,arm,key))
        pred[key] = answer
    # Each solver's original and stem-only scores must originate in the same run.
    for m,k,gold,o,v in load(folder, "automatic"):
        if m in MODELS and m not in PHASE_B and k in rows:
            require(gold == rows[k]["gold1"] and o and v, k)
            add(m, "original", k, o[0])
            add(m, "replace_stem", k, v[0])
    headers = {}
    for record in load(folder, "controls"):
        if len(record)==3:
            m,split,columns=record
            headers[m,split]=columns
            continue
        m,split,k,gold,y=record
        if split=="heldout" and m in PHASE_B and k in rows:
            require(gold == rows[k]["gold1"], k)
            columns=headers[m,split]
            require(len(columns)==len(y) and len(columns)==len(set(columns)), k)
            for a,alias in OLD.items():
                add(m, a, k, y[columns.index(alias)][0])
    return cells


def summarize(pred, rows):
    if pred is None:
        return ["-", "-", "-"]
    require(pred.keys()==rows.keys(), "Reject partial or extra predictions")
    correct = sum(pred[k]==r["gold2"] for k,r in rows.items())
    unparsed = sum(v is None for v in pred.values())
    return [str(correct), str(unparsed), f"{100*correct/len(rows):.2f}"]


def csv_text(rows):
    buf=io.StringIO()
    csv.writer(buf,lineterminator="\n").writerows(rows)
    return buf.getvalue()


def generate(root):
    folder=root/"name_audit_v2/reviewed/predictions"
    rows=cohort(folder)
    cells=read_predictions(folder,rows)
    require(len(cells)==22, "Unexpected inventory")
    matrix=[["panel","arm","name",*MODELS.values()]]
    jobs=[["model","arm","panels","n_items","n_pairs","state","archive","correct","unparsed","accuracy_pct"]]
    for arm in ARMS:
        views=[v for v,arms in VIEWS.items() if arm in arms]
        for m in MODELS:
            pred=cells.get((m,arm))
            src=("-" if pred is None else "controls:heldout" if m in PHASE_B else "automatic")
            state="missing" if pred is None else "recheck_contract"
            jobs.append([m,arm,"|".join(views),194,len(rows),state,src,*summarize(pred,rows)])
    for v,arms in VIEWS.items():
        for a in arms:
            matrix.append([v,a,ARMS[a],*(summarize(cells.get((m,a)),rows)[-1] for m in MODELS)])
    tex=[r"% Working table only. Requires booktabs. Do not include in the analysis draft.",
         r"\begin{table*}[t]",r"\caption{Planned comparison on 194 REL items (5,213 mismatched pairs per solver). Accuracy in percent.}",
         r"\label{tab:rel194-main}",r"\centering\footnotesize\setlength{\tabcolsep}{4pt}",
         r"\begin{tabular}{@{}lrrrrrrr@{}}\toprule",
         r"Method & \multicolumn{2}{c}{Qwen3-VL} & \multicolumn{2}{c}{InternVL3.5} & InternVL2.5 & UI-TARS-1.5 & MiniCPM-V \\",
         r"\cmidrule(lr){2-3}\cmidrule(lr){4-5}",
         r"& 8B & 4B & 8B & 4B & 8B & 7B & 4.5 \\\midrule"]
    for group,a,name,*values in matrix[1:]:
        if group!="main":
            continue
        if a in ("full_translate_gui","translate_test_en",FINAL):
            tex.append(r"\midrule")
        tex.append(" & ".join([name,*values])+r" \\")
    tex += [r"\bottomrule\end{tabular}",
            r"\par\smallskip\begin{minipage}{0.98\linewidth}\footnotesize",
            r"A dash denotes an unavailable full-cohort result. Original uses Phase B for Qwen3-VL-8B and InternVL3.5-4B and the paired automatic archive elsewhere. Each comparison requires a compatible original run. Both denotes stem and options.",
            r"\end{minipage}\end{table*}"]
    return {"panels.csv":csv_text(matrix),"jobs.csv":csv_text(jobs),"table4.tex":"\n".join(tex)+"\n"}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=HERE.parents[3],help="Repository root")
    p.add_argument("--write",type=Path,help="Write a new directory. Default verifies tracked snapshots.")
    a=p.parse_args()
    output=generate(a.root)
    if a.write:
        a.write.mkdir(parents=True,exist_ok=False)
    for name,body in output.items():
        if a.write:
            (a.write/name).write_bytes(body.encode())
        else:
            require((HERE/name).read_text(encoding="utf-8")==body, "Snapshot differs: "+name)
    print("194 items, 5213 pairs. Main 15/56 populated. Unique 22/126 populated. No inference.")
