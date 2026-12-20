"""Prepare the Thinking and Instruct comparisons without loading a model."""

from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from mpr_crosslocale.data.localized_inputs import load_localized_inputs
from mpr_crosslocale.methods.selective_alignment.schemas import digest, fields, render

from . import archive as a
from . import qgo_baseline as qgo
from . import qgo_rescore
from .frozen_rel_eval import store_gzip
from ..stem_only.worker import inventory_labels


BASELINES = ("original", "proposed", "retrieved_hint", "ocr_augmented")
BATCH = 4
ORIGINAL_RUN = a.ARTIFACTS / "qgo_mpr_gui_pilot24_v1"
OCR_RUN = a.ARTIFACTS / "mpr_gui_6x6_margin010_v1"


def read_rows(path):
    with a.local_rows(path) as stream:
        return list(a.json_lines(stream))


def offsets_for_change(original, updated):
    return [i for i in range(0, len(original), BATCH)
            if original[i:i + BATCH] != updated[i:i + BATCH]]


def thinking(out):
    plan = qgo.read_json(ORIGINAL_RUN / "plan.json")
    contract = qgo.read_json(ORIGINAL_RUN / "contract.json")
    path = ORIGINAL_RUN / "inputs.jsonl.gz"
    if (contract["mode"] != "gpu" or contract["batch_size"] != BATCH
            or plan["manifest_sha256"] != contract["manifest_sha256"]
            or qgo.file_hash(path) != contract["manifest_sha256"]
            or qgo.file_hash(qgo_rescore.SAMPLE) != plan["sample_sha256"]):
        raise ValueError("The original Thinking run does not match the frozen pilot contract")
    rows = read_rows(path)
    ids = {item for group in qgo.read_json(qgo_rescore.SAMPLE).values() for item in group}
    scored = [r for r in rows if r["parallel_id"] in ids]
    baseline = qgo_rescore.read_predictions(ORIGINAL_RUN, "thinking", rows, BATCH)
    if (len(baseline), len(scored)) != (768, 710):
        raise ValueError("The original Thinking run must be complete")
    qgo_rescore.prepare_proposed(ORIGINAL_RUN, out, rows, scored, plan, contract)
    prepared = qgo.read_json(out / "plan.json")
    qgo.lock_json(out / "reference.json", {"original_contract_sha256": qgo.file_hash(ORIGINAL_RUN / "contract.json"),
                  "original_predictions_sha256": qgo.file_hash(ORIGINAL_RUN / "thinking/predictions.sqlite"),
                  "scored_ids": [r["pair_id"] for r in scored], "bundle": prepared["bundle"]})
    return plan, prepared


def evidence_prefix(name, evidence):
    return f"{name}: {json.dumps(evidence, ensure_ascii=False, separators=(',', ':'))}\n\n" if evidence else ""


