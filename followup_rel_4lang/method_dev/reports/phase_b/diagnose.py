"""Annotate the grounding subset with replayed V1 decisions. No additional inference."""

from collections import Counter
import sqlite3
import re
from export import compact, b, rows
from verify import load
from followup_rel_4lang.method_dev.heldout_followup.phase_b_inputs import w, bank, p


def main():
    trials = load("ground")
    data = {r["pair"]: r for r in rows(b.OUT / "diagnostics.jsonl.gz") if r["split"] == "development"}
    with sqlite3.connect((p.oi.OCR_RUN / "journal.sqlite").as_uri() + "?mode=ro", uri=True) as db:
        images = p.read_subset(db, "ocr", {r["image"] for r in data.values()})
    labels = {k: w.inventory_labels(v["visible_strings"]) for k, v in images.items()}
    vectors = bank("labse")
    for t in trials:
        pid, src, gui = t["pair_id"].rsplit("::", 2)
        row = data[f"cross_locale::{pid}::q={src}::gui={gui}"]
        stem = row["payload"]["question_stem"]
        source, ref, target, _ = [re.search(r"<ref>(.*?)</ref>", x)[1] for x in t["texts"]]
        ((i, j, _),) = row["refs"]
        assert source == stem[i:j]
        inv = labels[row["image"]]
        t["ref_in_inventory"] = w.norm(ref) in inv
        t["source_equals_ref"] = w.norm(source) == w.norm(ref)
        fields = dict(question_stem=stem, options=dict.fromkeys("ABCD", ""))
        result = w.rewrite(fields, row["names"], inv, vectors, 0.1)
        exact = [e for e in result["edits"] if (e["start"], e["end"]) == (i, j)]
        assert target == (exact[0]["replacement"] if exact else source)
        if exact:
            reason = "edit_match" if w.norm(target) == w.norm(ref) else "edit_other"
        elif (i, j) not in {w.locate(stem, n) for n in row["names"]}:
            reason = "no_exact_span"
        else:
            one = w.rewrite(fields, [source], inv, vectors, 0.1)
            reason = next(iter(one["abstentions"]), "overlap")
        t["decision"] = reason
        if reason == "ambiguous_candidate":
            free = w.rewrite(fields, [source], inv, vectors, 0.0)
            t["no_margin_matches_ref"] = bool(
                free["edits"] and w.norm(free["edits"][0]["replacement"]) == w.norm(ref)
            )
    print(Counter(t["decision"] for t in trials))
    compact("ground.json.gz", trials)


if __name__ == "__main__":
    main()
