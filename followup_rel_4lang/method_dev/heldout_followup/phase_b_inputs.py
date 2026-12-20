"""Frozen REL Phase B inputs and metadata-only replay."""

import gzip
import json
from pathlib import Path
import re

import numpy as np

from . import additional as prev, additional_prep as p, archive as a, qgo_baseline as q
from .diagnostics import mappings, expected
from ..stem_only import worker as w

OLD = a.ARTIFACTS / "rel_additional_v1_recovered"
OUT = a.ARTIFACTS / "rel_phase_b_v1"
GROUND = a.ROOT / "followup_rel_4lang/artifacts/qwen3_single4090_20261107/grounding_main_orcf"
CONFIG = q.read_json(p.oi.OCR_RUN / "manifest.json")["config"]
SPLITS = ("development", "heldout")


def quoted(stem):
    marks = [(i, c) for i, c in enumerate(stem) if any(c in pair for pair in w.QUOTES)]
    if tuple(c for i, c in marks) not in w.QUOTES:
        return None
    for i, c in marks:
        if c in "'’" and 0 < i < len(stem) - 1 and stem[i - 1].isalnum() and stem[i + 1].isalnum():
            return None
    (left, _), (right, _) = marks
    name = stem[left + 1 : right].strip()
    if w.locate(stem, name) is not None:
        return left, right, name


def inline(row):
    stem = row["question_stem"]
    end = len(stem)
    for edit in sorted(row["edits"], key=lambda e: -e["start"]):
        i, j = edit["start"], edit["end"]
        if not 0 <= i < j <= end or stem[i:j] != edit["text"]:
            raise ValueError(row["pair_id"])
        stem = stem[:j] + " (" + edit["replacement"] + ")" + stem[j:]
        end = i
    return stem


def bank(name):
    folder = a.ARTIFACTS / "text_dependent_components_v1"
    paths = list(folder.glob(name + "-*.npz"))
    if name != "bge_m3":
        paths.insert(0, a.ARTIFACTS / "rstem_embedding_v1" / (name + ".npz"))
    if name == "labse":
        paths.append(p.LABSE_EXTRA)
    paths.append(OLD / (name + "-new.npz"))
    vectors = {}
    for path in paths:
        with np.load(path, allow_pickle=False) as data:
            keys, matrix = data["texts"].tolist(), data["matrix"]
            p.validate_vectors(name, keys, matrix, path)
            vectors.update(zip(keys, matrix, strict=True))
    return vectors


def calibrated(rows, names, labels, vectors):
    # Largest admissible gap controls whether a question has any accepted name.
    gaps = []
    folds = np.array([int(a.text_hash(r["parallel_id"]), 16) % 5 for r in rows])
    target = np.array([bool(r["edits"]) for r in rows])
    for r, group in zip(rows, names, strict=True):
        inv = labels[p.ocr_key(r)]
        choices = sorted(inv.values())
        best = -1.0
        if choices and group:
            matrix = np.stack([vectors[t] for t in choices])
            for name in group:
                if w.norm(name) in inv:
                    continue
                scores = matrix @ vectors[name]
                index = int(np.argmax(scores))
                if any(rx.findall(name) != rx.findall(choices[index]) for rx in (w.NUMBER, w.IDENTIFIER)):
                    continue
                gap = float(scores[index]) - float(np.partition(scores, -2)[-2]) if len(scores) > 1 else 3.0
                best = max(best, gap)
        gaps.append(best)
    cuts = []
    for fold in range(5):
        values = np.array(gaps)[folds != fold]
        cut, freq = np.unique(values[values > 0], return_counts=True)
        idx = np.argmin(abs(np.cumsum(freq[::-1]) - target[folds != fold].sum()))
        cuts.append(float(cut[::-1][idx]))
    return cuts, [
        w.rewrite(r, ns, labels[p.ocr_key(r)], vectors, cuts[f])["question_stem"]
        for r, ns, f in zip(rows, names, folds, strict=True)
    ]


def grounding(dev):
    from followup_rel_4lang.grounding_eval import run_qwen3_grounding as g

    contract = q.read_json(GROUND / "run_contract.json")
    if contract["prompt_template"] != g.PROMPT or contract["revision"] != g.REVISION:
        raise ValueError("Grounding contract changed")
    by_key = {"::".join(r[k] for k in ("parallel_id", "source_language", "gui_language")): r for r in dev}
    protocol = a.ROOT / "followup_rel_4lang/results/grounding_protocol_inputs_v3/grounding_pairs.jsonl"
    questions = {r["pair_id"]: r for r in g.read_jsonl(protocol) if r["split"] == "main"}
    tag = re.compile(r"<ref>(.*?)</ref>")
    groups = []
    for group in json.load(gzip.open(GROUND / "input_plan.json.gz")):
        original, reference = group["trials"][:2]
        key = original["pair_id"]
        r = by_key[key]
        text = original["marked_text"]
        marked = questions[key]["question_O"]
        match = tag.search(marked)
        source = match[1]
        if (
            original["condition"] != "O"
            or reference["condition"] != "R"
            or tag.sub("", text) != tag.sub("", reference["marked_text"])
            or tag.search(text)[1] != source
            or tag.search(reference["marked_text"])[1] != tag.search(questions[key]["question_R"])[1]
            or original["image_sha256"] != r["image_sha256"]
            or tag.sub(r"\1", marked) != r["question_stem"]
        ):
            raise ValueError(key)
        target = next(
            (e["replacement"] for e in r["edits"] if e["start"] == match.start() and e["text"] == source),
            None,
        )
        texts = [text, reference["marked_text"]]
        for label in (target, f"{source} ({target})" if target else None):
            texts.append(tag.sub(lambda m: f"<ref>{label}</ref>", text) if label else text)
        groups.append(
            dict(
                pair_id=key,
                parallel_id=r["parallel_id"],
                image_path=r["image_path"],
                image_sha256=r["image_sha256"],
                image_size=original["image_size"],
                gt_bbox=original["gt_bbox"],
                texts=texts,
            )
        )
    if len({r["pair_id"] for r in groups}) != 1896:
        raise ValueError("Grounding scope")
    p.store_gzip(OUT / "ground.jsonl.gz", groups)


