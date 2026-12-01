"""Prepare and score the exact PDF held-out set with the frozen stem editor."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from mpr_crosslocale.data.localized_inputs import load_localized_inputs
from mpr_crosslocale.inference.prompts import build_prompt_text
from mpr_crosslocale.inference.runtime import load_yaml
from mpr_crosslocale.inference.system_prompts import build_system_prompt
from mpr_crosslocale.methods.selective_alignment.schemas import fields, render

from . import archive as a
from .statistics import stats

MODEL = "qwen3_vl_4b"
REFERENCE = "qwen3_vl_8b"
VERSIONS = {"original": "O", "translated": "T", "localized": "Current"}
N_PAIRS = 6200
N_ITEMS = 208
BATCH = 4
FULL_INPUT = "heldout_questions.jsonl.gz"
SMOKE_INPUT = "heldout_smoke.jsonl.gz"
TRANSLATION = a.PREP + "/package/solve_addon_H/followup_rel_6lang/method6/source/heldout_T.jsonl.gz"


def source_rows(path):
    with a.rows_from_git(path) as rows:
        return a.index(rows, lambda row: row["pair_id"])


def archived_controls(config):
    reference = a.held_path(REFERENCE, "OT")
    contract = a.git_json(reference + "/run_contract.json")
    if (contract["batch_size"] != BATCH or not contract["strict_batch_size"] or not contract["score_labels"]
            or contract["queue_order"] != "pair_id sorted; M_S, M_H adjacent"):
        raise ValueError("Unexpected Qwen3-VL-8B held-out queue")
    system_prompt, _, template = build_system_prompt("english_fixed", "en")
    if (contract["system_prompt"], contract["prompt_template_version"]) != (system_prompt, template):
        raise ValueError("Current system prompt differs from the Qwen3-VL-8B reference")
    settings = {key: value for key, value in config.items() if key not in {"model_id", "revision"}}
    comparable = {key: value for key, value in contract["model_config"].items() if key not in {"model_id", "revision"}}
    if settings != comparable or config != a.git_json(a.held_path(MODEL, "OT") + "/run_contract.json")["model_config"]:
        raise ValueError("Expected the archived Qwen3-VL-4B settings and the Qwen3-VL-8B inference profile")
    with a.rows_from_git(reference + "/predictions.jsonl.gz") as rows:
        records = list(rows)
    if len(records) != 2 * N_PAIRS or any(
        row["experiment_fingerprint"] != contract["experiment_fingerprint"] or
        row["batch_size"] != BATCH or row["status"] != "success" for row in records
    ):
        raise ValueError("Unexpected Qwen3-VL-8B prediction coverage")
    controls = a.index(records, lambda row: (row["pair_id"], row["condition"]))
    order = [row["pair_id"] for row in records if row["condition"] == "M_S"]
    if order != sorted(set(order)) or [(r["pair_id"], r["condition"]) for r in records] != [
        (pair, condition) for pair in order for condition in ("M_S", "M_H")
    ]:
        raise ValueError("Archived pair order disagrees with its contract")
    return order, controls, contract


def store_gzip(path, rows):
    data = gzip.compress(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8"), mtime=0,
    )
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Frozen input differs at {path}. Use a fresh output directory.")
    else:
        temp = path.with_name(f".{path.name}.tmp")
        temp.write_bytes(data)
        temp.replace(path)
    return hashlib.sha256(data).hexdigest()


def prepare(bundle, out, model_config):
    config = load_yaml(model_config)
    order, controls, reference = archived_controls(config)
    originals = a.inputs("heldout")
    labels = source_rows(a.PREP + "/heldout_labels_PRIVATE.jsonl")
    translations = source_rows(TRANSLATION)
    if not (set(order) == originals.keys() == labels.keys() == translations.keys()):
        raise ValueError("Archived held-out arms contain different pairs")
    source = bundle / "evaluation/localized_questions.jsonl.gz"
    manifest = json.loads((source.parent / "manifest.json").read_text(encoding="utf-8"))
    if manifest["config"]["match_margin"] != 0.10 or manifest["config"]["method"] != "stem-only-ppocrv5-labse-v1":
        raise ValueError("Expected the frozen PP-OCRv5/LaBSE 0.10 evaluation bundle")
    with a.local_rows(source) as stream:
        localized = a.index((row for row in a.json_lines(stream) if row["dimension"] == "rel"
                             and f'{row["parallel_id"]}::{row["source_language"]}::{row["gui_language"]}' in originals),
                            lambda row: f'{row["parallel_id"]}::{row["source_language"]}::{row["gui_language"]}')
    if localized.keys() != originals.keys():
        raise ValueError("Portable bundle does not contain every PDF held-out pair")
    frozen = []
    for pair in order:
        base, label, translated, current = originals[pair], labels[pair], translations[pair], localized[pair]
        original_question = render(fields(base))
        translation_question = render(fields(translated))
        old_o, old_t = (controls[pair, condition] for condition in ("M_S", "M_H"))
        if (original_question != old_o["question"] or original_question != current["question_raw"]
                or translation_question != old_t["question"] or translation_question != translated["question"]
                or len({row["image_sha256"] for row in (base, translated, current)}) != 1
                or not base["image_path"].endswith("/" + current["image_path"])
                or not translated["image_path"].endswith("/" + current["image_path"])
                or len({row["gold_answer"] for row in (label, translated, current, old_o, old_t)}) != 1
                or current["options"] != base["options"] or current["option_order"] != base["option_order"]
                or current["question"] != render(fields(current))
                or current["source_language"] == current["gui_language"]):
            raise ValueError(f"Question, labels or screenshot differ at {pair}")
        frozen.append({**current, "archive_pair_id": pair, "question_translated": translation_question,
                       "text_dependency": label["text_dependency"], "source_issue": label["source_issue"]})

    dependency = Counter(row["text_dependency"] for row in frozen)
    if (len(frozen) != N_PAIRS or len({r["parallel_id"] for r in frozen}) != N_ITEMS
            or dependency != {"dependent": 4280, "independent": 1920}):
        raise ValueError("Frozen evaluation does not reproduce the PDF sample")
    # Use one intact four-row group with a long reference prompt for the GPU smoke.
    blocks = [frozen[start:start+BATCH] for start in range(0, len(frozen), BATCH)]
    smoke = max(blocks, key=lambda group: max(
        controls[row["archive_pair_id"], condition]["prompt_token_count"]
        for row in group for condition in ("M_S", "M_H")
    ))
    out.mkdir(parents=True, exist_ok=True)
    full_hash = store_gzip(out / FULL_INPUT, frozen)
    smoke_hash = store_gzip(out / SMOKE_INPUT, smoke)
    load_localized_inputs(out / FULL_INPUT, bundle, "translated")
    a.write_json(out / "heldout_plan.json", {
        "archive_ref": a.ARCHIVE, "reference_solver": REFERENCE, "reference_batch_size": reference["batch_size"],
        "reference_queue_order": reference["queue_order"],
        "queue_order": "same sorted archive pair order in separate O, T and Current arms",
        "bundle": str(bundle), "batch_size": BATCH, "model_config": config,
        "n_items": N_ITEMS, "n_pairs": N_PAIRS, "text_dependency": dependency,
        "n_edited_pairs": sum(bool(row["edits"]) for row in frozen),
        "input_manifest_sha256": full_hash, "smoke_manifest_sha256": smoke_hash,
        "reference_software_versions": reference["software_versions"],
    })
    print(f"Verified {N_PAIRS} held-out pairs across {N_ITEMS} items", flush=True)


def summarize(out):
    plan = json.loads((out / "heldout_plan.json").read_text(encoding="utf-8"))
    if hashlib.sha256((out / FULL_INPUT).read_bytes()).hexdigest() != plan["input_manifest_sha256"]:
        raise ValueError("Held-out input bytes differ from the frozen plan")
    with a.local_rows(out / FULL_INPUT) as stream:
        items = a.index(a.json_lines(stream), lambda row: row["pair_id"])
    ids = list(items)
    contract = None
    predictions = {}
    text_keys = {"original": "question_raw", "translated": "question_translated", "localized": "question"}
    for version, name in VERSIONS.items():
        path = out / version / "predictions.jsonl"
        run = json.loads(path.with_suffix(".jsonl.contract.json").read_text(encoding="utf-8"))
        if (run.pop("question_version") != version or run["input_ids"] != ids
                or run["manifest_sha256"] != plan["input_manifest_sha256"] or run["model_config"] != plan["model_config"]
                or run["batch_size"] != BATCH or not run["explicit_pairs"] or not run["score_labels"]
                or run["device_map"] != "cuda:0" or run["system_prompt_mode"] != "english_fixed"
                or run["prompt_profile"] != "mpr_label_only_v1" or run["generation"] != plan["model_config"]["generation"]
                or (contract is not None and contract != run)):
            raise ValueError(f"Run contract differs for {name}")
        contract = run
        with path.open(encoding="utf-8") as stream:
            rows = a.index((row for row in a.json_lines(stream) if row["status"] == "success"), lambda r: r["input_id"])
        if rows.keys() != items.keys():
            raise ValueError(f"Prediction coverage differs for {name}")
        for key, row in rows.items():
            if (row["gold_label"] != items[key]["gold_answer"]
                    or row["image_path"] != str(Path(plan["bundle"]) / items[key]["image_path"])
                    or row["batch_size"] != BATCH
                    or build_prompt_text(items[key][text_keys[version]], run["prompt_profile"]) not in row["rendered_prompt"]):
                raise ValueError(f"Prediction inputs differ for {name} at {key}")
            if (row["hardware"], row["software_versions"]) != (run["hardware"], run["software_versions"]):
                raise ValueError(f"Prediction environment differs from its contract for {name} at {key}")
        predictions[name] = rows

    scopes = {
        "all": ids,
        "text_dependent": [k for k in ids if items[k]["text_dependency"] == "dependent"],
        "text_independent": [k for k in ids if items[k]["text_dependency"] == "independent"],
        "gui_th": [k for k in ids if items[k]["gui_language"] == "th"],
        "gui_not_th": [k for k in ids if items[k]["gui_language"] != "th"],
        "without_source_issue": [k for k in ids if not items[k]["source_issue"]],
    }
    contrasts = {"current_minus_T": (2, 1), "current_minus_O": (2, 0), "T_minus_O": (1, 0)}
    report = {"conditions": list(predictions), "batch_size": BATCH,
              "input_manifest_sha256": plan["input_manifest_sha256"],
              "hardware": contract["hardware"], "software_versions": contract["software_versions"],
              "bootstrap": {"draws": 10000, "seed": 20261109, "cluster": "parallel_id", "interval": 0.95}}
    for metric, field in (("generated", "parsed_generated_label"), ("scored", "scored_predicted_label")):
        scores = {k: [int(rows[k][field] == items[k]["gold_answer"]
                          and (metric == "scored" or rows[k]["parse_success"])) for rows in predictions.values()]
                  for k in ids}
        report[metric] = {}
        for scope, keys in scopes.items():
            result = stats({k: items[k]["parallel_id"] for k in keys}, scores, contrasts)
            result["accuracy_pct"] = {name: round(100 * count / len(keys), 4)
                                      for name, count in zip(predictions, result["correct"], strict=True)}
            report[metric][scope] = result
    report["unparsed"] = {name: sum(not row["parse_success"] for row in rows.values())
                          for name, rows in predictions.items()}
    a.write_json(out / "heldout_summary.json", report)
    print(json.dumps(report["generated"]["all"], ensure_ascii=False), flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--bundle", type=Path, required=True)
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--model-config", type=Path, required=True)
    commands.add_parser("summarize").add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if args.action == "prepare":
        prepare(args.bundle.resolve(), args.out.resolve(), args.model_config)
    else:
        summarize(args.out.resolve())


if __name__ == "__main__":
    main()
