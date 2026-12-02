"""Rebuild the seven-solver REL and held-out tables from the archived predictions."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import io
import json
from pathlib import Path

from . import archive as a
from .statistics import stats


REPORT = "followup_rel_4lang/artifacts/mpr_gui_rel_margin010_20261201"
PRIOR = "ad9da10"
NEW = ("qwen3_vl_4b", "internvl35_8b", "uitars_15_7b", "minicpm_v45")
PDF = ("PDF_O", "PDF_T", "PDF_L-D-S", "PDF_L-D-H")
FIELDS = (
    "model", "population", "condition", "pair_id", "parallel_id", "gui_language", "source_language",
    "text_dependency", "current_edited", "generated_correct", "scored_correct", "parse_success",
)


def normalized(text):
    return " ".join(text.split())


def outcome(row, gold):
    return (
        int(row["parsed_generated_label"] == gold),
        int(row["scored_predicted_label"] == gold),
        int(row["parsed_generated_label"] in ("A", "B", "C", "D")),
    )


def local_predictions(path):
    with a.local_rows(path) as stream:
        return a.index(a.json_lines(stream), lambda row: row["input_id"])


def git_contract(path):
    if not path.endswith(".gz"):
        return a.git_json(path)
    with a.git_stream(path) as stream, gzip.GzipFile(fileobj=stream) as decoded:
        return json.load(decoded)


def original_predictions(path, kind, inputs, reverse):
    predictions = {}
    with a.rows_from_git(path) as stream:
        for row in stream:
            key = row["input_id"]
            if kind == "new_only":
                prefix, _, tail = key.partition("::")
                pair, _, condition = tail.rpartition("::")
                if prefix != "rel_orcf" or condition != "O":
                    continue
                key = reverse[pair]
            elif kind == "stem":
                if row["condition"] != "O":
                    continue
                key = reverse[row["pair_id"]]
            if key not in inputs:
                continue
            q = inputs[key]
            if (key in predictions or row["status"] != "success"
                    or normalized(q["question_raw"]) not in normalized(row["rendered_prompt"])
                    or row.get("gold_label", row.get("gold_answer", q["gold_answer"])) != q["gold_answer"]
                    or ("image_path" in row and not row["image_path"].endswith("/" + q["image_path"]))):
                raise ValueError(f"Original prediction does not match frozen pair {key}: {path}")
            predictions[key] = row
    return predictions


def historical_pdf(model, inputs, reverse, held):
    output = {condition: {} for condition in PDF}
    sources = {}
    for arm, names in (("OT", PDF[:2]), ("L", PDF[2:])):
        folder = a.held_path(model, arm)
        path = folder + "/predictions.jsonl.gz"
        contract = folder + "/run_contract.json"
        with a.rows_from_git(path) as stream:
            for row in stream:
                key = reverse[row["pair_id"]]
                name = names[("M_S", "M_H").index(row["condition"])]
                if (key not in held or key in output[name] or row["status"] != "success"
                        or row["gold_answer"] != inputs[key]["gold_answer"]
                        or (name == "PDF_O" and normalized(row["question"]) != normalized(inputs[key]["question_raw"]))):
                    raise ValueError(f"Historical {name} prediction does not match held-out pair {key}")
                output[name][key] = row
        sources[f"PDF_{arm}"] = {"archive_path": path, "contract_archive_path": contract}
    if any(rows.keys() != held.keys() for rows in output.values()):
        raise ValueError(f"Incomplete held-out controls for {model}")
    return output, sources


def add_rows(data, model, population, condition, predictions, inputs, dependency):
    target = data[model, population, condition]
    if target:
        raise ValueError(f"Duplicate condition {model}/{population}/{condition}")
    for key, prediction in predictions.items():
        q = inputs[key]
        item = q["parallel_id"]
        target[key] = dict(zip(FIELDS, (
            model, population, condition, key, item, q["gui_language"], q["source_language"],
            dependency[item], int(bool(q["edits"])), *outcome(prediction, q["gold_answer"]),
        ), strict=True))


def summarize(columns, conditions, inputs, dependency, held):
    common = set.intersection(*(set(conditions[name]) for name in columns))
    mismatch = {key for key in common if inputs[key]["source_language"] != inputs[key]["gui_language"]}
    edited = {key for key in common if inputs[key]["edits"]}
    dependent = {key for key in common if dependency[inputs[key]["parallel_id"]] == "dependent"}
    thai = {key for key in mismatch if inputs[key]["gui_language"] == "th"}
    scopes = {
        "all": common, "mismatch": mismatch, "edited": edited, "unedited_mismatch": mismatch - edited,
        "text_dependent": dependent & mismatch, "text_independent": mismatch - dependent, "gui_th": thai,
        "text_dependent_all": dependent, "text_independent_all": common - dependent,
    }
    if columns[0] != "REL_O":
        scopes.pop("mismatch")
        scopes["dependent_gui_th"] = dependent & thai
        scopes["without_source_issue"] = {key for key in common if not held[key]["source_issue"]}
    contrasts = {f"Current_minus_{name}": (columns.index("Current"), i)
                 for i, name in enumerate(columns) if name != "Current" and not (
                     "O" in columns and name in ("PDF_O", "PDF_T"))}
    result = {
        "columns": columns,
        "unparsed": {name: sum(1 - int(row["parse_success"]) for row in conditions[name].values())
                     for name in columns},
        "condition_rows": {name: len(conditions[name]) for name in columns},
    }
    for metric in ("generated", "scored"):
        field = metric + "_correct"
        result[metric] = {}
        for scope, keys in scopes.items():
            if not keys:
                continue
            summary = stats({k: inputs[k]["parallel_id"] for k in keys},
                            {k: [int(conditions[n][k][field]) for n in columns] for k in keys}, contrasts)
            summary["accuracy_pct"] = [round(100 * n / len(keys), 5) for n in summary["correct"]]
            result[metric][scope] = summary
        if columns[0] == "REL_O":
            current = conditions["Current"]
            result[metric]["current_full"] = {}
            for scope in ("all", "dependent", "independent"):
                rows = [row for row in current.values() if scope == "all" or row["text_dependency"] == scope]
                correct = sum(int(row[field]) for row in rows)
                result[metric]["current_full"][scope] = {
                    "n_pairs": len(rows), "correct": correct, "accuracy_pct": round(100 * correct / len(rows), 5),
                }
    return result


def run(report, out):
    provenance = a.git_json(f"{REPORT}/provenance.json", ref=PRIOR)
    frozen = a.ROOT / provenance["frozen_input_path"]
    with frozen.open("rb") as stream:
        if a.sha256_stream(stream) != provenance["frozen_input_sha256"]:
            raise ValueError("Frozen REL input checksum differs from the prior archive")
    with a.local_rows(frozen) as stream:
        inputs = a.index((row for row in a.json_lines(stream) if row["dimension"] == "rel"),
                         lambda row: row["pair_id"])
    reverse = {f"{row['parallel_id']}::{row['source_language']}::{row['gui_language']}": key
               for key, row in inputs.items()}
    dependency = {row["parallel_id"]: row["text_dependency"]
                  for row in a.git_json(a.DATA + "/manifest_366_6lang.json")["items"]}
    with a.rows_from_git(a.PREP + "/heldout_labels_PRIVATE.jsonl") as stream:
        held = a.index(stream, lambda row: reverse[row["pair_id"]])
    if len(inputs) != 13176 or len(held) != 6200:
        raise ValueError("Unexpected frozen release cardinality")
    if any(row["text_dependency"] != dependency[inputs[k]["parallel_id"]]
           or row["gold_answer"] != inputs[k]["gold_answer"] for k, row in held.items()):
        raise ValueError("Held-out labels differ from the frozen REL labels")
    data = defaultdict(dict)
    with a.git_stream(f"{REPORT}/paired_outcomes.csv.gz", ref=PRIOR) as raw, gzip.open(raw, "rt") as stream:
        for row in csv.DictReader(stream):
            data[row["model"], row["population"], row["condition"]][row["pair_id"]] = row
    paths = a.git("ls-tree", "-r", "--name-only", a.ARCHIVE).decode().splitlines()
    for model in NEW:
        predictions = report / "predictions" / f"{model}.jsonl.gz"
        current = local_predictions(predictions)
        if current.keys() != inputs.keys():
            raise ValueError(f"Current evaluation does not cover the frozen release: {model}")
        for key, q in inputs.items():
            row = current[key]
            if (row["status"] != "success" or row["gold_label"] != q["gold_answer"]
                    or not row["image_path"].endswith("/" + q["image_path"])
                    or normalized(q["question"]) not in normalized(row["rendered_prompt"])):
                raise ValueError(f"Current prediction does not match frozen pair {key}: {model}")
        add_rows(data, model, "REL_6x6", "Current", current, inputs, dependency)
        specs = (("remaining", "heldout") if model == "qwen3_vl_4b" else ("full",))
        model_contracts = {name: f"predictions/{model}.{name}.contract.json.gz" for name in specs}
        verified = set()
        for name, path in model_contracts.items():
            with a.local_rows(report / path) as stream:
                contract = json.load(stream)
            keys = set(contract["input_ids"])
            if (contract["question_version"] != "localized" or verified & keys
                    or len(keys) != len(contract["input_ids"]) or (
                        name == "heldout" and keys != held.keys())):
                raise ValueError(f"Unexpected localized evaluation contract: {path}")
            config = contract["model_config"]
            if any(current[k]["model_id"] != config["model_id"] or
                   current[k]["model_revision"] != config["revision"] or
                   current[k]["batch_size"] != contract["batch_size"] for k in keys):
                raise ValueError(f"Prediction settings differ from the archived contract: {path}")
            verified.update(keys)
        if verified != current.keys():
            raise ValueError(f"Prediction contracts do not cover {model}")
        with predictions.open("rb") as stream:
            predictions_sha256 = a.sha256_stream(stream)
        run_sources = provenance["models"].setdefault(model, {})
        if model == "qwen3_vl_4b":
            run_sources["Current_heldout"] = run_sources["Current"]
        run_sources["Current"] = {
            "scope": "All 13,176 REL rows", "path_in_repo": f"{REPORT}/predictions/{model}.jsonl.gz",
            "predictions_sha256": predictions_sha256, "contracts": model_contracts,
            "batch_size_counts": dict(Counter(row["batch_size"] for row in current.values())),
            "hardware": next(iter(current.values()))["hardware"],
            "software_versions": next(iter(current.values()))["software_versions"],
        }
        pdf, pdf_sources = historical_pdf(model, inputs, reverse, held)
        for name, source in pdf_sources.items():
            run_sources.setdefault(name, {}).update(source)
        if model == "internvl35_8b":
            path = next(x for x in paths if "/internvl35_rel6new/" in x and x.endswith("/full/predictions.jsonl.gz"))
            stem = next(x for x in paths if x.endswith("/rstem6_internvl35_8b/full/predictions.jsonl.gz"))
            original = original_predictions(path, "new_only", inputs, reverse)
            sides = (pdf["PDF_O"], original_predictions(stem, "stem", inputs, reverse))
            agreement = [(len(original.keys() & side.keys()),
                          sum(original[k]["parsed_generated_label"] == side[k]["parsed_generated_label"]
                              for k in original.keys() & side.keys())) for side in sides]
            if agreement != [(3707, 3707), (2844, 2844)]:
                raise ValueError(f"InternVL original archives disagree: {agreement}")
            original = sides[1] | sides[0] | original
            run_sources["REL_O"] = {
                "source_archive_paths": [path, pdf_sources["PDF_OT"]["archive_path"], stem],
                "overlapping_generated_labels": agreement, "rows": len(original),
            }
        else:
            path = next(x for x in paths if x.endswith(f"/6x6_{model}/full_6x6.jsonl.gz"))
            original = original_predictions(path, "full", inputs, reverse)
            run_sources["REL_O"] = {
                "archive_path": path, "recorded_batch_size": git_contract(path[:-3] + ".contract.json.gz")["batch_size"],
                "rows": len(original),
            }
        if len(original) != (11676 if model == "internvl35_8b" else 13176):
            raise ValueError(f"Unexpected original coverage for {model}")
        add_rows(data, model, "REL_6x6", "REL_O", original, inputs, dependency)
        if model != "qwen3_vl_4b":
            for name, rows in pdf.items():
                add_rows(data, model, "PDF_heldout", name, rows, inputs, dependency)
            add_rows(data, model, "PDF_heldout", "Current", {k: current[k] for k in held}, inputs, dependency)
        elif any(outcome(current[k], inputs[k]["gold_answer"])
                 != tuple(int(data[model, "PDF_heldout", "Current"][k][field]) for field in FIELDS[-3:]) for k in held):
            raise ValueError("The merged Qwen3-VL-4B result differs from the held-out predictions")

    summary = {"analysis": {"bootstrap_draws": 10000, "bootstrap_seed": 20261109, "resample_unit": "parallel_id"},
               "models": {}}
    for model in provenance["models"]:
        scopes = summary["models"][model] = {}
        for population, columns in (
            ("REL_6x6", ["REL_O", "Current"]),
            ("PDF_heldout", ["O", "T", "Current", *PDF] if model == "qwen3_vl_4b" else [*PDF, "Current"]),
        ):
            conditions = {name: data[model, population, name] for name in columns}
            scopes[population] = summarize(columns, conditions, inputs, dependency, held)
    out.mkdir(parents=True, exist_ok=True)
    a.write_json(out / "summary.json", summary)
    a.write_json(out / "provenance.json", provenance)
    temporary = out / ".paired_outcomes.csv.gz.tmp"
    with temporary.open("wb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            for rows in data.values():
                writer.writerows(rows.values())
    temporary.replace(out / "paired_outcomes.csv.gz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=a.ROOT / REPORT)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    run(args.report, args.out or args.report)