def prepare():
    ready = prev.verify(OLD, False)
    bundle, _, held, dev, extract, ocr, _, config = p.load_data()
    if config != CONFIG:
        raise ValueError("Method changed")
    refs = mappings()
    labse = bank("labse")
    labels = {k: w.inventory_labels(v["visible_strings"]) for k, v in ocr.items()}
    jobs = {}
    cuts = {}
    diagnostics = []
    samples = []
    for split, rows in zip(SPLITS, [dev, held], strict=True):
        originals = p.oi.read_rows(OLD / split / "original.jsonl.gz")
        prev.load_localized_inputs(OLD / split / "original.jsonl.gz", bundle, "original")
        by_id = {r["pair_id"]: r for r in rows}
        rows = [by_id[o["pair_id"]] for o in originals]
        names = []
        sources = {}
        for r in rows:
            payload = p.source_payload(r)
            key = p.digest(payload)
            names.append(extract[key]["referents"])
            sources.setdefault(key, (payload, r))
        for lang in sorted({r["source_language"] for r in rows}):
            chosen = sorted(k for k, (payload, _) in sources.items() if payload["source_language"] == lang)[
                :16
            ]
            for k in chosen:
                payload, r = sources[k]
                samples.append(
                    dict(
                        key=k,
                        payload=payload,
                        split=split,
                        pair_id=r["pair_id"],
                        ocr_ms=ocr[p.ocr_key(r)]["runtime_ms"],
                        image=r["image_sha256"],
                    )
                )
        stems = {"inline": [inline(r) for r in rows], "adaptive": []}
        for r, ns in zip(rows, names, strict=True):
            quote = quoted(r["question_stem"])
            inv = labels[p.ocr_key(r)]
            base = w.rewrite(r, ns, inv, labse, 0.1)
            if base["question_stem"] != r["frozen_proposed_stem"]:
                raise ValueError("V1 replay")
            adaptive = w.rewrite(r, [quote[2]], inv, labse, 0.1) if quote else base
            stems["adaptive"].append(adaptive["question_stem"])
            payload = p.source_payload(r)
            spans = expected(r, refs[r["parallel_id"]])
            entry = dict(
                split=split,
                pair=r["pair_id"],
                source=p.digest(payload),
                payload=payload,
                names=ns,
                rule=p.quoted(payload["question_stem"]),
                adaptive=[quote[2]] if quote else ns,
                refs=[[i, j, t] for (i, j), t in spans.items()],
                image=p.ocr_key(r),
                stripped=None,
            )
            if quote:
                left, right, _ = quote
                stem = payload["question_stem"]
                clean = stem[:left] + stem[left + 1 : right] + stem[right + 1 :]
                stripped = dict(payload, question_stem=clean)
                entry.update(stripped=p.digest(stripped), deleted=[left, right])
                jobs[p.digest(stripped)] = stripped
            diagnostics.append(entry)
        if split == "development":
            for model in ("e5", "bge_m3"):
                cuts[model], stems[model] = calibrated(rows, names, labels, bank(model))
        for arm, column in stems.items():
            result = []
            for orig, r, s in zip(originals, rows, column, strict=True):
                if (
                    orig["question_raw"] != p.render(p.fields(r))
                    or orig["gold_answer"] != r["gold_answer"]
                    or orig["image_sha256"] != r["image_sha256"]
                ):
                    raise ValueError(r["pair_id"])
                text = p.render(p.fields(dict(r, question_stem=s)))
                result.append(dict(orig, question_raw=text))
            p.store_gzip(OUT / f"{split}_{arm}.jsonl.gz", result)
            print(split, arm, sum(x != y for x, y in zip(result, originals)), "edits")
    grounding(dev)
    p.store_gzip(OUT / "diagnostics.jsonl.gz", diagnostics)
    a.write_json(OUT / "jobs.json", dict(samples=samples, remove=jobs, cuts=cuts, bundle=str(bundle)))
    print("Extraction benchmark", len(samples), "stripped", len(jobs))
