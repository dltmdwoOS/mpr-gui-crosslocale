"""Validate frozen REL inputs, completed predictions, and solver cache cleanup."""

from __future__ import annotations

import argparse
import gzip
import json
import os
from pathlib import Path
import shutil

from mpr_crosslocale.data.validate_release import file_sha256
from mpr_crosslocale.inference.prompts import build_prompt_text
from mpr_crosslocale.inference.runtime import load_yaml

from .frozen_rel_eval import store_gzip


ROOT = Path(__file__).resolve().parents[3]
RELEASE = ROOT / "followup_rel_4lang/artifacts/mpr_gui_6x6_margin010_20261201/inputs"
REL_COUNT = 13_176
HELDOUT_COUNT = 6_200
PROFILE = "mpr_label_only_v1"
CHAIN_MODELS = {"OpenGVLab/InternVL3_5-8B", "ByteDance-Seed/UI-TARS-1.5-7B", "openbmb/MiniCPM-V-4_5"}


def load_jsonl(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def rel_rows(bundle):
    inputs = bundle / "evaluation/localized_questions.jsonl.gz"
    manifest = json.loads((inputs.parent / "manifest.json").read_text(encoding="utf-8"))
    config = manifest["config"]
    if config["match_margin"] != 0.10 or config["method"] != "stem-only-ppocrv5-labse-v1":
        raise ValueError("Expected the frozen LaBSE margin 0.10 bundle")
    if file_sha256(inputs) != file_sha256(RELEASE / inputs.name):
        raise ValueError("Bundle questions differ from the archived margin 0.10 evaluation input")
    rel = {row["pair_id"]: row for row in load_jsonl(inputs) if row["dimension"] == "rel"}
    if len(rel) != REL_COUNT or len({row["parallel_id"] for row in rel.values()}) != 366:
        raise ValueError("Expected 366 REL items and 13,176 unique pairs")
    return rel


def qwen_predictions(path, contract_input, expected, config):
    contract = json.loads(path.with_suffix(".jsonl.contract.json").read_text(encoding="utf-8"))
    required = {
        "model_config": config, "batch_size": 4, "seed": 42, "question_version": "localized",
        "system_prompt_mode": "english_fixed", "prompt_profile": PROFILE, "explicit_pairs": True,
        "device_map": "cuda:0", "manifest_sha256": file_sha256(contract_input),
        "score_labels": True, "execution_mode": "gpu", "num_shards": 1,
        "generation": config["generation"], "attn_implementation": config["attn_implementation"],
    }
    if any(contract.get(key) != value for key, value in required.items()):
        raise ValueError(f"Qwen execution settings differ in {path}")
    if len(contract["input_ids"]) != len(expected) or set(contract["input_ids"]) != set(expected):
        raise ValueError(f"Unexpected Qwen input IDs in {path}")
    results = {}
    for pred in load_jsonl(path):
        if pred["status"] != "success":
            continue
        pair = pred["input_id"]
        row = expected.get(pair)
        if (row is None or pair in results or pred["batch_size"] != 4 or pred["gold_label"] != row["gold_answer"]
                or pred["model_revision"] != config["revision"]
                or not pred["image_path"].endswith("/" + row["image_path"])
                or build_prompt_text(row["question"], PROFILE) not in pred["rendered_prompt"]):
            raise ValueError(f"Mismatched or duplicate Qwen prediction for {pair}")
        results[pair] = pred
    if results.keys() != expected.keys():
        raise ValueError(f"Missing {len(expected.keys() - results.keys())} successful Qwen predictions in {path}")
    return results


def qwen_inputs(rel, heldout, config):
    contract_input = heldout / "heldout_questions.jsonl.gz"
    prior_rows = list(load_jsonl(contract_input))
    prior = {row["pair_id"]: row for row in prior_rows}
    if len(prior_rows) != HELDOUT_COUNT or len(prior) != HELDOUT_COUNT:
        raise ValueError("Expected the completed Qwen held-out set of 6,200 unique pairs")
    fields = ("question", "question_raw", "image_path", "image_sha256", "gold_answer")
    for pair, row in prior.items():
        if pair not in rel or any(row[key] != rel[pair][key] for key in fields):
            raise ValueError(f"Previously solved Qwen input differs from the frozen REL bundle for {pair}")
    done = qwen_predictions(heldout / "localized/predictions.jsonl", contract_input, prior, config)
    remaining = {pair: row for pair, row in rel.items() if pair not in prior}
    return done, remaining


def completed_frozen_run(out, inputs, expected, config, batch):
    predictions = out / "predictions.jsonl"
    contract_path = out / "predictions.jsonl.contract.json"
    summary_path = out / "summary.json"
    if not all(path.is_file() and path.stat().st_size for path in
               (predictions, contract_path, summary_path, out / "summary.csv")):
        return False
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    required = {
        "model_config": config, "seed": 42, "question_version": "localized", "batch_size": batch,
        "score_labels": True, "execution_mode": "gpu", "num_shards": 1,
        "manifest_sha256": file_sha256(inputs), "prompt_profile": PROFILE, "system_prompt_mode": "english_fixed",
        "generation": config["generation"], "attn_implementation": config["attn_implementation"],
    }
    if any(contract.get(key) != value for key, value in required.items()):
        raise ValueError(f"Existing predictions are from a different REL run: {predictions}")
    if len(contract["input_ids"]) != len(expected) or set(contract["input_ids"]) != expected.keys():
        raise ValueError(f"Existing REL contract has unexpected input IDs: {contract_path}")
    successful = set()
    for row in load_jsonl(predictions):
        if row["status"] != "success":
            continue
        key = row["input_id"]
        source = expected.get(key)
        if (source is None or key in successful or row["model_revision"] != config["revision"]
                or row["model_id"] != config["model_id"] or row["batch_size"] != batch
                or row["gold_label"] != source["gold_answer"]
                or not row["image_path"].endswith("/" + source["image_path"])):
            raise ValueError(f"Unexpected successful REL prediction for {key}")
        successful.add(key)
    return successful == expected.keys() and summary["counts"]["success"] == len(expected)


def evict_solver_cache(hub, config, workspace):
    model_id, revision = config["model_id"], config["revision"]
    if model_id not in CHAIN_MODELS:
        raise ValueError(f"Model is outside the three frozen chain stages: {model_id}")
    hub = hub.resolve()
    target = hub / ("models--" + model_id.replace("/", "--"))
    if not hub.is_relative_to(workspace.resolve()):
        raise ValueError(f"HF cache is outside the workspace: {hub}")
    if not os.path.lexists(target):
        print(f"Model cache already absent: {model_id}", flush=True)
        return
    snapshots = target / "snapshots"
    if (not shutil.rmtree.avoids_symlink_attacks or not target.is_dir() or target.resolve() != target
            or snapshots.resolve() != snapshots or {p.name for p in snapshots.iterdir()} != {revision}):
        raise ValueError(f"Cache is not the single expected model revision: {target}")
    if target.lstat().st_uid != os.getuid() or any(p.lstat().st_uid != os.getuid() for p in target.rglob("*")):
        raise ValueError(f"Cache contains entries owned by another user: {target}")
    shutil.rmtree(target)
    if os.path.lexists(target):
        raise RuntimeError(f"Model cache still exists after cleanup: {target}")
    print(f"Removed completed solver cache: {target}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("verify", "prepare", "merge", "finish"))
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--heldout", type=Path)
    parser.add_argument("--model-config", type=Path)
    parser.add_argument("--batch-size", type=int)
    args = parser.parse_args()
    rel = rel_rows(args.bundle)
    if args.step == "verify":
        print(f"Verified REL bundle with {len(rel):,} frozen rows", flush=True)
        return
    config = load_yaml(args.model_config)
    if args.step == "finish":
        inputs = args.bundle / "evaluation/localized_questions.jsonl.gz"
        if not completed_frozen_run(args.out, inputs, rel, config, args.batch_size):
            print(f"REL predictions or summary not complete in {args.out}", flush=True)
            raise SystemExit(3)
        print(f"Verified {len(rel):,} successful REL predictions for {config['model_id']}", flush=True)
        evict_solver_cache(Path(os.environ["HF_HUB_CACHE"]), config, ROOT.parent)
        return
    done, remaining = qwen_inputs(rel, args.heldout, config)
    pending_input = args.out / "remaining_questions.jsonl.gz"
    if args.step == "prepare":
        store_gzip(pending_input, remaining.values())
        store_gzip(args.out / "remaining_smoke.jsonl.gz", list(remaining.values())[:4])
        print(f"Qwen3-VL-4B {len(done):,} reused pairs, {len(remaining):,} to solve", flush=True)
        return
    new = qwen_predictions(args.out / "remaining/predictions.jsonl", pending_input, remaining, config)
    combined = done | new
    final = args.out / "predictions.jsonl"
    temporary = final.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for pair in rel:
            stream.write(json.dumps(combined[pair], ensure_ascii=False) + "\n")
    temporary.replace(final)
    print(f"Combined {len(combined):,} predictions from the existing held-out and new REL runs", flush=True)


if __name__ == "__main__":
    main()
