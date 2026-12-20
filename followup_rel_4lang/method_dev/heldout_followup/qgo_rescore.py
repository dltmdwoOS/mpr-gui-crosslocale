"""Rescore QGO and Thinking from stored pilot responses and prepare Proposed inputs."""

import argparse
from contextlib import closing
import gzip
import json
from pathlib import Path
import re
import sqlite3

from mpr_crosslocale.data.localized_inputs import load_localized_inputs

from . import archive as a
from . import qgo_baseline as baseline
from .frozen_rel_eval import store_gzip
from .qgo_pilot import SAMPLE
from .statistics import stats


def answer_labels(response):
    """Return the final answer and the label under bracket-format scoring."""
    line = response.rstrip().rsplit("\n", 1)[-1].strip()
    if match := re.fullmatch(r"<\s*([ABCD])\s*>", line):
        return match[1], match[1]
    if match := re.fullmatch(r"\(([ABCD])\)\s*<\s*\1\s*>", line):
        return match[1], None
    if match := re.fullmatch(r"<\s*([АВС])\s*>", line):
        return match[1].translate(str.maketrans("АВС", "ABC")), None
    if match := baseline.BARE_ANSWER.fullmatch(line):
        return match[1], None
    return None, None


def read_predictions(run, model, rows, batch_size):
    path = run / model / "predictions.sqlite"
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=5)) as db:
        batches = db.execute("SELECT offset, records FROM batches ORDER BY offset").fetchall()
    result = {}
    for index, (offset, blob) in enumerate(batches):
        records = json.loads(gzip.decompress(blob))
        batch = rows[offset:offset + batch_size]
        if (offset != index * batch_size or len(records) != batch_size
                or [r["pair_id"] for r in records] != [r["pair_id"] for r in batch]):
            raise ValueError(f"Unexpected stored {model} batch at offset {offset}")
        result.update((r["pair_id"], r) for r in records)
    return result


def summarize(scored, predictions):
    pair_ids = {r["pair_id"] for r in scored}.intersection(*predictions.values())
    groups = {"all": [], "dependent": [], "independent": []}
    for row in scored:
        if row["pair_id"] in pair_ids:
            groups["all"].append(row)
            groups[row["text_dependency"]].append(row)
    labels = {key: [answer_labels(pred[key]["response"]) for pred in predictions.values()] for key in pair_ids}
    report = {"models": list(predictions), "primary": "final_answer_accuracy",
              "completed_rows": {m: len(p) for m, p in predictions.items()}, "groups": {}}
    for group, rows in groups.items():
        pairs = {r["pair_id"]: r["parallel_id"] for r in rows}
        result = {"at_token_cap": [sum(p[k]["at_token_cap"] for k in pairs) for p in predictions.values()]}
        for index, metric in enumerate(("final_answer_accuracy", "bracket_format_accuracy")):
            scores = {r["pair_id"]: [int(x[index] == r["gold_answer"]) for x in labels[r["pair_id"]]] for r in rows}
            result[metric] = stats(pairs, scores, {"qgo_minus_thinking": (0, 1)})
            result[metric]["unparsed"] = [sum(labels[k][i][index] is None for k in pairs)
                                           for i in range(len(predictions))]
        report["groups"][group] = result
    return report


def prepare_proposed(run, out, rows, scored, plan, contract):
    if out.resolve() == run.resolve():
        raise ValueError("Use a separate directory for Proposed inputs")
    bundle = Path(plan["bundle"])
    source = bundle / "evaluation/localized_questions.jsonl.gz"
    manifest = baseline.read_json(source.with_name("manifest.json"))
    if manifest["config"]["method"] != "stem-only-ppocrv5-labse-v1":
        raise ValueError("Expected the frozen stem-only Proposed method")
    targets = {r["pair_id"] for r in scored}
    with a.local_rows(source) as stream:
        edits = a.index((r for r in a.json_lines(stream) if r["pair_id"] in targets), lambda r: r["pair_id"])
    if set(edits) != targets:
        raise ValueError("The Proposed bundle is missing scored pilot rows")

    changed = set()
    proposed = []
    for row in rows:
        replacement = row
        if row["pair_id"] in targets:
            edit = edits[row["pair_id"]]
            keys = ("parallel_id", "source_language", "gui_language", "dimension",
                    "image_path", "image_sha256", "gold_answer")
            if (any(edit[key] != row[key] for key in keys) or edit["option_order"] != list("ABCD")
                    or baseline.prompt(dict(edit, question_stem=edit["original_stem"])) != row["question_raw"]):
                raise ValueError(f"Proposed and original inputs disagree at {row['pair_id']}")
            replacement = dict(row, question_raw=baseline.prompt(edit))
            if replacement != row:
                changed.add(row["pair_id"])
        proposed.append(replacement)

    batch_size = contract["batch_size"]
    offsets = [i for i in range(0, len(rows), batch_size)
               if any(r["pair_id"] in changed for r in proposed[i:i + batch_size])]
    evaluation = [r for i in offsets for r in proposed[i:i + batch_size]]
    out.mkdir(parents=True, exist_ok=True)
    proposed_manifest = out / "inputs.jsonl.gz"
    digest = store_gzip(proposed_manifest, proposed)
    load_localized_inputs(proposed_manifest, bundle, "original")
    prepared = {"original_run": str(run), "bundle": str(bundle),
                "original_manifest_sha256": plan["manifest_sha256"], "source_sha256": baseline.file_hash(source),
                "proposed_manifest_sha256": digest, "scored_pairs": len(scored),
                "changed_rows": {dep: sum(r["text_dependency"] == dep and r["pair_id"] in changed for r in scored)
                                 for dep in ("dependent", "independent")},
                "rerun_batch_offsets": offsets, "rerun_rows": len(evaluation),
                "reused_scored_rows": len(scored) - sum(r["pair_id"] in targets for r in evaluation),
                "batch_size": batch_size, "generation": contract["generation"],
                "thinking_checkpoint": contract["models"]["thinking"], "seed": contract["seed"]}
    baseline.lock_json(out / "plan.json", prepared)
    return {k: v for k, v in prepared.items() if k != "rerun_batch_offsets"} | {"rerun_batches": len(offsets)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run", type=Path)
    cli.add_argument("--prepare-proposed", type=Path)
    args = cli.parse_args()
    run = args.run.resolve()
    plan = baseline.read_json(run / "plan.json")
    contract = baseline.read_json(run / "contract.json")
    inputs = run / "inputs.jsonl.gz"
    if (contract["mode"] != "gpu" or baseline.file_hash(inputs) != contract["manifest_sha256"]
            or plan["manifest_sha256"] != contract["manifest_sha256"]
            or baseline.file_hash(SAMPLE) != plan["sample_sha256"]):
        raise ValueError("Expected the locked 24-item GPU pilot")
    with a.local_rows(inputs) as stream:
        rows = list(a.json_lines(stream))
    selected = {item for items in baseline.read_json(SAMPLE).values() for item in items}
    scored = [r for r in rows if r["parallel_id"] in selected]
    if len(rows) != plan["solver_rows"] or len(scored) != plan["scored_pairs"]:
        raise ValueError("Unexpected pilot manifest size")
    preds = {m: read_predictions(run, m, rows, contract["batch_size"]) for m in ("qgo", "thinking")}
    report = summarize(scored, preds)
    if args.prepare_proposed:
        report["proposed_plan"] = prepare_proposed(run, args.prepare_proposed, rows, scored, plan, contract)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
