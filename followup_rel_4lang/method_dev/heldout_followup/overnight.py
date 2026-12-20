"""Run the frozen Thinking Proposed and Instruct B3/B4 stages with batch journals."""

import argparse
from contextlib import closing
from fnmatch import fnmatchcase
import gzip
import json
import os
from pathlib import Path
import shutil
import sqlite3
import statistics
import time

from mpr_crosslocale.data.localized_inputs import load_localized_inputs
from mpr_crosslocale.inference.answer_parser import parse_label
from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions
from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT

from . import archive as a
from . import overnight_inputs as prepare
from . import qgo_baseline as qgo
from . import qgo_rescore as score
from .statistics import stats


INSTRUCT = {
    "model_id": "Qwen/Qwen3-VL-8B-Instruct",
    "revision": "0c351dd01ed87e9c1b53cbc748cba10e6187ff3b",
    "processor": {"min_pixels": 262144, "max_pixels": 2097152},
    "prompt_profile": "mpr_label_only_v1",
    "system_prompt": ENGLISH_FIXED_PROMPT,
    "generation": {"do_sample": False, "num_beams": 1, "max_new_tokens": 2},
}


def checked_rows(path, digest):
    if qgo.file_hash(path) != digest:
        raise ValueError(f"Input checksum changed at {path}")
    return prepare.read_rows(path)


def instruct_cache_paths():
    hub = Path(os.environ["HF_HUB_CACHE"]).resolve()
    directory = hub / ("models--" + INSTRUCT["model_id"].replace("/", "--"))
    if not hub.is_relative_to(a.ROOT.parent.resolve()) or directory.is_symlink():
        raise ValueError(f"Unexpected Instruct cache directory: {directory}")
    return hub, directory, directory / "snapshots" / INSTRUCT["revision"]


def instruct_snapshot(work):
    from huggingface_hub import HfApi, snapshot_download

    hub, directory, snapshot = instruct_cache_paths()
    marker = work / "cache.json"
    expected = {"target": str(directory), "revision": INSTRUCT["revision"]}
    if not marker.is_file():
        a.write_json(marker, {**expected, "created_by_run": not directory.exists()})
    if any(qgo.read_json(marker)[key] != val for key, val in expected.items()):
        raise ValueError("The Instruct cache ownership record changed")
    if not qgo.checkpoint_ready(snapshot, "chat_template.json"):
        patterns = ("*.json", "*.safetensors", "merges.txt")
        model, revision = INSTRUCT["model_id"], INSTRUCT["revision"]
        info = HfApi().model_info(model, revision=revision, files_metadata=True)
        required = [f for f in info.siblings if any(fnmatchcase(f.rfilename, p) for p in patterns)]
        missing = sum(f.size for f in required if not (snapshot / f.rfilename).is_file()
                      or (snapshot / f.rfilename).stat().st_size != f.size)
        if info.sha != revision or shutil.disk_usage(hub).free < missing + 4 * 2**30:
            raise RuntimeError(f"Cannot download pinned Instruct revision with {missing / 2**30:.2f} GiB missing plus 4 GiB reserve")
        print(f"Downloading or resuming {model}: at most {missing / 2**30:.2f} GiB missing", flush=True)
        path = Path(snapshot_download(model, revision=revision, cache_dir=hub, allow_patterns=patterns,
                                      max_workers=3, token=False))
        if path != snapshot or not qgo.checkpoint_ready(snapshot, "chat_template.json"):
            raise ValueError("Incomplete pinned Instruct checkpoint")
    return snapshot


