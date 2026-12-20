"""Estimate the two stages from the recorded checkpoints and workloads."""

from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions

from . import additional as runner, additional_prep as prep, archive as a, qgo_baseline as q


def estimate(out, mock):
    previous = a.ARTIFACTS / "rel_translation_precision_pilot_v1/bf16_generations"
    records = [q.read_json(p) for p in previous.glob("*.json")]
    measured = sum(r["output_tokens"] for r in records) / sum(r["wall_seconds"] for r in records)
    if not (out / "ready.json").exists():
        return {"historic_gemma_batch1_output_tokens_per_second": round(measured, 2),
                "preprocess_hours_budget": [9, 20],
                "inference_hours_budget": [17, 28],
                "note": "Actual solver row counts depend on completed preprocessing and checkpoint reuse."}
    plan = runner.verify(out, mock)
    sets = {split: {name: runner.read_rows(out / split / f"{name}.jsonl.gz") for name in names}
            for split, names in (("heldout", prep.HELDOUT_ARMS), ("development", prep.DEV_ARMS))}
    seed, reuse = runner.seed_instruct(sets["heldout"], {} if mock else hardware_metadata(), software_versions(), mock)
    tally = {}
    for model in runner.MODELS:
        names = prep.DEV_ARMS if model == "qwen3_vl_8b" else prep.TRANSFER
        held = runner.planned_counts(sets["heldout"], seed if model == "qwen3_vl_8b" else {})
        dev = runner.planned_counts({arm: sets["development"][arm] for arm in names}, {})
        rows = sum(held.values()) + sum(dev.values())
        throughput = (.51, .80) if model == "qwen3_vl_8b" else (.64, 1.0)
        tally[model] = {"heldout_new_rows": sum(held.values()), "development_new_rows": sum(dev.values()),
                        "solver_hours_before_download": [round(rows * sec / 3600, 2) for sec in throughput]}
    return {"historic_gemma_batch1_output_tokens_per_second": round(measured, 2),
            "instruct_archived_reuse": reuse, "main_workload": tally,
            "note": "Solver ranges exclude checkpoint transfer and preflight. Mock rows are illustrative."}
