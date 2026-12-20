"""Reconstruct every batch from the local locked campaign, then publish compact paired data."""

import gzip
import json
import sqlite3
from pathlib import Path

from followup_rel_4lang.method_dev.heldout_followup import phase_b as b
from followup_rel_4lang.method_dev.heldout_followup.phase_b_inputs import GROUND

HERE = Path(__file__).resolve().parent
read = b.q.read_json
rows = b.p.oi.read_rows


def save(name, obj):
    (HERE / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def compact(name, obj):
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    (HERE / name).write_bytes(gzip.compress(data, mtime=0))


def replay(model, split, seed, counts):
    orig, known, preds = b.restore(model, split, seed)
    work = b.OUT / model / split
    packed = rows(work / "outcomes.jsonl.gz")
    assert orig == [r["meta"] for r in packed]
    ids = [r["pair_id"] for r in orig]
    assert len(set(ids)) == len(ids) == (4740 if split == "development" else 6200)
    arms = {k: rows(b.OLD / split / (k + ".jsonl.gz")) for k in preds}
    fresh = {}
    for arm, variant in b.variants(model, split, orig):
        arms[arm] = variant
        keys = b.prev.batch_keys(variant)
        todo = [r for i, k in enumerate(keys) if k not in known for r in variant[4 * i : 4 * i + 4]]
        new = b.prev.score.read_predictions(work, arm, todo, 4)
        assert len(new) == len(todo) == counts[arm]
        fresh[arm] = set(new)
        for k in keys:
            if k not in known:
                known[k] = [new[x] for x, _ in k]
        preds[arm] = {v["pair_id"]: v for k in keys for v in known[k]}
    assert all([r["pair_id"] for r in col] == ids for col in arms.values())
    result = []
    for i, (key, rec) in enumerate(zip(ids, packed, strict=True)):
        m = rec["meta"]
        texts = [col[i]["question_raw"] for col in arms.values()]
        assert all(
            col[i]["image_sha256"] == m["image_sha256"] and col[i]["gold_answer"] == m["gold_answer"]
            for col in arms.values()
        )
        assert set(rec["arms"]) == set(arms)
        for arm, col in preds.items():
            v = col[key]
            assert rec["arms"][arm] == [
                b.parse_label(v["response"]),
                v["scored_label"],
                v["prompt_tokens"],
            ]
        result.append(
            [
                m["parallel_id"],
                m["source_language"],
                m["gui_language"],
                m["text_dependency"],
                m["gold_answer"],
                [rec["arms"][a] for a in arms],
                [texts.index(t) for t in texts],
                [a for a, values in fresh.items() if key in values],
            ]
        )
    print(model, split, len(result), counts)
    return dict(arms=list(arms), rows=result)


def main():
    assert __debug__
    s = read(b.OUT / "summary.json")
    assert s["ready"] == read(b.OUT / "ready.json") == read(b.OUT / "plan.json")
    assert s["ready"]["manifest"] == b.manifest()
    s["ready"].pop("bundle")
    s["cuts"] = read(b.OUT / "jobs.json")["cuts"]
    prior = b.prev.verify(b.OLD, False)
    s["prior"] = {k: prior[k] for k in ("parse_fallback", "changed_rows", "coverage_margins", "manifests")}
    s["contracts"] = {}
    for model in b.prev.MODELS:
        spec, seed = b.controls(model)
        s["contracts"][model] = read(b.OLD / model / "contract.json")
        s["contracts"][model]["resources"] = read(b.OUT / model / "complete.json")
        for split in b.SPLITS:
            counts = s["ready"]["counts"][model + "/" + split]
            compact(f"{model}_{split}.json.gz", replay(model, split, seed, counts))
    contract = read(GROUND / "run_contract.json")
    s["grounding_contract"] = {k: contract[k] for k in (
        "model_id", "revision", "min_pixels", "max_pixels", "generation", "prompt_template"
    )}
    qwen = s["contracts"]["qwen3_vl_8b"]["model"]
    for key in ("model_id", "revision", "min_pixels", "max_pixels"):
        assert contract[key] == qwen[key]
    with sqlite3.connect((b.OUT / "qwen3_vl_8b/journal.sqlite").as_uri() + "?mode=ro", uri=True) as db:
        records = b.p.records(db, "grounding")
    trials = rows(b.OUT / "ground.jsonl.gz")
    assert len(records) == len(trials) == len({r["pair_id"] for r in trials}) == 1896
    for t in trials:
        ans = records[t["pair_id"]]["answers"]
        assert len(ans) == 4
        assert all(x == dict(text=x["text"], **b.phase_b_ground.g._score(x["text"], t)) for x in ans)
        t["raw"] = [x["text"] for x in ans]
        t.pop("image_path")
    compact("ground.json.gz", trials)
    save("summary.json", s)


if __name__ == "__main__":
    main()