def instruct(out, original_plan):
    full_path = Path(original_plan["source"]) / "inputs.jsonl.gz"
    if qgo.file_hash(full_path) != original_plan["source_manifest_sha256"]:
        raise ValueError("The archived full held-out input manifest has changed")
    rows = read_rows(full_path)
    dependency = Counter(r["text_dependency"] for r in rows)
    n_items = len({r["parallel_id"] for r in rows})
    if (len(rows), n_items, dependency) != (6200, 208, {"dependent": 4280, "independent": 1920}):
        raise ValueError("Expected all 208 semantic items and 6,200 held-out pairs")
    if len({(r["source_language"], r["gui_language"]) for r in rows}) != 30:
        raise ValueError("The baseline sample must cover all 30 mismatch directions")
    pair_ids = {r["pair_id"] for r in rows}
    if len(pair_ids) != len(rows):
        raise ValueError("Duplicate held-out pair IDs")
    bundle = Path(original_plan["bundle"])
    source = bundle / "evaluation/localized_questions.jsonl.gz"
    manifest = qgo.read_json(source.with_name("manifest.json"))
    if (manifest["config"]["method"] != "stem-only-ppocrv5-labse-v1"
            or manifest["config"]["match_margin"] != 0.10
            or qgo.read_json(OCR_RUN / "manifest.json") != manifest):
        raise ValueError("The OCR journal does not belong to the frozen Proposed bundle")
    with a.local_rows(source) as stream:
        localized = a.index((r for r in a.json_lines(stream) if r["pair_id"] in pair_ids), lambda r: r["pair_id"])

    inputs = {arm: [] for arm in BASELINES}
    inventory_sizes = {}
    journal = OCR_RUN / "journal.sqlite"
    with closing(sqlite3.connect(f"{journal.as_uri()}?mode=ro", uri=True)) as db:
        for row in rows:
            key = row["pair_id"]
            edit = localized[key]
            identity = ("parallel_id", "source_language", "gui_language", "dimension",
                        "image_path", "image_sha256", "gold_answer")
            if (any(edit[k] != row[k] for k in identity) or edit["option_order"] != list("ABCD")
                    or qgo.prompt(dict(edit, question_stem=edit["original_stem"])) != row["question_raw"]):
                raise ValueError(f"Original item and Proposed bundle disagree at {key}")
            original = render(fields(dict(edit, question_stem=edit["original_stem"])))
            if edit["question_raw"] != original or edit["question"] != render(fields(edit)):
                raise ValueError(f"Unexpected text fields in the Proposed bundle at {key}")
            ocr_id = digest([row["image_sha256"], row["gui_language"]])
            entries = [db.execute("SELECT value FROM records WHERE stage=? AND id=?", params).fetchone()
                       for params in (("ocr_input", ocr_id), ("ocr", ocr_id), ("match", key))]
            if None in entries:
                raise ValueError(f"Missing frozen OCR or rewrite record at {key}")
            ocr_input, ocr, match = [json.loads(entry[0]) for entry in entries]
            if (any(ocr_input[k] != row[k] for k in ("image_sha256", "gui_language")) or ocr["status"] != "success"
                    or any(match[k] != edit[k] for k in ("question_stem", "question", "edits"))):
                raise ValueError(f"Frozen OCR or rewrite record does not match the published row at {key}")
            inventory = sorted(inventory_labels(ocr["visible_strings"]).values())
            applied = [[e["text"], e["replacement"]] for e in sorted(edit["edits"], key=lambda e: e["start"])]
            if any(replacement not in inventory for _, replacement in applied):
                raise ValueError(f"An applied replacement is absent from the frozen inventory at {key}")
            inventory_sizes[ocr_id] = len(inventory)
            variants = {
                "original": original,
                "proposed": edit["question"],
                "retrieved_hint": evidence_prefix("GUI label mappings (source, visible label)", applied) + original,
                "ocr_augmented": evidence_prefix("Visible GUI text", inventory) + original,
            }
            for arm, question in variants.items():
                inputs[arm].append(dict(row, question_raw=question))

    out.mkdir(parents=True, exist_ok=True)
    original = inputs["original"]
    offsets = {"original": list(range(0, len(rows), BATCH))}
    offsets.update({arm: offsets_for_change(original, inputs[arm]) for arm in BASELINES[1:]})
    manifests = {arm: store_gzip(out / f"{arm}.jsonl.gz", arm_rows) for arm, arm_rows in inputs.items()}
    load_localized_inputs(out / "original.jsonl.gz", bundle, "original")
    plan = {"bundle": str(bundle), "semantic_items": n_items, "scored_by_dependency": dict(dependency),
            "batch_size": BATCH, "rows_per_arm": len(rows), "batch_offsets": offsets, "manifests": manifests,
            "input_manifest_sha256": original_plan["source_manifest_sha256"], "bundle_inputs_sha256": qgo.file_hash(source),
            "ocr_screenshots": len(inventory_sizes), "max_ocr_candidates": max(inventory_sizes.values())}
    qgo.lock_json(out / "plan.json", plan)
    return plan


def prepare(out):
    reference, thinking_plan = thinking(out / "thinking")
    baselines = instruct(out / "instruct", reference)
    added = {arm: len(offsets) * BATCH for arm, offsets in baselines["batch_offsets"].items()}
    print(f"Thinking Proposed: {thinking_plan['scored_pairs']} scored pairs, "
          f"{thinking_plan['rerun_rows']} new solver rows.", flush=True)
    print(f"Instruct B3/B4: {baselines['rows_per_arm']} scored pairs, {baselines['semantic_items']} items. "
          f"New solver rows per arm: {added}. Max OCR candidates: {baselines['max_ocr_candidates']}.", flush=True)
