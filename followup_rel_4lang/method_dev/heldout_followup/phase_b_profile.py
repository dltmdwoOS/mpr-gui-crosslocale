"""Measure fixed-sample costs without changing solver journals."""

import time
import numpy as np

from .phase_b_inputs import OUT, OLD, CONFIG, a, p, q, w, quoted


def solver(work, split, inputs, predict):
    path = work / "cost.json"
    if path.exists():
        return
    tasks = q.read_json(OUT / "jobs.json")
    ids = [r["pair_id"] for r in tasks["samples"] if r["split"] == split]
    lookup = {r["input_id"]: r for r in inputs}
    result = {}
    for arm in ("original", "proposed", "inline", "adaptive"):
        filename = (
            OLD / split / (arm + ".jsonl.gz")
            if arm in ("original", "proposed")
            else OUT / f"{split}_{arm}.jsonl.gz"
        )
        texts = {r["pair_id"]: r["question_raw"] for r in p.oi.read_rows(filename)}
        rows = [dict(lookup[k], question_raw=texts[k]) for k in ids]
        predict(rows[:4])
        times = []
        tokens = []
        for _ in range(3):
            for i in range(0, len(rows), 4):
                start = time.monotonic()
                answers = predict(rows[i : i + 4])
                times.append(time.monotonic() - start)
                tokens.extend(x.prompt_token_count for x in answers)
        result[arm] = dict(
            batch4_ms=np.percentile(times, [50, 95]).tolist(),
            mean_prompt_tokens=float(np.mean(tokens)),
            rows_per_s=len(tokens) / sum(times),
        )
        result[arm]["batch4_ms"] = [v * 1000 for v in result[arm]["batch4_ms"]]
    a.write_json(path, result)


def preprocess(rows, labels):
    samples = q.read_json(OUT / "jobs.json")["samples"]
    by_id = {r["pair"]: r for r in rows}
    selected = [by_id[r["pair_id"]] for r in samples]
    with p.journal(OUT) as db:
        result = {}
        for size in (1, 4, 2):
            data = p.records(db, f"profile_{size}_0")
            if not data:
                continue
            predictions = [r for i in sorted(data, key=int) for r in data[i]["responses"]]
            found = matched = expected_count = 0
            for row, ans in zip(selected, predictions, strict=True):
                spans = {w.locate(row["payload"]["question_stem"], n) for n in ans["referents"]}
                refs = {(i, j) for i, j, _ in row["refs"]}
                found += len(spans)
                expected_count += len(refs)
                matched += len(spans & refs)
            result[f"batch{size}"] = dict(found=found, expected=expected_count, matched=matched)
        times = [p.records(db, f"profile_1_{n}") for n in range(3)]
        for mode in ("gemma", "adaptive"):
            costs = [
                0 if mode == "adaptive" and quoted(r["payload"]["question_stem"]) else run[str(i)]["seconds"]
                for run in times
                for i, r in enumerate(selected)
            ]
            result[mode] = dict(
                mean_seconds=float(np.mean(costs)), p50_p95=np.percentile(costs, [50, 95]).tolist()
            )
    result["archived_ocr_ms"] = [r["ocr_ms"] for r in samples]
    result["distinct_images"] = len({r["image"] for r in samples})
    return result


def embedding(selected, labels, tasks, path):
    from transformers import AutoModel, AutoTokenizer
    import torch
    import torch.nn.functional as functional
    from safetensors.torch import load_file

    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModel.from_pretrained(path, local_files_only=True, use_safetensors=True).eval()
    weights = load_file(path / "2_Dense/model.safetensors")

    @torch.inference_mode()
    def run(row, mode):
        inv = labels[row["image"]]
        names = row[mode]
        texts = sorted(set(inv.values()) | set(names)) if names and inv else []
        vectors = {}
        for i in range(0, len(texts), 32):
            block = texts[i : i + 32]
            inputs = tokenizer(
                block,
                padding=True,
                truncation=True,
                max_length=CONFIG["embedding"]["max_length"],
                return_tensors="pt",
            )
            cls = model(**inputs).last_hidden_state[:, 0]
            pooled = torch.tanh(functional.linear(cls, weights["linear.weight"], weights["linear.bias"]))
            vectors.update(zip(block, functional.normalize(pooled.float(), dim=1).numpy(), strict=True))
        split = time.monotonic()
        w.rewrite(dict(row["payload"], options=dict.fromkeys("ABCD", "")), names, inv, vectors, 0.10)
        return split

    for mode in ("names", "adaptive"):
        run(selected[0], mode)
        durations = []
        for _ in range(3):
            for row in selected:
                start = time.monotonic()
                middle = run(row, mode)
                durations.append([middle - start, time.monotonic() - middle])
        tasks[mode + "_uncached_embed_rewrite_seconds"] = np.percentile(durations, [50, 95], axis=0).tolist()
