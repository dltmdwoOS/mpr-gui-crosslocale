"""Run QGO and its Thinking parent on the fixed 24-item REL sample."""

import argparse
from collections import Counter
from pathlib import Path

from mpr_crosslocale.data.localized_inputs import load_localized_inputs
from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions

from . import archive as a
from . import qgo_baseline as baseline
from .frozen_rel_eval import store_gzip


SAMPLE = Path(__file__).parents[1] / "configs/qgo_rel_pilot_items.json"
GENERATION = {"do_sample": False, "num_beams": 1, "max_new_tokens": 4096,
              "eos_token_id": [151645, 151643], "pad_token_id": 151643}


def prepare(source, bundle, out):
    full_plan = baseline.read_json(source / "plan.json")
    full_path = source / "inputs.jsonl.gz"
    if (full_plan["archive"] != a.ARCHIVE or full_plan["pairs"] != baseline.N_PAIRS
            or full_plan["batch_size"] != baseline.BATCH_SIZE
            or full_plan["manifest_sha256"] != baseline.file_hash(full_path)):
        raise ValueError("Expected the verified full held-out QGO input manifest")
    with a.local_rows(full_path) as stream:
        full = list(a.json_lines(stream))
    items = {item: dependency for dependency, ids in baseline.read_json(SAMPLE).items() for item in ids}
    scored = [r for r in full if r["parallel_id"] in items]
    if ({r["parallel_id"]: r["text_dependency"] for r in scored} != items or len(items) != 24
            or len(scored) != 710 or Counter(r["text_dependency"] for r in scored) !=
            {"dependent": 470, "independent": 240}
            or len({(r["source_language"], r["gui_language"]) for r in scored}) != 30):
        raise ValueError("The fixed 24-item REL sample does not match its expected coverage")
    batches = [full[i:i + baseline.BATCH_SIZE] for i in range(0, len(full), baseline.BATCH_SIZE)]
    selected = [r for batch in batches if any(s["parallel_id"] in items for s in batch) for r in batch]
    if len(selected) != 768:
        raise ValueError("The 24-item subset no longer uses the expected 192 original batches")
    path = out / "inputs.jsonl.gz"
    digest = store_gzip(path, selected)
    inputs = load_localized_inputs(path, bundle, "original")
    baseline.lock_json(out / "plan.json", {"archive": a.ARCHIVE, "source": str(source),
                       "source_manifest_sha256": full_plan["manifest_sha256"], "bundle": str(bundle),
                       "manifest_sha256": digest, "sample_sha256": baseline.file_hash(SAMPLE),
                       "semantic_items": 24, "scored_pairs": 710, "solver_rows": len(selected),
                       "batch_size": baseline.BATCH_SIZE, "filler_pairs": len(selected) - len(scored)})
    print("Verified 24 items, 710 scored pairs and 768 rows in the original batches per model.", flush=True)
    return scored, selected, inputs


def inherit_qgo_cache(source, out):
    marker = source / "qgo/cache.json"
    target = out / "qgo/cache.json"
    if target.exists() or not marker.is_file() or (source / "qgo/cache_cleanup.json").exists():
        return
    _, directory, snapshot = baseline.cache_paths("qgo")
    _, revision, template = baseline.MODELS["qgo"]
    expected = {"target": str(directory), "revision": revision, "created_by_run": True}
    if baseline.read_json(marker) == expected and baseline.checkpoint_ready(snapshot, template):
        target.parent.mkdir(exist_ok=True)
        a.write_json(target, expected)
        print("Using the checkpoint downloaded by the superseded full QGO run.", flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("plan", "mock", "run"))
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    out = args.out.resolve()
    source = args.source.resolve()
    if out == source:
        raise ValueError("Use an output directory separate from the full run")
    out.mkdir(parents=True, exist_ok=True)
    scored, selected, inputs = prepare(source, args.bundle.resolve(), out)
    if args.stage == "plan":
        return
    mock = args.stage == "mock"
    hardware = None if mock else hardware_metadata()
    if not mock and not hardware["cuda_available"]:
        raise RuntimeError("CUDA is required for QGO evaluation")
    baseline.lock_json(out / "contract.json", {"mode": "mock" if mock else "gpu", "hardware": hardware,
                       "software": software_versions(), "manifest_sha256": baseline.file_hash(out / "inputs.jsonl.gz"),
                       "sources": {p.name: baseline.file_hash(p) for p in (
                           Path(__file__), Path(baseline.__file__), Path(baseline.qwen25vl.__file__),
                           Path(baseline.qwen3_memory.__file__), SAMPLE)},
                       "models": {k: list(v) for k, v in baseline.MODELS.items()},
                       "batch_size": baseline.BATCH_SIZE, "generation": GENERATION, "seed": 42,
                       "template_sha256": baseline.TEMPLATE_HASH})
    if not mock:
        inherit_qgo_cache(source, out)
    results = {}
    for arm in baseline.MODELS:
        previous = out / arm / "summary.json"
        if not mock and not previous.is_file():
            # Download before timing the inference loop. Resume still checks the checkpoint contract.
            previous.parent.mkdir(exist_ok=True)
            baseline.model_snapshot(arm, previous.parent)
        results[arm] = baseline.run_model(arm, out, inputs, GENERATION, mock)
        model_report = baseline.read_json(out / arm / "smoke_summary.json")
        selected_results = [results[arm][r["pair_id"]] for r in scored]
        model_report.update({"scored_pairs": len(scored), "filler_pairs": len(selected) - len(scored),
                             "scored_response_forms": dict(Counter(r["form"] for r in selected_results)),
                             "scored_at_token_cap": sum(r["at_token_cap"] for r in selected_results),
                             "scored_correct": sum(p["form"] == "marker" and p["label"] == r["gold_answer"]
                                                   for r, p in zip(scored, selected_results, strict=True))})
        a.write_json(previous, model_report)
        if not mock:
            baseline.cleanup_model(arm, previous.parent)
    report = baseline.summarize(scored, results)
    report.update({"scored_pairs": len(scored), "solver_rows_per_model": len(selected), "mode": "mock" if mock else "gpu"})
    a.write_json(out / "summary.json", report)
    print(report["statistics"]["terminal_marker"]["all"], flush=True)


if __name__ == "__main__":
    main()
