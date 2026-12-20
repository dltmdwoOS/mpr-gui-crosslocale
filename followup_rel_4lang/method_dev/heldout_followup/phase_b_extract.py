"""Robustness and throughput checks, one CUDA model at a time."""

from collections import Counter
import gc
import time

import numpy as np

from .additional_models import checkpoint, text_generator, cleanup_completed
from .phase_b_inputs import OUT, CONFIG, bank, p, w, a, q


def timed_batch(generate, spec, payloads):
    prompts = [spec["prompt"] + "\n\n" + p.compact(x) for x in payloads]
    start = time.perf_counter()
    texts = generate(prompts, spec["generation"]["max_new_tokens"])
    results = []
    for payload, text in zip(payloads, texts, strict=True):

        def respond(user):
            if user == p.compact(payload):
                return {"raw_output": text.strip()}
            retry = generate([spec["prompt"] + "\n\n" + user], spec["generation"]["max_new_tokens"])
            return {"raw_output": retry[0].strip()}

        results.append(w.extract_referents(payload, respond, spec["retry"]))
    return results, time.perf_counter() - start


def benchmark(db, generate, spec, samples):
    import torch

    report = {}
    outputs = {}
    for size in (1, 4):
        try:
            timed_batch(generate, spec, samples[:size])
        except torch.cuda.OutOfMemoryError:
            if size == 1:
                raise
            size = 2
        if size == 2:
            gc.collect()
            torch.cuda.empty_cache()
            timed_batch(generate, spec, samples[:size])
        torch.cuda.reset_peak_memory_stats()
        times = []
        runs = []
        for repeat in range(3):
            stage = f"profile_{size}_{repeat}"
            done = p.records(db, stage)
            result = []
            for i in range(0, len(samples), size):
                key = str(i)
                if key not in done:
                    responses, seconds = timed_batch(generate, spec, samples[i : i + size])
                    done[key] = dict(responses=responses, seconds=seconds)
                    p.save(db, stage, {key: done[key]})
                times.append(done[key]["seconds"])
                result.extend(done[key]["responses"])
            runs.append(result)
            print(stage, len(result), "responses")
        outputs[size] = runs[0]
        report[size] = dict(
            batch_latency_s=np.percentile(times, [50, 95]).tolist(),
            throughput=len(samples) * 3 / sum(times),
            peak_reserved_gib=torch.cuda.max_memory_reserved() / 2**30,
            failures=sum(x["parse_failed"] for run in runs for x in run),
            retries=sum(len(x["calls"]) - 1 for run in runs for x in run),
            same_as_single=sum(
                set(x["referents"]) == set(y["referents"]) for x, y in zip(outputs[1], runs[0], strict=True)
            ),
        )
    return report


def extract():
    tasks = q.read_json(OUT / "jobs.json")
    spec = CONFIG["extractor"]
    work = OUT / "gemma"
    if (OUT / "extraction.json").exists():
        cleanup_completed(spec, work)
        return
    samples = [r["payload"] for r in tasks["samples"]]
    with checkpoint(spec, work) as path, p.journal(OUT) as db:
        generate = text_generator(spec, path)
        longest = max(tasks["remove"].values(), key=lambda x: len(x["question_stem"]))
        print("Gemma smoke", timed_batch(generate, spec, [longest])[1])
        report = benchmark(db, generate, spec, samples)
        done = p.records(db, "stripped")
        for key, payload in tasks["remove"].items():
            if key not in done:
                result, _ = timed_batch(generate, spec, [payload])
                p.save(db, "stripped", {key: result[0]})
                done[key] = result[0]
                if len(done) % 50 == 0:
                    print("stripped", len(done), "/", len(tasks["remove"]))
        if set(done) != set(tasks["remove"]):
            raise ValueError("Extraction coverage")
        a.write_json(
            OUT / "extraction.json",
            dict(
                profile=report,
                removed=len(done),
                parse_failures=sum(x["parse_failed"] for x in done.values()),
                archived_ocr_ms=np.percentile([r["ocr_ms"] for r in tasks["samples"]], [50, 95]).tolist(),
            ),
        )


