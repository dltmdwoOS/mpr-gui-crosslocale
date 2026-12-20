"""Two independently resumable stages for the remaining MPR-GUI REL campaign."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path

from mpr_crosslocale.data.localized_inputs import load_localized_inputs
from mpr_crosslocale.inference.answer_parser import parse_label
from mpr_crosslocale.inference.runtime import hardware_metadata, load_yaml, software_versions

from . import additional_prep as p, archive as a, overnight as o, qgo_baseline as q, qgo_rescore as score
from .additional_models import checkpoint, cleanup_completed, solver_predictor
from .overnight_inputs import BASELINES, offsets_for_change, read_rows
from .statistics import stats

MODELS = {
    "qwen3_vl_8b": "qwen3_vl_8b_4090_channels_last.yaml",
    "internvl35_4b": "internvl3_5_4b_4090.yaml",
}


def verify(out, mock):
    path = out / "ready.json"
    if not path.is_file():
        raise SystemExit("Preprocessing is incomplete. Finish the preprocessing command first.")
    ready = q.read_json(path)
    if ready["mode"] != ("mock" if mock else "gpu") or ready["batch_size"] != p.SLOT_BATCH:
        raise ValueError("Ready manifest belongs to a different run mode or batch size")
    if ready["rows"] != {"heldout": 6200, "development": 4740}:
        raise ValueError("Unexpected frozen evaluation dimensions")
    for split, names in (("heldout", p.HELDOUT_ARMS), ("development", p.DEV_ARMS)):
        if set(ready["manifests"][split]) != set(names):
            raise ValueError(f"Missing frozen condition in {split}")
        for arm, digest in ready["manifests"][split].items():
            if q.file_hash(out / split / f"{arm}.jsonl.gz") != digest:
                raise ValueError(f"Frozen input file changed for {split}/{arm}")
    return ready


def batch_keys(rows):
    return [tuple((r["pair_id"], r["question_raw"]) for r in rows[i:i + p.SLOT_BATCH])
            for i in range(0, len(rows), p.SLOT_BATCH)]


def seed_instruct(arms, hardware, software, mock):
    if mock:
        return {}, "mock"
    previous = q.read_json(p.PRIOR / "contract.json")
    spec = load_yaml(a.ROOT / "01_code/configs/models" / MODELS["qwen3_vl_8b"])
    if (any(spec.get(key) != val for key, val in o.INSTRUCT.items()
            if key in ("model_id", "revision", "prompt_profile"))
            or {k: spec.get(k) for k in o.INSTRUCT["processor"]} != o.INSTRUCT["processor"]
            or {k: v for k, v in spec["generation"].items() if v is not None} != o.INSTRUCT["generation"]
            or (spec["dtype"], spec["attn_implementation"], spec["patch_embed_memory_format"], spec["model_family"])
            != ("bfloat16", "sdpa", "channels_last_3d", "qwen3_vl")):
        return {}, "previous Instruct model settings differ"
    if (previous["mode"], previous["hardware"], previous["software"], previous["config"]) != (
        "gpu", hardware, software, o.INSTRUCT
    ):
        return {}, "previous Instruct runtime differs"
    code = Path(q.qwen25vl.__file__)
    if q.file_hash(code) != previous["sources"][code.name]:
        return {}, "previous Instruct adaptor differs"
    seed = {}
    plan = q.read_json(p.PRIOR / "plan.json")
    if q.file_hash(p.PRIOR / "plan.json") != previous["plan_sha256"]:
        raise ValueError("Previous Instruct plan checksum mismatch")
    original = arms["original"]
    reference = {}
    for arm in BASELINES:
        path = p.PRIOR / f"{arm}.jsonl.gz"
        archived = o.checked_rows(path, plan["manifests"][arm])
        if archived != arms[arm]:
            return {}, f"previous {arm} input differs"
        offsets = plan["batch_offsets"][arm]
        derived = list(range(0, len(original), p.SLOT_BATCH)) if arm == "original" else offsets_for_change(original, archived)
        if offsets != derived:
            raise ValueError(f"Previous Instruct batch plan disagrees for {arm}")
        compact = [r for i in offsets for r in archived[i:i+p.SLOT_BATCH]]
        fresh = score.read_predictions(p.PRIOR, arm, compact, p.SLOT_BATCH)
        if len(fresh) != len(compact):
            raise ValueError(f"Previous Instruct predictions are incomplete for {arm}")
        predictions = {**reference, **fresh}
        if arm == "original":
            reference = fresh
        for key in batch_keys(archived):
            seed.setdefault(key, [predictions[i] for i, _ in key])
    return seed, "validated B3/B4 campaign"


def planned_counts(sets, seed):
    known = set(seed)
    result = {}
    for arm, rows in sets.items():
        keys = set(batch_keys(rows))
        result[arm] = p.SLOT_BATCH * len(keys - known)
        known |= keys
    return result


def run_split(work, arms, bundle, allowed, spec, predict, seed, mock):
    variants = {name: arms[name] for name in allowed}
    by_batch = dict(seed)
    original = variants["original"]
    edited = {a["pair_id"] for a, b in zip(original, variants["proposed"], strict=True) if a != b}
    group = o.groups(original, edited)
    input_rows = load_localized_inputs(work.parent.parent / work.name / "original.jsonl.gz", bundle, "original")
    predictions, counts = {}, {}
    for arm, rows in variants.items():
        keys = batch_keys(rows)
        offsets = [i * p.SLOT_BATCH for i, key in enumerate(keys) if key not in by_batch]
        reference = {r["pair_id"]: r for key in keys if key in by_batch for r in by_batch[key]}
        inputs = [dict(source, question_raw=row["question_raw"]) for source, row in zip(input_rows, rows, strict=True)
                  if source["input_id"] == row["pair_id"]]
        if len(inputs) != len(rows):
            raise ValueError(f"Portable row order differs for {work.name}/{arm}")
        values, fresh = o.run_condition(work, arm, rows, inputs, offsets, predict,
                                        spec["generation"]["max_new_tokens"], mock, reference)
        for key in keys:
            by_batch.setdefault(key, [values[i] for i, _ in key])
        predictions[arm] = values
        counts[arm] = len(fresh)
        print(f"{work.name}/{arm} complete. {len(fresh)} new rows, "
              f"{len(rows) - len(fresh)} from identical batches.", flush=True)

    names = list(predictions)
    controls = [(k, "original") for k in names if k != "original"]
    if work.name == "development":
        controls += [(k, "proposed") for k in names if k not in ("original", "proposed")]
        if "stem_options" in names:
            controls.append(("stem_options", "options_only"))
    else:
        controls += [("proposed", k) for k in names if k not in ("original", "proposed")]
    contrasts = {f"{i}_minus_{j}": (names.index(i), names.index(j)) for i, j in controls}
    result = {"conditions": names, "scored_pairs": len(original), "new_rows": counts,
            "generation_accuracy": o.paired(original, predictions, lambda r: parse_label(r["response"]), group, contrasts),
            "first_token_accuracy": o.paired(original, predictions, lambda r: r["scored_label"], group, contrasts)}
    if "stem_options" in predictions:
        observed = {}
        for row in original:
            pair, gold = row["pair_id"], row["gold_answer"]
            ans = {arm: int(parse_label(predictions[arm][pair]["response"]) == gold)
                   for arm in ("original", "proposed", "options_only", "stem_options")}
            observed[pair] = [ans["stem_options"] - ans["options_only"], ans["proposed"] - ans["original"]]
        result["stem_option_interaction"] = stats({r["pair_id"]: r["parallel_id"] for r in original},
                                                  observed, {"interaction": (0, 1)})["effects_pp"]["interaction"]
    return result


def mock_predict(batch):
    from mpr_crosslocale.inference.label_scoring import deterministic_mock_label_score

    return [q.qwen25vl.QwenGenerateOutput(r["gold_label"], "", 1, 1,
                                         deterministic_mock_label_score(r["gold_label"], r["gold_label"]))
            for r in batch]


def solve(out, mock):
    ready = verify(out, mock)
    hardware, software = ({} if mock else hardware_metadata()), software_versions()
    if not mock and not hardware["cuda_available"]:
        raise RuntimeError("CUDA is required for main inference")
    if not mock and not (out / "archived_analysis.json").is_file():
        from .additional_analysis import analyze

        analyze(out)
    bundle = Path(ready["bundle"])
    sets = {split: {name: read_rows(out / split / f"{name}.jsonl.gz") for name in names}
            for split, names in (("heldout", p.HELDOUT_ARMS), ("development", p.DEV_ARMS))}
    summaries = {}
    for model, path in MODELS.items():
        spec = load_yaml(a.ROOT / "01_code/configs/models" / path)
        work = out / model
        work.mkdir(exist_ok=True)
        seed, reason = seed_instruct(sets["heldout"], hardware, software, mock) if model == "qwen3_vl_8b" else ({}, "fresh controls")
        dev_names = p.DEV_ARMS if model == "qwen3_vl_8b" else p.TRANSFER
        q.lock_json(work / "contract.json", {"ready_sha256": q.file_hash(out / "ready.json"),
                    "mode": ready["mode"], "hardware": hardware, "software": software,
                    "model": spec, "seed": 42, "batch_size": 4, "reuse": reason,
                    "reuse_sha256": p.digest(seed_as_json(seed)) if seed else None,
                    "runner_sha256": q.file_hash(Path(__file__)),
                    "batch_runner_sha256": q.file_hash(Path(o.__file__))})
        done = work / "summary.json"
        if done.is_file():
            if not mock:
                cleanup_completed(spec, work)
            summaries[model] = q.read_json(done)
            continue
        if all((work / split / "summary.json").is_file() for split in sets):
            if not mock:
                cleanup_completed(spec, work)
            summaries[model] = {split: q.read_json(work / split / "summary.json") for split in sets}
            a.write_json(done, summaries[model])
            continue
        allocation = {"heldout": planned_counts(sets["heldout"], seed),
                      "development": planned_counts({name: sets["development"][name] for name in dev_names}, {})}
        print(f"{model} planned new rows by condition {allocation}", flush=True)
        for split in sets:
            (work / split).mkdir(exist_ok=True)
        with (nullcontext(None) if mock else checkpoint(spec, work)) as snapshot:
            predict = mock_predict if mock else solver_predictor(spec, snapshot)
            smoke = work / "ocr_preflight.json"
            if not mock and model == "internvl35_4b" and not smoke.is_file():
                rows = load_localized_inputs(out / "heldout/ocr_augmented.jsonl.gz", bundle, "original")
                start = max(range(0, len(rows), 4), key=lambda i: sum(len(x["question_raw"]) for x in rows[i:i+4]))
                results = predict(rows[start:start+4])
                if len(results) != 4 or any(r.label_summary is None or r.prompt_token_count <= 0 for r in results):
                    raise ValueError("InternVL longest OCR batch did not pass the solver preflight")
                a.write_json(smoke, {"offset": start, "prompt_tokens": [r.prompt_token_count for r in results]})
            result = {}
            for split, selected, reuse in (("heldout", p.HELDOUT_ARMS, seed), ("development", dev_names, {})):
                report_path = work / split / "summary.json"
                if report_path.is_file():
                    report = q.read_json(report_path)
                else:
                    report = run_split(work / split, sets[split], bundle, selected, spec, predict, reuse, mock)
                    a.write_json(report_path, report)
                result[split] = report
            predict = None
            if not mock:
                import torch
                torch.cuda.empty_cache()
        a.write_json(done, result)
        summaries[model] = result
    a.write_json(out / "summary.json", summaries)
    print(f"Main inference complete: {out / 'summary.json'}", flush=True)


def seed_as_json(seed):
    return [[key, values] for key, values in seed.items()]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("preprocess", "inference", "eta"))
    cli.add_argument("out", type=Path)
    cli.add_argument("--mock", action="store_true")
    cli.add_argument("--recover-from", type=Path)
    args = cli.parse_args()
    out = args.out.resolve()
    if args.recover_from is not None and (args.stage != "preprocess" or args.mock or args.recover_from.resolve() == out):
        cli.error("--recover-from requires GPU preprocessing with a separate output directory")
    if args.stage == "preprocess":
        out.mkdir(parents=True, exist_ok=True)
        lock = out / "preprocess_contract.json"
        sources = (Path(__file__), Path(p.__file__),
                   Path(__file__).with_name("additional_models.py"), Path(p.w.__file__))
        q.lock_json(lock, {"mode": "mock" if args.mock else "gpu",
                          "software": software_versions(),
                          "source_sha256": {path.name: q.file_hash(path) for path in sources}})
        if args.recover_from:
            from .additional_recovery import recover

            recover(args.recover_from.resolve(), out)
        p.prepare(out, args.mock)
        verify(out, args.mock)
        from .additional_eta import estimate

        eta = estimate(out, args.mock)
        a.write_json(out / "eta.json", eta)
        print(f"Projected main workload: {eta['main_workload']}", flush=True)
    elif args.stage == "inference":
        solve(out, args.mock)
    else:
        from .additional_eta import estimate

        print(json.dumps(estimate(out, args.mock), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
