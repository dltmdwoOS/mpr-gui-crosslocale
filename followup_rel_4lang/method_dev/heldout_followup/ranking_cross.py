"""Optional frozen relevance cross-encoder. No answers, translations, mappings or screenshots."""

import os
from pathlib import Path
import time
import numpy as np

from .gui_ranking import best, shortlist
from .phase_b_inputs import p, a, q

MODEL = "BAAI/bge-reranker-v2-m3"
REV = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
TAGS = ("ce_name", "ce_context")


def offers(data, base, vectors):
    offers = {}
    for k, row in data.items():
        stem = row["question_stem"]
        for pos, original in base[k].items():
            if not 0 < original.confidence < 0.1:
                continue
            labels = sorted(row["inventory"].values())
            name = stem[slice(*pos)]
            scores = np.stack([vectors[t] for t in labels]) @ vectors[name]
            top = [labels[i] for i in shortlist(labels, scores)]
            if top[0] != original.winner:
                raise ValueError("Inconsistent candidate ordering")
            offers[k, pos] = (name, name + "\n" + stem, top)
    return offers


def score(requests):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    from huggingface_hub import snapshot_download
    import shutil

    cache = (a.ROOT.parent / ".cache/huggingface/hub").resolve()
    if Path(os.environ["HF_HUB_CACHE"]).resolve() != cache:
        raise ValueError("Use personal HF hub")
    stats = dict(line.split() for line in Path("/sys/fs/cgroup/memory.stat").read_text().splitlines())
    ram = (
        int(Path("/sys/fs/cgroup/memory.max").read_text())
        - int(Path("/sys/fs/cgroup/memory.current").read_text())
        + int(stats["inactive_file"])
    )
    if (
        not torch.cuda.is_available()
        or min(ram, torch.cuda.mem_get_info()[0]) < 12 * 2**30
        or shutil.disk_usage(cache).free < 6 * 2**30
    ):
        raise RuntimeError("Need 12 GiB available RAM and VRAM and 6 GiB free storage")
    torch.cuda.set_per_process_memory_fraction(0.24)
    started = time.perf_counter()
    path = snapshot_download(
        MODEL,
        revision=REV,
        cache_dir=cache,
        max_workers=2,
        allow_patterns=["*.json", "model.safetensors", "sentencepiece.bpe.model"],
    )
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = (
        AutoModelForSequenceClassification.from_pretrained(
            path, use_safetensors=True, local_files_only=True, dtype=torch.bfloat16
        )
        .eval()
        .to("cuda:0")
    )
    if model.config.num_labels != 1:
        raise ValueError("Expected one logit per pair")

    def run(pairs):
        with torch.inference_mode():
            encoded = tokenizer(
                pairs, padding=True, truncation=True, max_length=256, return_tensors="pt"
            ).to("cuda:0")
            logits = model(**encoded).logits.float().flatten().cpu().tolist()
            if len(logits) != len(pairs) or not np.isfinite(logits).all():
                raise ValueError("Invalid classifier output")
            return logits

    run(requests[:16])
    warm = time.perf_counter()
    scores = []
    for i in range(0, len(requests), 16):
        scores.extend(run(requests[i : i + 16]))
    return scores, dict(
        model=MODEL,
        revision=REV,
        load_download_warm_s=warm - started,
        score_s=time.perf_counter() - warm,
        pairs=len(scores),
        peak_gib=torch.cuda.max_memory_reserved() / 2**30,
    )


def add_cross(arms, data, vectors, out):
    base = arms["labse"]
    groups = offers(data, base, vectors)
    requests = sorted(
        {
            (query, t)
            for name, context, labels in groups.values()
            for query in (name, context)
            for t in labels
        }
    )
    identity = p.digest([MODEL, REV, q.file_hash(Path(__file__)), requests])
    path = out / "cross_scores.json"
    if not path.exists():
        values, timing = score(requests)
        a.write_json(path, dict(digest=identity, values=values, timing=timing))
    cache = q.read_json(path)
    if cache["digest"] != identity:
        raise ValueError("Stale cross-encoder scores")
    logits = dict(zip(requests, cache["values"], strict=True))
    for tag in TAGS:
        arms[tag] = {k: dict(group) for k, group in base.items()}
    for (k, pos), (name, context, labels) in groups.items():
        for tag, query in zip(TAGS, (name, context), strict=True):
            arms[tag][k][pos] = best(labels, [logits[query, t] for t in labels])
    return cache["timing"]
