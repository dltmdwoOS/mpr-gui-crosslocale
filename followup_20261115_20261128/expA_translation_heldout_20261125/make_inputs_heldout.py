"""Held-out run (decided 2026-11-25): directed pairs (q != g, all 6 languages) and reference-name spans for the
208 REL items NOT in the 158 main items of the method runs. Same span source and fields as
../expA_translation_6lang_20261115/make_inputs.py (copied; only the item set, the direction set and labels differ).

split = "heldout" for every pair; heldout_group = pilot (12 grounding-pilot items) | excluded (9 annotation-excluded
items) | noncandidate (the remaining items, never structural candidates). Pairs touching a locale listed in
excluded_locales of reference_mappings are skipped (same rule as before).
"""
import hashlib, json
from collections import Counter
from pathlib import Path

BASE = Path("/Users/baegihyeon/Desktop/CUAI/CUAI_하계 컨퍼런스")
DATA6 = BASE / "followup_rel_6lang/data/rel_all_366"
MAIN158 = BASE / "method_6lang_fixedL_20261125/package/method6_inputs.jsonl"
ANN = BASE / "server_archive_20261121/B_vast4090b/mpr-minicpm/followup_rel_4lang/grounding_eval/annotations_20261103"
OUT = Path(__file__).resolve().parent / "work"
FIELDS = ("question_stem", "A", "B", "C", "D")
LANGS = ("en", "zh", "th", "ru", "fr", "ja")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
# 2026-11-26 (reviewer finding, checked by opening the files; exclusion chosen with the user): the screenshot file of these GUI languages is
# byte-identical to another language's screenshot (booking_fr_5.jpg == booking_ja_5.jpg and shows a Japanese screen; forest_th_5.jpg ==
# forest_fr_5.jpg and shows a French screen). Their pairs (5 each) are excluded; the other pairs of both items stay.
EXCLUDE_GUI = {("rel::1/booking_5.jpg", "fr"), ("rel::5/forest_5.jpg", "th")}

main = {json.loads(l)["parallel_id"] for l in MAIN158.open(encoding="utf-8")}
assert len(main) == 158, len(main)
pilot = set(json.load(open(ANN / "grounding_gt_draft_170.json"))["gt_assembly"]["pilot_item_ids"])
excluded = {e["parallel_id"] for e in json.load(open(ANN / "excluded_items.json"))["excluded_items"]}
assert len(pilot) == 12 and len(excluded) == 9 and not (pilot | excluded) & main
maps = {json.loads(l)["parallel_id"]: json.loads(l) for l in (DATA6 / "reference_mappings.jsonl").open(encoding="utf-8")}
O = {}
for l in (DATA6 / "conditions_6lang.jsonl").open(encoding="utf-8"):
    r = json.loads(l)
    if r["condition"] == "O":
        O[(r["parallel_id"], r["query_language"], r["gui_language"])] = r
items = sorted({k[0] for k in O} - main)
assert len(items) == 208, len(items)
group = lambda pid: "pilot" if pid in pilot else "excluded" if pid in excluded else "noncandidate"

pairs, inventory, skipped, wrong_screen = [], [], [], []
for pid in items:
    excl = set(maps[pid].get("excluded_locales") or [])
    for q in LANGS:
        for g in LANGS:
            if q == g:
                continue
            if {q, g} & excl:
                skipped.append([pid, q, g]); continue
            if (pid, g) in EXCLUDE_GUI:
                wrong_screen.append([pid, q, g]); continue
            o = O[(pid, q, g)]
            pair_id = f"{pid}::{q}::{g}"
            pairs.append({"pair_id": pair_id, "parallel_id": pid, "split": "heldout", "heldout_group": group(pid),
                          "text_dependency": o.get("text_dependency"), "query_language": q, "gui_language": g,
                          "image_path": o["image_path"], "gold_answer": o["gold_answer"], "source_issue": o["source_issue"],
                          "eligible_without_source_adjudication": o["eligible_without_source_adjudication"]})
            sp = maps[pid]["spans"]
            for f in FIELDS:
                src, tgt = sp[q].get(f, []), sp[g].get(f, [])
                tb = {s["ref_id"]: s["text"] for s in tgt}
                assert {s["ref_id"] for s in src} == set(tb), (pair_id, f)
                for s in src:
                    inventory.append({"pair_id": pair_id, "parallel_id": pid, "split": "heldout", "query_language": q,
                                      "gui_language": g, "field": f, "ref_id": s["ref_id"], "source_text": s["text"],
                                      "screen_text": tb[s["ref_id"]]})
OUT.mkdir(exist_ok=True)
for name, rows in [("pairs_new.jsonl", pairs), ("span_inventory.jsonl", inventory)]:
    (OUT / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
groups = {(r["parallel_id"], r["query_language"], r["gui_language"]) for r in inventory}
report = {"items": len(items), "items_by_group": dict(Counter(group(p) for p in items)),
          "items_by_text_dependency": dict(Counter(O[(p, "en", "en")].get("text_dependency") for p in items)),
          "pairs": len(pairs), "pairs_by_group": dict(Counter(p["heldout_group"] for p in pairs)),
          "pairs_source_issue": sum(bool(p["source_issue"]) for p in pairs),
          "skipped_excluded_locale": skipped, "excluded_wrong_screenshot": wrong_screen, "span_uses": len(inventory), "translation_groups": len(groups),
          "pairs_without_spans": len({p["pair_id"] for p in pairs} - {r["pair_id"] for r in inventory}),
          "inputs": {"method6_inputs_main158_sha256": sha(MAIN158), "reference_mappings_6lang_sha256": sha(DATA6 / "reference_mappings.jsonl"),
                     "conditions_6lang_sha256": sha(DATA6 / "conditions_6lang.jsonl")}}
(OUT / "inputs_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
print(json.dumps({k: v for k, v in report.items() if k not in ("skipped_excluded_locale", "excluded_wrong_screenshot")}, ensure_ascii=False, indent=1), "skipped", len(skipped))