def cleanup_instruct(work):
    marker = work / "cache.json"
    if not marker.is_file() or (work / "cache_cleanup.json").exists():
        return
    _, target, snapshot = instruct_cache_paths()
    if qgo.read_json(marker) != {"target": str(target), "revision": INSTRUCT["revision"], "created_by_run": True}:
        return
    if target.exists():
        if (not shutil.rmtree.avoids_symlink_attacks or target.resolve() != target
                or snapshot.parent.resolve() != snapshot.parent
                or {p.name for p in snapshot.parent.iterdir()} != {INSTRUCT["revision"]}
                or any(p.lstat().st_uid != os.getuid() for p in (target, *target.rglob("*")))):
            raise ValueError(f"Cannot verify exclusive ownership of completed Instruct cache: {target}")
        shutil.rmtree(target)
    a.write_json(work / "cache_cleanup.json", {"target": str(target), "result": "absent_after_cleanup"})
    print(f"Completed Instruct checkpoint cleared: {target}", flush=True)


def solver(stage, work, generation):
    """Load one CUDA adapter on first use and retain it across this stage's conditions."""
    adapter = None

    def predict(batch):
        nonlocal adapter
        if adapter is None:
            import torch
            from transformers import set_seed

            torch.set_num_threads(3)
            free, _ = torch.cuda.mem_get_info(0)
            if free < 24 * 2**30:
                raise RuntimeError(f"Need 24 GiB free VRAM at model start, found {free / 2**30:.2f} GiB")
            set_seed(42)
            if stage == "thinking":
                adapter = qgo.setup_adapter("thinking", work)
            else:
                snapshot = instruct_snapshot(work)
                adapter = qgo.qwen25vl.Qwen25VLAdapter(
                    model_id=str(snapshot), model_family="qwen3_vl", device_map="cuda:0",
                    dtype="bfloat16", attn_implementation="sdpa", patch_embed_memory_format="channels_last_3d",
                    processor_kwargs=INSTRUCT["processor"],
                )
        instruct = stage == "instruct"
        return adapter.generate_batch(batch, INSTRUCT["prompt_profile"] if instruct else "mpr_minimal_v1",
                                      generation, system_prompt=INSTRUCT["system_prompt"] if instruct else None,
                                      score_labels=instruct)

    return predict


def mock_predict(batch):
    return [qgo.qwen25vl.QwenGenerateOutput(f"<{r['gold_label']}>", "", 1, 1)
            for r in batch]