def alignment():
    with p.journal(OUT) as db:
        stripped = p.records(db, "stripped")
    rows = p.oi.read_rows(OUT / "diagnostics.jsonl.gz")
    import sqlite3

    with sqlite3.connect((p.oi.OCR_RUN / "journal.sqlite").as_uri() + "?mode=ro", uri=True) as db:
        images = p.read_subset(db, "ocr", {r["image"] for r in rows})
    labels = {i: w.inventory_labels(im["visible_strings"]) for i, im in images.items()}
    vectors = bank("labse")
    tasks = q.read_json(OUT / "jobs.json")
    variants = []
    required = set()
    for r in rows:
        stem = r["payload"]["question_stem"]
        groups = {"gemma": r["names"], "quoted": r["rule"], "adaptive": r["adaptive"]}
        refs = {(i, j): t for i, j, t in r["refs"]}
        category = "single" if r["stripped"] else ("multiple_or_mixed" if r["rule"] else "no_rule_match")
        variants.append((r, category, stem, groups, refs))
        if r["stripped"]:
            new = tasks["remove"][r["stripped"]]["question_stem"]

            def shift(index):
                return index - sum(x < index for x in r["deleted"])

            moved = {(shift(i), shift(j)): t for (i, j), t in refs.items()}
            answer = stripped[r["stripped"]]["referents"]
            variants.append(
                (r, "removed", new, dict(gemma=answer, quoted=p.quoted(new), adaptive=answer), moved)
            )
    for r, _, _, groups, _ in variants:
        for names in groups.values():
            required.update(names)
        required.update(labels[r["image"]].values())
    missing = sorted(required - vectors.keys())
    work = OUT / "labse"
    from . import phase_b_profile

    costs = phase_b_profile.preprocess(rows, labels)
    sample_ids = {s["pair_id"] for s in tasks["samples"]}
    selected = [r for r in rows if r["pair"] in sample_ids]
    print("LaBSE missing strings", len(missing), "profile rows", len(selected))
    with checkpoint(CONFIG["embedding"], work) as path:
        if missing:
            vectors.update(w.encode(missing, CONFIG["embedding"], path))
        phase_b_profile.embedding(selected, labels, costs, path)
        a.write_json(OUT / "cost.json", costs)
        evaluate(variants, labels, vectors)


def evaluate(variants, labels, vectors):
    scores = {}
    seen = set()
    for r, category, stem, groups, refs in variants:
        for method, names in groups.items():
            key = "/".join((r["split"], category, method))
            counter = scores.setdefault(key, Counter())
            if (key, r["source"]) not in seen:
                seen.add((key, r["source"]))
                spans = {w.locate(stem, name) for name in names} - {None}
                counter.update(
                    sources=1,
                    found=len(spans),
                    expected=len(refs),
                    matched=len(spans & refs.keys()),
                    lm_calls=int(method == "gemma" or method == "adaptive" and category != "single"),
                )
            row = dict(question_stem=stem, options=dict.fromkeys("ABCD", ""))
            start = time.perf_counter()
            result = w.rewrite(row, names, labels[r["image"]], vectors, 0.1)
            needed = {
                pos: w.norm(t) for pos, t in refs.items() if t and w.norm(t) != w.norm(stem[slice(*pos)])
            }
            correct = sum(
                needed.get((e["start"], e["end"])) == w.norm(e["replacement"]) for e in result["edits"]
            )
            counter.update(
                pairs=1,
                required=len(needed),
                aligned=correct,
                edits=len(result["edits"]),
                rewrite_s=time.perf_counter() - start,
            )
    for counter in scores.values():
        for name, num, den in (
            ("precision", "matched", "found"),
            ("recall", "matched", "expected"),
            ("alignment_recall", "aligned", "required"),
        ):
            counter[name] = counter[num] / counter[den] if counter[den] else None
    a.write_json(OUT / "robustness.json", scores)
