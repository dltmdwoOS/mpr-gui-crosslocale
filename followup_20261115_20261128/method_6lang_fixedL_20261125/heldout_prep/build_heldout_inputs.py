"""Held-out run (2026-11-25): editor inputs for the 208 held-out REL items (6,210 directed pairs), same schema as
package/method6_inputs.jsonl (built for the 158 main items by method_6lang_20261119/tools/build_method6_inputs.py), gold answers kept apart.

Pairs = expA_translation_heldout_20261125/work/pairs_new.jsonl (made by make_inputs_heldout.py). Question text = the frozen REL O row
(followup_rel_6lang/data/rel_all_366/conditions_6lang.jsonl, sha256 locked). Image path prefix as build_T_6lang.py: fr/ja screens live in
followup_rel_6lang/, en/zh/th/ru screens in followup_rel_4lang/; sha256 computed from the local files.
Also writes: heldout_labels_PRIVATE.jsonl (gold, group, flags), heldout_pilot_pairs.txt (120 pairs: 4 items per group mix, seed 20261125),
heldout_ocr_images.txt (one line per distinct image for the OCR run) and heldout_inputs_report.json.
Usage: python3 -I build_heldout_inputs.py
"""
import hashlib, json, random
from collections import Counter
from pathlib import Path

BASE = Path("/Users/baegihyeon/Desktop/CUAI/CUAI_하계 컨퍼런스")
F = BASE / "followup_rel_6lang/data/rel_all_366/conditions_6lang.jsonl"
F_SHA = "63101abfa53782b78d3f2d3c5b2d23264288e650822734fc75027d1159f731ed"
PAIRS = BASE / "expA_translation_heldout_20261125/work/pairs_new.jsonl"
OUT = Path(__file__).resolve().parent
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()

assert sha(F) == F_SHA
O = {}
for l in F.open(encoding="utf-8"):
    r = json.loads(l)
    if r["condition"] == "O":
        O[r["pair_id"]] = r
pairs = [json.loads(l) for l in PAIRS.open(encoding="utf-8")]
assert len(pairs) == 6200 and len({p["pair_id"] for p in pairs}) == 6200   # 6,210 minus 10 wrong-screenshot pairs (make_inputs_heldout.py)
img_sha, rows, labels = {}, [], []
for p in sorted(pairs, key=lambda p: p["pair_id"]):
    o = O[p["pair_id"]]
    assert (o["parallel_id"], o["query_language"], o["gui_language"], o["gold_answer"], o["image_path"]) == \
           (p["parallel_id"], p["query_language"], p["gui_language"], p["gold_answer"], p["image_path"]), p["pair_id"]
    path = ("followup_rel_6lang/" if p["gui_language"] in ("fr", "ja") else "followup_rel_4lang/") + o["image_path"]
    if path not in img_sha:
        img_sha[path] = sha(BASE / path)
    opts = o["options"]
    assert list(opts) == list("ABCD")
    rows.append({"pair_id": p["pair_id"], "parallel_id": p["parallel_id"], "source_language": p["query_language"],
                 "gui_language": p["gui_language"], "image_path": path, "image_sha256": img_sha[path],
                 "question_stem": o["question_stem"], "options": opts, "option_order": list("ABCD")})
    labels.append({"pair_id": p["pair_id"], "gold_answer": o["gold_answer"], "split": "heldout", "heldout_group": p["heldout_group"],
                   "text_dependency": p["text_dependency"], "source_issue": p["source_issue"],
                   "eligible_without_source_adjudication": p["eligible_without_source_adjudication"]})
by_sha = {}
for path, h in img_sha.items():
    by_sha.setdefault(h, set()).add(path)
assert all(len(v) == 1 for v in by_sha.values()), {h: v for h, v in by_sha.items() if len(v) > 1}   # one screenshot file (one GUI language) per sha256
for name, data in (("heldout_inputs.jsonl", rows), ("heldout_labels_PRIVATE.jsonl", labels)):
    with open(OUT / name, "w", encoding="utf-8") as f:
        for r in data:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
# pilot: 4 items (all their pairs = ~120) drawn with a fixed seed, at least one dependent and one independent item
items = sorted({r["parallel_id"] for r in rows})
dep = {r["parallel_id"]: l["text_dependency"] for r, l in zip(rows, labels)}
rng = random.Random(20261125)
while True:
    pick = rng.sample(items, 4)
    if {dep[i] for i in pick} == {"dependent", "independent"}:
        break
pilot = sorted(r["pair_id"] for r in rows if r["parallel_id"] in pick)
(OUT / "heldout_pilot_pairs.txt").write_text("".join(p + "\n" for p in pilot))
(OUT / "heldout_ocr_images.txt").write_text("".join(f"{img_sha[p]}\t{p}\n" for p in sorted(img_sha)))
rep = {"rows": len(rows), "items": len(items), "directions": len({(r["source_language"], r["gui_language"]) for r in rows}),
       "images": len(img_sha), "images_by_gui": dict(Counter(p.split("/")[4] for p in img_sha)),
       "pilot_items": pick, "pilot_pairs": len(pilot),
       "sha256": {n: sha(OUT / n) for n in ("heldout_inputs.jsonl", "heldout_labels_PRIVATE.jsonl", "heldout_pilot_pairs.txt", "heldout_ocr_images.txt")},
       "source": {"pairs_new": sha(PAIRS), "conditions_6lang": F_SHA}}
(OUT / "heldout_inputs_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
print(json.dumps(rep, ensure_ascii=False, indent=1))