def run_batches(work, name, compact_rows, compact_inputs, predict, max_tokens, mock):
    stage = work / name
    stage.mkdir(exist_ok=True)
    with closing(sqlite3.connect(stage / "predictions.sqlite", timeout=20)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS batches (offset INTEGER PRIMARY KEY, records BLOB NOT NULL)")
        done = score.read_predictions(work, name, compact_rows, prepare.BATCH)
        if len(done) == len(compact_rows):
            return done
        initial = len(done)
        started = time.monotonic()
        needs_label_scores = not mock and max_tokens == INSTRUCT["generation"]["max_new_tokens"]
        for start in range(initial, len(compact_inputs), prepare.BATCH):
            batch = compact_inputs[start:start + prepare.BATCH]
            batch_start = time.monotonic()
            results = predict(batch)
            seconds = time.monotonic() - batch_start
            records = []
            for row, result in zip(batch, results, strict=True):
                if result.prompt_token_count <= 0 or not 0 < result.output_token_count <= max_tokens:
                    raise RuntimeError(f"Invalid generator token accounting at {row['input_id']}")
                label = result.label_summary.scored_predicted_label if result.label_summary else None
                if needs_label_scores and label not in ("A", "B", "C", "D"):
                    raise RuntimeError(f"Missing first-token score at {row['input_id']}")
                records.append({
                    "pair_id": row["input_id"], "response": result.raw_output, "output_tokens": result.output_token_count,
                    "prompt_tokens": result.prompt_token_count, "at_token_cap": result.output_token_count >= max_tokens,
                    "scored_label": label,
                })
            with db:
                db.execute("INSERT INTO batches VALUES (?, ?)", (start, gzip.compress(
                    json.dumps(records, ensure_ascii=False).encode(), compresslevel=3)))
            done.update((row["pair_id"], row) for row in records)
            if start == initial or len(done) % 80 == 0 or len(done) == len(compact_rows):
                eta = (len(compact_rows) - len(done)) * (time.monotonic() - started) / (len(done) - initial)
                print(f"{name}: {len(done)}/{len(compact_rows)} new rows stored, ETA {eta / 60:.1f} min "
                      f"(last batch {seconds:.1f}s)", flush=True)
    if len(done) != len(compact_rows):
        raise RuntimeError(f"Incomplete {name} journal")
    return done


def run_condition(work, name, rows, inputs, offsets, predict, max_tokens, mock, reference):
    compact = [i for start in offsets for i in range(start, start + prepare.BATCH)]
    new = run_batches(work, name, [rows[i] for i in compact], [inputs[i] for i in compact], predict, max_tokens, mock)
    fresh_ids = set(new)
    predictions = {r["pair_id"]: new[r["pair_id"]] if r["pair_id"] in fresh_ids else reference[r["pair_id"]]
                   for r in rows}
    if len(predictions) != len(rows):
        raise RuntimeError(f"Unexpected prediction denominator for {name}")
    return predictions, fresh_ids


def groups(rows, edited):
    result = {"all": rows}
    for field in ("text_dependency", "source_language", "gui_language"):
        for value in sorted({r[field] for r in rows}):
            result[f"{field}:{value}"] = [r for r in rows if r[field] == value]
    result["stem_changed"] = [r for r in rows if r["pair_id"] in edited]
    result["stem_unchanged"] = [r for r in rows if r["pair_id"] not in edited]
    return result


def paired(rows, predictions, get_label, groups_, contrasts):
    labels = {r["pair_id"]: [get_label(pred[r["pair_id"]]) for pred in predictions.values()] for r in rows}
    output = {}
    for name, subset in groups_.items():
        pairs = {r["pair_id"]: r["parallel_id"] for r in subset}
        if not pairs:
            continue
        values = {r["pair_id"]: [int(label == r["gold_answer"]) for label in labels[r["pair_id"]]] for r in subset}
        result = stats(pairs, values, contrasts)
        result["accuracy_pct"] = {m: round(100 * n / len(pairs), 4) for m, n in zip(predictions, result["correct"], strict=True)}
        result["unparsed"] = {m: sum(labels[k][i] is None for k in pairs) for i, m in enumerate(predictions)}
        result["recovery_regression"] = {contrast: [sum(v[i] > v[j] for v in values.values()),
                                                    sum(v[i] < v[j] for v in values.values())]
                                          for contrast, (i, j) in contrasts.items()}
        output[name] = result
    return output


def generation_diagnostics(rows, predictions):
    data = [predictions[r["pair_id"]] for r in rows]
    if not data:
        return {}
    lengths = sorted(r["output_tokens"] for r in data)
    return {"pairs": len(rows), "at_token_cap": sum(r["at_token_cap"] for r in data),
            "median_generated_tokens": statistics.median(lengths), "p90_generated_tokens": lengths[(9 * len(data) - 1) // 10]}


def lock_stage(work, mode, plan, config):
    sources = (__file__, prepare.__file__, score.__file__, qgo.__file__, qgo.qwen25vl.__file__)
    state = {"mode": mode, "plan_sha256": qgo.file_hash(work / "plan.json"), "batch_size": plan["batch_size"],
             "config": config, "software": software_versions(),
             "hardware": hardware_metadata() if mode == "gpu" else None,
             "sources": {Path(p).name: qgo.file_hash(Path(p)) for p in sources}}
    if mode == "gpu" and not state["hardware"]["cuda_available"]:
        raise RuntimeError("CUDA is required for this solver stage")
    qgo.lock_json(work / "contract.json", state)
    return state


def thinking(out, mock):
    work = out / "thinking"
    plan = qgo.read_json(work / "plan.json")
    reference = qgo.read_json(work / "reference.json")
    old_dir = Path(plan["original_run"])
    old_contract = qgo.read_json(old_dir / "contract.json")
    if (qgo.file_hash(old_dir / "contract.json") != reference["original_contract_sha256"]
            or qgo.file_hash(old_dir / "thinking/predictions.sqlite") != reference["original_predictions_sha256"]
            or old_contract["models"]["thinking"] != list(qgo.MODELS["thinking"])
            or old_contract["template_sha256"] != qgo.TEMPLATE_HASH or old_contract["seed"] != 42
            or old_contract["sources"][Path(qgo.qwen25vl.__file__).name] != qgo.file_hash(Path(qgo.qwen25vl.__file__))):
        raise ValueError("Original Thinking predictions or adapter differ from the locked reference")
    original = checked_rows(old_dir / "inputs.jsonl.gz", plan["original_manifest_sha256"])
    path = work / "inputs.jsonl.gz"
    proposed = checked_rows(path, plan["proposed_manifest_sha256"])
    if prepare.offsets_for_change(original, proposed) != plan["rerun_batch_offsets"]:
        raise ValueError("Proposed changed batches do not match the frozen plan")
    generation = plan["generation"]
    state = lock_stage(work, "mock" if mock else "gpu", plan, {"generation": generation,
                       "checkpoint": plan["thinking_checkpoint"], "seed": plan["seed"]})
    if not mock and (state["hardware"], state["software"]) != (old_contract["hardware"], old_contract["software"]):
        raise ValueError("Match the original Thinking hardware and software before replaying its batches")
    if (work / "summary.json").is_file():
        if not mock:
            qgo.cleanup_model("thinking", work)
        print("Thinking Proposed already completed", flush=True)
        return

    prior = score.read_predictions(old_dir, "thinking", original, prepare.BATCH)
    inputs = load_localized_inputs(path, Path(plan["bundle"]), "original")
    predict = mock_predict if mock else solver("thinking", work, generation)
    revised, fresh = run_condition(work, "proposed", proposed, inputs, plan["rerun_batch_offsets"],
                                   predict, generation["max_new_tokens"], mock, prior)
    edited = {old["pair_id"] for old, new in zip(original, proposed, strict=True) if old != new}
    ids = set(reference["scored_ids"])
    if (len(ids), len(prior), len(fresh)) != (plan["scored_pairs"], len(original), plan["rerun_rows"]):
        raise ValueError("Unexpected Thinking prediction coverage")
    scored = [r for r in original if r["pair_id"] in ids]
    group = groups(scored, edited)
    group["stem_unchanged_in_replayed_batch"] = [r for r in scored if r["pair_id"] in fresh - edited]
    preds = {"original": prior, "proposed": revised}
    contrasts = {"proposed_minus_original": (1, 0)}
    report = {"mode": state["mode"], "scored_pairs": len(scored), "rerun_rows": len(fresh),
              "reused_scored_rows": len(ids - fresh), "primary": "final_answer_accuracy"}
    for index, name in enumerate(("final_answer_accuracy", "bracket_format_accuracy")):
        report[name] = paired(scored, preds, lambda r: score.answer_labels(r["response"])[index], group, contrasts)
    report["generation"] = {name: {m: generation_diagnostics(rows, p) for m, p in preds.items()}
                            for name, rows in group.items()}
    a.write_json(work / "summary.json", report)
    if not mock:
        qgo.cleanup_model("thinking", work)
    print(f"Thinking Proposed complete: {work / 'summary.json'}", flush=True)


def instruct(out, mock):
    work = out / "instruct"
    plan = qgo.read_json(work / "plan.json")
    state = lock_stage(work, "mock" if mock else "gpu", plan, INSTRUCT)
    if (work / "summary.json").is_file():
        if not mock:
            cleanup_instruct(work)
        print("Instruct B3/B4 already completed", flush=True)
        return
    bundle = Path(plan["bundle"])
    generation = INSTRUCT["generation"]
    predict = mock_predict if mock else solver("instruct", work, generation)
    rows = {name: checked_rows(work / f"{name}.jsonl.gz", plan["manifests"][name]) for name in prepare.BASELINES}
    original = rows["original"]
    for name, variants in rows.items():
        offsets = (list(range(0, len(original), prepare.BATCH)) if name == "original"
                   else prepare.offsets_for_change(original, variants))
        if offsets != plan["batch_offsets"][name] or len(variants) != plan["rows_per_arm"]:
            raise ValueError(f"Batch offsets or denominator differ for {name}")
    # Verify that the first OCR-augmented batch can use the production settings before proceeding.
    if not mock and not (work / "ocr_smoke.json").is_file():
        ocr = load_localized_inputs(work / "ocr_augmented.jsonl.gz", bundle, "original")
        start = max(plan["batch_offsets"]["ocr_augmented"],
                    key=lambda i: sum(len(r["question_raw"]) for r in ocr[i:i + prepare.BATCH]))
        batch = ocr[start:start + prepare.BATCH]
        answers = predict(batch)
        if len(answers) != prepare.BATCH or any(v.label_summary is None or v.prompt_token_count <= 0 for v in answers):
            raise RuntimeError("The long OCR-augmented batch did not pass the production settings smoke")
        a.write_json(work / "ocr_smoke.json", {"batch_offset": start, "pair_ids": [r["input_id"] for r in batch],
                                               "prompt_tokens": [x.prompt_token_count for x in answers]})
        print("Longest-by-text OCR preflight batch passed", flush=True)

    edited = {o["pair_id"] for o, r in zip(original, rows["proposed"], strict=True) if o != r}
    g = groups(original, edited)
    predictions, reruns = {}, {}
    for name in prepare.BASELINES:
        file = work / f"{name}.jsonl.gz"
        inputs = load_localized_inputs(file, bundle, "original")
        predictions[name], fresh = run_condition(work, name, rows[name], inputs, plan["batch_offsets"][name],
                                                 predict, generation["max_new_tokens"], mock,
                                                 predictions.get("original", {}))
        reruns[name] = len(fresh)
        contrasts = {f"{c}_minus_original": (i, 0) for i, c in enumerate(predictions) if i}
        if "retrieved_hint" in predictions:
            contrasts["proposed_minus_retrieved_hint"] = (1, 2)
        if "ocr_augmented" in predictions:
            contrasts["retrieved_hint_minus_ocr_augmented"] = (2, 3)
            contrasts["proposed_minus_ocr_augmented"] = (1, 3)
        get_generated = (lambda r: score.answer_labels(r["response"])[0]) if mock else (lambda r: parse_label(r["response"]))
        report = {"mode": state["mode"], "conditions": list(predictions), "scored_pairs": len(original),
                  "new_rows": reruns, "primary": "generation_accuracy",
                  "generation_accuracy": paired(original, predictions, get_generated, g, contrasts)}
        if not mock:
            report["first_token_accuracy"] = paired(original, predictions, lambda r: r["scored_label"], g, contrasts)
        target = work / ("summary.json" if name == prepare.BASELINES[-1] else "completed_conditions.json")
        a.write_json(target, report)
        print(f"{name} complete: {target}", flush=True)
    if not mock:
        cleanup_instruct(work)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "thinking", "instruct", "finish"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    if args.stage == "plan":
        prepare.prepare(out)
    elif args.stage == "finish":
        results = {name: qgo.read_json(out / name / "summary.json") for name in ("thinking", "instruct")}
        if {r["mode"] for r in results.values()} != {"mock" if args.mock else "gpu"}:
            raise ValueError("Run modes differ across completed stages")
        a.write_json(out / "summary.json", results)
        print(f"Both stages complete: {out / 'summary.json'}", flush=True)
    else:
        {"thinking": thinking, "instruct": instruct}[args.stage](out, args.mock)


if __name__ == "__main__":
    main()
