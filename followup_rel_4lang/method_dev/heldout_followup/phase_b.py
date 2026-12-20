"""Resume a locked campaign with an ordered four-slot prediction cache."""

import argparse
from pathlib import Path
import resource
import shutil
import time
from types import SimpleNamespace

from .phase_b_inputs import OUT, OLD, SPLITS, a, prev, q, p, prepare
from . import phase_b_extract, phase_b_ground
from .additional_models import checkpoint, cleanup_completed
from .overnight import run_condition
from mpr_crosslocale.inference.answer_parser import parse_label


def check_space(minimum=32):
    import torch

    stats = dict(line.split() for line in Path("/sys/fs/cgroup/memory.stat").read_text().splitlines())
    free = int(Path("/sys/fs/cgroup/memory.max").read_text()) - int(
        Path("/sys/fs/cgroup/memory.current").read_text()
    )
    vram = torch.cuda.mem_get_info()[0] + torch.cuda.memory_reserved() - torch.cuda.memory_allocated()
    if (
        free + int(stats["inactive_file"]) < minimum * 2**30
        or vram < minimum * 2**30
        or (minimum >= 32 and shutil.disk_usage(OUT).free < 5 * 2**30)
    ):
        raise RuntimeError("Insufficient headroom")
    if minimum >= 32:
        torch.cuda.set_per_process_memory_fraction(0.91)


def manifest():
    files = list(OUT.glob("*.jsonl.gz")) + [OUT / "jobs.json"]
    sources = list(Path(__file__).parent.glob("phase_b*.py"))
    sources.extend(
        [
            Path(p.__file__),
            Path(prev.__file__),
            Path(prev.o.__file__),
            Path(p.w.__file__),
            Path(phase_b_ground.g.__file__),
            Path(__file__).with_name("additional_models.py"),
        ]
    )
    return {f.name: q.file_hash(f) for f in files + sources}


def controls(model):
    spec = prev.load_yaml(a.ROOT / "01_code/configs/models" / prev.MODELS[model])
    hardware = prev.hardware_metadata()
    software = prev.software_versions()
    prior = {name: p.oi.read_rows(OLD / "heldout" / (name + ".jsonl.gz")) for name in p.oi.BASELINES}
    seed, reason = (
        prev.seed_instruct(prior, hardware, software, False)
        if model == "qwen3_vl_8b"
        else ({}, "fresh controls")
    )
    contract = dict(
        ready_sha256=q.file_hash(OLD / "ready.json"),
        mode="gpu",
        hardware=hardware,
        software=software,
        model=spec,
        seed=42,
        batch_size=4,
        reuse=reason,
        reuse_sha256=p.digest(prev.seed_as_json(seed)) if seed else None,
        runner_sha256=q.file_hash(Path(prev.__file__)),
        batch_runner_sha256=q.file_hash(Path(prev.o.__file__)),
    )
    if contract != q.read_json(OLD / model / "contract.json"):
        raise ValueError("Archive contract mismatch " + model)
    return spec, seed


def restore(model, split, seed):
    work = OLD / model / split
    report = q.read_json(work / "summary.json")
    known = dict(seed) if split == "heldout" else {}
    predictions = {}
    original = p.oi.read_rows(OLD / split / "original.jsonl.gz")
    for name, count in zip(
        report["conditions"], report["generation_accuracy"]["all"]["correct"], strict=True
    ):
        rows = p.oi.read_rows(OLD / split / (name + ".jsonl.gz"))
        keys = prev.batch_keys(rows)
        compact = [row for i, key in enumerate(keys) if key not in known for row in rows[4 * i : 4 * i + 4]]
        fresh = prev.score.read_predictions(work, name, compact, 4)
        if len(fresh) != len(compact) or len(fresh) != report["new_rows"][name]:
            raise ValueError("Incomplete archive " + name)
        values = {}
        for key in keys:
            if key not in known:
                known[key] = [fresh[k] for k, _ in key]
            values.update({v["pair_id"]: v for v in known[key]})
        if sum(parse_label(values[r["pair_id"]]["response"]) == r["gold_answer"] for r in original) != count:
            raise ValueError("Archived score mismatch " + name)
        predictions[name] = values
    return original, known, predictions


def variants(model, split, original):
    arms = ["inline", "adaptive"]
    if split == "development":
        if model == "qwen3_vl_8b":
            arms.append("e5")
        arms.append("bge_m3")
    for name in arms:
        rows = p.oi.read_rows(OUT / f"{split}_{name}.jsonl.gz")
        if any(dict(x, question_raw=y["question_raw"]) != y for x, y in zip(rows, original, strict=True)):
            raise ValueError("Non-text difference")
        yield "b_" + name, rows


def plan():
    ready = prev.verify(OLD, False)
    jobs = q.read_json(OUT / "jobs.json")
    if jobs["bundle"] != ready["bundle"] or len(jobs["samples"]) != 192:
        raise ValueError("Unexpected bundle or profile size")
    totals = {}
    for model in prev.MODELS:
        spec, seed = controls(model)
        for split in SPLITS:
            orig, known, _ = restore(model, split, seed)
            amounts = prev.planned_counts(dict(variants(model, split, orig)), known)
            totals[model + "/" + split] = amounts
            print(model, split, amounts)
    if sum(sum(v.values()) for v in totals.values()) != 20900:
        raise ValueError("Unexpected MCQ total")
    q.lock_json(OUT / "plan.json", dict(manifest=manifest(), counts=totals, bundle=ready["bundle"]))


