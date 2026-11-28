"""HELD-OUT run (decided 2026-11-25): solve inputs for the 208 held-out REL items (6,200 pairs) for ONE solver model, as TWO input sets that the
unchanged solve harness (run_method6.py, conditions named M_S / M_H) accepts:

  inputs/<solver>/OT/method6_conditions.jsonl + method6_lock.json   M_S = O (original question), M_H = T (Gemma 3 12B name/option translation, no screen)
  inputs/<solver>/L/method6_conditions.jsonl  + method6_lock.json   M_S = L-D-S, M_H = L-D-H (fixed Qwen3-8B edit of the held-out pairs)

The label mapping is written into every lock ("condition_map") and into the result packages (CONDITION_MAP.txt). Pair metadata (split = heldout,
languages, image path/sha256, gold answer) comes from source/heldout_O.jsonl (O rows written by build_T_6lang.py of expA_translation_heldout_20261125,
sha256 checked against source/heldout_source_lock.json); T rows from source/heldout_T.jsonl (same lock). The editor never saw the gold answer.

  python build_heldout_conditions.py <solver model> <edit_out_dir> [--pairs-expected 6200] [--allow-mock]
"""
import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOLVERS = ("qwen3_vl_8b", "minicpm_v45", "internvl35_8b", "uitars_15_7b", "internvl25_8b", "qwen3_vl_4b", "internvl35_4b")
FIXED_EDITOR = {"model_id": "Qwen/Qwen3-8B", "revision": "47719a242beab8f9aecc40ce3928b034dd5dd559", "family": "text"}
META = ("pair_id", "parallel_id", "split", "query_language", "gui_language", "image_path", "image_sha256", "gold_answer")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]


def render(stem, options):
    return stem + " " + " ".join(f"{k}: {options[k]}" for k in "ABCD")


def write_set(model, name, rows, cmap, extra):
    out = HERE / "inputs" / model / name
    out.mkdir(parents=True, exist_ok=True)
    p = out / "method6_conditions.jsonl"
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    lock = {"schema": "method6-inputs-v1", "model": model, "run": "heldout_20261125", "input_set": name, "condition_map": cmap,
            "created": datetime.now(timezone.utc).isoformat(), "pairs": len({r["pair_id"] for r in rows}), "rows": len(rows),
            "conditions": dict(Counter(r["condition"] for r in rows)), "file_sha256": sha(p), **extra}
    (out / "method6_lock.json").write_text(json.dumps(lock, ensure_ascii=False, indent=1) + "\n")
    return lock


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("edit_out", type=Path)
    ap.add_argument("--pairs-expected", type=int, default=6200)
    ap.add_argument("--allow-mock", action="store_true", help="local tests only")
    ap.add_argument("--ot-only", action="store_true", help="local check before upload: build and check the OT set only")
    a = ap.parse_args()
    if a.model not in SOLVERS:
        raise ValueError("unknown solver model " + a.model)
    src_lock = json.loads((HERE / "source/heldout_source_lock.json").read_text())
    for f in ("heldout_O.jsonl", "heldout_T.jsonl"):
        if sha(HERE / "source" / f) != src_lock["files_sha256"][f]:
            raise ValueError(f"source/{f} differs from its lock")
    O = {r["pair_id"]: r for r in read(HERE / "source/heldout_O.jsonl")}
    T = {r["pair_id"]: r for r in read(HERE / "source/heldout_T.jsonl")}
    if set(O) != set(T) or len(O) != a.pairs_expected or any(r["condition"] != "O" for r in O.values()):
        raise ValueError(f"O/T sources differ or count {len(O)} != {a.pairs_expected}")
    stats = Counter()
    ot = []
    for pid in sorted(O):
        o, t = O[pid], T[pid]
        for k in META:
            if o[k] != t[k]:
                raise ValueError(f"T metadata differs from O in {k}: {pid}")
        for cond, r in (("M_S", o), ("M_H", t)):
            if list(r["options"]) != list("ABCD") or r["question"] != render(r["question_stem"], r["options"]):
                raise ValueError(f"malformed {r['condition']} row {pid}")
            ot.append({k: o[k] for k in META} | {"condition": cond, "question_stem": r["question_stem"], "options": r["options"], "question": r["question"]})
        stats["T_equals_O"] += t["question"] == o["question"]
    lock_ot = write_set(a.model, "OT", ot, {"M_S": "O", "M_H": "T_gemma"},
                        {"source_lock_sha256": sha(HERE / "source/heldout_source_lock.json"), "stats": dict(stats)})
    if a.ot_only:
        print(json.dumps({"OT": {k: lock_ot[k] for k in ("pairs", "rows", "conditions", "stats")}}, ensure_ascii=False)); return

    if not (a.edit_out / "COMPLETE").exists():
        raise ValueError("editor output is not COMPLETE")
    contract = json.loads((a.edit_out / "contract.json").read_text())
    if contract.get("model") != "fixed_qwen3_8b" or contract.get("editor") != FIXED_EDITOR or contract.get("cells") != ["L-D-S", "L-D-H"]:
        raise ValueError(f"editor output is not the fixed Qwen3-8B L-D-S/L-D-H run: {contract.get('model')} {contract.get('editor')} {contract.get('cells')}")
    if contract.get("mock") and not a.allow_mock:
        raise ValueError("editor output is a mock run (use --allow-mock only in local tests)")
    cells = {"M_S": "L-D-S", "M_H": "L-D-H"}
    per, files, lst = {}, {}, Counter()
    for cond, cell in cells.items():
        f = a.edit_out / f"rewrite_{cell}.jsonl"
        files[f.name] = sha(f)
        rw = read(f)
        if len(rw) != len({r["pair_id"] for r in rw}):
            raise ValueError("duplicate pair in " + f.name)
        per[cond] = {r["pair_id"]: r for r in rw}
        for r in rw:
            lst[f"{cond}/{r['status']}"] += 1
    if set(per["M_S"]) != set(O) or set(per["M_H"]) != set(O):
        raise ValueError("edited pair set differs from the held-out O pairs")
    lrows = []
    for pid in sorted(O):
        o = O[pid]
        for cond in cells:
            r = per[cond][pid]
            if (r["source_language"], r["gui_language"], r["image_sha256"]) != (o["query_language"], o["gui_language"], o["image_sha256"]):
                raise ValueError(f"{cond} metadata differs from O: {pid}")
            if list(r["options"]) != list("ABCD") or any(not isinstance(v, str) or not v.strip() for v in r["options"].values()):
                raise ValueError(f"{cond} options malformed: {pid}")
            q = render(r["question_stem"], r["options"])
            if q != r["modified_question"]:
                raise ValueError(f"{cond} modified_question differs from stem+options: {pid}")
            lst[f"{cond}/equals_O"] += q == o["question"]
            lrows.append({k: o[k] for k in META} | {"condition": cond, "question_stem": r["question_stem"], "options": r["options"], "question": q})
    lock_l = write_set(a.model, "L", lrows, {"M_S": "L-D-S", "M_H": "L-D-H"},
                       {"editor_mode": "fixed_qwen3_8b", "editor": contract["editor"], "edit_mock": bool(contract.get("mock")),
                        "edit_contract_sha256": sha(a.edit_out / "contract.json"), "rewrite_files_sha256": files,
                        "source_lock_sha256": sha(HERE / "source/heldout_source_lock.json"), "stats": dict(sorted(lst.items()))})
    print(json.dumps({"OT": {k: lock_ot[k] for k in ("pairs", "rows", "conditions", "stats")},
                      "L": {k: lock_l[k] for k in ("pairs", "rows", "conditions", "stats")}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