def run_mcq(model, spec, split, seed, adapter, plan_data):
    from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT
    import torch

    orig, known, preds = restore(model, split, seed)
    work = OUT / model / split
    work.mkdir(parents=True, exist_ok=True)
    inputs = prev.load_localized_inputs(
        OLD / split / "original.jsonl.gz", Path(plan_data["bundle"]), "original"
    )
    if [x["input_id"] for x in inputs] != [x["pair_id"] for x in orig]:
        raise ValueError("Batch order mismatch")
    timings = []

    def predict(batch):
        check_space(3)
        start = time.monotonic()
        result = adapter.generate_batch(
            batch,
            "mpr_label_only_v1",
            spec["generation"],
            system_prompt=ENGLISH_FIXED_PROMPT,
            score_labels=True,
        )
        torch.cuda.synchronize()
        timings.append(
            dict(
                seconds=time.monotonic() - start,
                peak_gib=torch.cuda.max_memory_reserved() / 2**30,
                rss_gib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20,
            )
        )
        return result

    if split == "development":
        smoke = p.oi.read_rows(OLD / "heldout" / "ocr_augmented.jsonl.gz")
        i = max(range(0, len(smoke), 4), key=lambda j: sum(len(x["question_raw"]) for x in smoke[j : j + 4]))
        batch = prev.load_localized_inputs(
            OLD / "heldout" / "ocr_augmented.jsonl.gz", Path(plan_data["bundle"]), "original"
        )
        check = predict(batch[i : i + 4])
        if len(check) != 4 or any(x.label_summary is None for x in check):
            raise ValueError("Solver smoke failed")
        print("OCR batch smoke", timings.pop())
    from .phase_b_profile import solver

    solver(work, split, inputs, predict)
    timings.clear()
    for name, rows in variants(model, split, orig):
        keys = prev.batch_keys(rows)
        offsets = [4 * i for i, k in enumerate(keys) if k not in known]
        if len(offsets) * 4 != plan_data["counts"][model + "/" + split][name]:
            raise ValueError("Reuse plan changed")
        ref = {r["pair_id"]: r for k in keys if k in known for r in known[k]}
        new_inputs = [dict(x, question_raw=y["question_raw"]) for x, y in zip(inputs, rows, strict=True)]
        values, _ = run_condition(work, name, rows, new_inputs, offsets, predict, 2, False, ref)
        preds[name] = values
        for key in keys:
            known.setdefault(key, [values[k] for k, _ in key])
        if timings:
            a.write_json(work / name / f"timing_{time.time_ns()}.json", timings)
            timings.clear()
    packed = [
        dict(
            meta=r,
            arms={
                k: [
                    parse_label(v[r["pair_id"]]["response"]),
                    v[r["pair_id"]]["scored_label"],
                    v[r["pair_id"]]["prompt_tokens"],
                ]
                for k, v in preds.items()
            },
        )
        for r in orig
    ]
    p.store_gzip(work / "outcomes.jsonl.gz", packed)
    print(model, split, "completed", len(packed))


def solve(model):
    import torch
    from transformers import set_seed
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter

    prev.verify(OLD, False)
    plan_data = q.read_json(OUT / "ready.json")
    if plan_data["manifest"] != manifest():
        raise ValueError("Phase B input or source changed")
    spec, seed = controls(model)
    work = OUT / model
    if (work / "complete.json").exists():
        cleanup_completed(spec, work)
        return
    check_space()
    with checkpoint(spec, work) as snapshot:
        # Newly downloaded weights may still occupy active file cache.
        # Require real RAM headroom for streaming and the full GPU reserve.
        check_space(12)
        if torch.cuda.mem_get_info()[0] < 32 * 2**30:
            raise RuntimeError("Insufficient VRAM after download")
        set_seed(42)
        adapter = _build_model_adapter(
            SimpleNamespace(attn_implementation=None, device_map="cuda:0"),
            {**spec, "model_id": str(snapshot)},
        )
        for split in SPLITS:
            run_mcq(model, spec, split, seed, adapter, plan_data)
        if model == "qwen3_vl_8b":
            torch.cuda.empty_cache()
            with p.journal(work) as db:
                phase_b_ground.run(adapter, plan_data["bundle"], db, check_space)
        a.write_json(
            work / "complete.json",
            dict(
                model=model,
                peak_reserved_gib=torch.cuda.max_memory_reserved() / 2**30,
                rss_gib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20,
            ),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["prepare", "plan", "extract", "freeze", "analyze", *prev.MODELS])
    stage = parser.parse_args().stage
    OUT.mkdir(exist_ok=True)
    if stage == "prepare":
        if not (OUT / "jobs.json").exists():
            prepare()
        plan()
    elif stage == "plan":
        plan()
    elif stage == "extract":
        check_space()
        phase_b_extract.extract()
    elif stage == "freeze":
        if not (OUT / "extraction.json").exists():
            raise ValueError("Gemma incomplete")
        if not (OUT / "robustness.json").exists():
            phase_b_extract.alignment()
        data = q.read_json(OUT / "plan.json")
        if data["manifest"] != manifest():
            raise ValueError("Plan mismatch")
        q.lock_json(OUT / "ready.json", data)
    elif stage == "analyze":
        from .phase_b_analysis import analyze

        analyze()
    else:
        solve(stage)


if __name__ == "__main__":
    main()
