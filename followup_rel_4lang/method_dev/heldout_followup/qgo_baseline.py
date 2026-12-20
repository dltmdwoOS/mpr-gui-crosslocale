"""Evaluate the released QGO checkpoint and its Thinking parent on MPR-GUI REL."""

import argparse
from collections import Counter
from contextlib import closing
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time

from mpr_crosslocale.data.localized_inputs import load_localized_inputs
from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions
from mpr_crosslocale.methods.selective_alignment.schemas import fields, render
from mpr_crosslocale.models import qwen25vl, qwen3_memory

from . import archive as a
from .frozen_rel_eval import N_ITEMS, N_PAIRS, source_rows, store_gzip
from .statistics import stats


MODELS = {
    "qgo": ("DatasetMan/QGO-8B", "a885f4ebad142374298dc44d8136f8032958b838", "chat_template.jinja"),
    "thinking": ("Qwen/Qwen3-VL-8B-Thinking", "92f3c4b4feadd3a016ef468d103bb5f58b2a2c6b", "chat_template.json"),
}
TEMPLATE_HASH = "36e042fe45641f067b1f2381fcc8955d10d956a3ed333ecdf7f7eb0916f68956"
BATCH_SIZE = 4
SMOKE_ROWS = 32
DIRECTIVE = ("Read the screenshot and select the single correct option. "
             "Put the answer letter on the last line in angle brackets, for example <X>. Question:")
STRICT_ANSWER = re.compile(r"<([ABCD])>")
BARE_ANSWER = re.compile(r"(?:Final answer\s*[:：]\s*|Answer\s*[:：]\s*)?([ABCD])\.?")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def lock_json(path, value):
    if path.is_file():
        if read_json(path) != value:
            raise ValueError(f"Run contract differs at {path}. Use a new output directory.")
    else:
        a.write_json(path, value)


def file_hash(path):
    with path.open("rb") as stream:
        return a.sha256_stream(stream)


def prompt(original):
    options = "\n".join(f"({label}). {original['options'][label]}" for label in "ABCD")
    return f"{DIRECTIVE} {original['question_stem']}\n\n{options}\n\nYour answer:"


def extract_answer(response):
    last_line = response.rstrip().rsplit("\n", 1)[-1].strip()
    if match := STRICT_ANSWER.fullmatch(last_line):
        return match.group(1), "marker"
    if match := BARE_ANSWER.fullmatch(last_line):
        return match.group(1), "bare"
    return None, "unparsed"


def prepare(bundle, out):
    originals = a.inputs("heldout")
    labels = source_rows(a.PREP + "/heldout_labels_PRIVATE.jsonl")
    with a.local_rows(bundle / "evaluation/localized_questions.jsonl.gz") as stream:
        portable = {}
        for row in a.json_lines(stream):
            if row["dimension"] != "rel":
                continue
            key = f'{row["parallel_id"]}::{row["source_language"]}::{row["gui_language"]}'
            if key in originals:
                if key in portable:
                    raise ValueError(f"Duplicate held-out input: {key}")
                portable[key] = row
    if portable.keys() != originals.keys() or labels.keys() != originals.keys():
        raise ValueError("The screenshot bundle and locked PDF held-out IDs differ")

    rows = []
    for key in sorted(originals):
        original, row, label = originals[key], portable[key], labels[key]
        actual = (row["question_raw"], row["image_sha256"], row["gold_answer"])
        expected = (render(fields(original)), original["image_sha256"], label["gold_answer"])
        if (actual != expected or row["source_language"] == row["gui_language"]
                or row["option_order"] != list("ABCD")):
            raise ValueError(f"Text, option order, screenshot or gold answer differs at {key}")
        rows.append({**{k: row[k] for k in ("pair_id", "parallel_id", "dimension", "source_language",
                                             "gui_language", "image_path", "image_sha256", "gold_answer")},
                     "question_raw": prompt(original), "text_dependency": label["text_dependency"]})
    n_dirs = len({(row["source_language"], row["gui_language"]) for row in rows})
    dependency = dict(Counter(row["text_dependency"] for row in rows))
    item_count = len({row["parallel_id"] for row in rows})
    if (len(rows), item_count, n_dirs, dependency) != (N_PAIRS, N_ITEMS, 30, {"dependent": 4280, "independent": 1920}):
        raise ValueError("Unexpected evaluation coverage")

    # The first 32 rows also serve as a restartable smoke on all directed pairs.
    first_complete_item = next(item for item, n in Counter(r["parallel_id"] for r in rows).items() if n == 30)
    head = [r for r in rows if r["parallel_id"] == first_complete_item]
    tail = [r for r in rows if r["parallel_id"] != first_complete_item]
    rows = head + tail
    target = out / "inputs.jsonl.gz"
    digest = store_gzip(target, rows)
    solver_rows = load_localized_inputs(target, bundle, "original")
    lock_json(out / "plan.json", {"archive": a.ARCHIVE, "manifest_sha256": digest, "bundle": str(bundle),
              "pairs": len(rows), "items": item_count, "directions": n_dirs, "by_text_dependency": dependency,
              "smoke_rows": SMOKE_ROWS, "batch_size": BATCH_SIZE})
    print(f"Verified {N_ITEMS} items, {N_PAIRS} mismatch pairs, 30 directions and both text-dependency strata.",
          flush=True)
    return rows, solver_rows


def checkpoint_ready(snapshot, template_file):
    index = snapshot / "model.safetensors.index.json"
    if not index.is_file():
        return False
    shards = set(read_json(index)["weight_map"].values())
    required = {"config.json", "generation_config.json", "preprocessor_config.json", "video_preprocessor_config.json",
                "tokenizer_config.json", "tokenizer.json", "vocab.json", "merges.txt", template_file}
    return bool(shards) and all((snapshot / f).is_file() for f in shards | required)


def cache_paths(arm):
    model, rev, _ = MODELS[arm]
    hub = Path(os.environ["HF_HUB_CACHE"]).resolve()
    if not hub.is_relative_to(a.ROOT.parent.resolve()):
        raise ValueError(f"Expected a personal Hub cache inside the workspace: {hub}")
    target = hub / ("models--" + model.replace("/", "--"))
    if target.is_symlink():
        raise ValueError(f"Expected a regular cache directory: {target}")
    return hub, target, target / "snapshots" / rev


def model_snapshot(arm, work):
    from fnmatch import fnmatchcase
    from huggingface_hub import HfApi, snapshot_download

    model, rev, template = MODELS[arm]
    hub, target, snapshot = cache_paths(arm)
    hub.mkdir(parents=True, exist_ok=True)
    marker = work / "cache.json"
    if not marker.is_file():
        a.write_json(marker, {"target": str(target), "revision": rev, "created_by_run": not target.exists()})
    saved = read_json(marker)
    if (saved["target"], saved["revision"]) != (str(target), rev):
        raise ValueError("Cache directory or pinned revision changed during the run")
    if not checkpoint_ready(snapshot, template):
        patterns = ("*.json", "*.jinja", "*.safetensors", "merges.txt", "*.model")
        info = HfApi().model_info(model, revision=rev, files_metadata=True)
        missing = sum(f.size for f in info.siblings if any(fnmatchcase(f.rfilename, p) for p in patterns)
                      and (not (snapshot / f.rfilename).is_file() or (snapshot / f.rfilename).stat().st_size != f.size))
        if info.sha != rev or shutil.disk_usage(hub).free < missing + 4 * 2**30:
            raise RuntimeError(f"Pinned revision or disk preflight failed for {model}; need {missing / 2**30:.2f} GiB plus 4 GiB.")
        print(f"{model}: downloading {missing / 2**30:.2f} GiB at most", flush=True)
        downloaded = snapshot_download(model, revision=rev, cache_dir=hub, allow_patterns=patterns, max_workers=3)
        if Path(downloaded) != snapshot or not checkpoint_ready(snapshot, template):
            raise RuntimeError(f"Incomplete pinned checkpoint for {model}")
    content = ((snapshot / template).read_text(encoding="utf-8") if template.endswith(".jinja")
               else read_json(snapshot / template)["chat_template"])
    if a.text_hash(content) != TEMPLATE_HASH:
        raise ValueError(f"Unexpected default chat template for {model}")
    return snapshot


def cleanup_model(arm, work):
    rev = MODELS[arm][1]
    _, target, snapshot = cache_paths(arm)
    marker = work / "cache.json"
    cleanup = work / "cache_cleanup.json"
    if cleanup.exists() or not marker.is_file() or not read_json(marker)["created_by_run"]:
        return
    if not target.exists():
        a.write_json(cleanup, {"target": str(target), "result": "already_absent"})
        return
    if (read_json(marker) != {"target": str(target), "revision": rev, "created_by_run": True}
            or not shutil.rmtree.avoids_symlink_attacks or snapshot.parent.is_symlink()
            or {p.name for p in snapshot.parent.iterdir()} != {rev}
            or target.lstat().st_uid != os.getuid()
            or any(p.lstat().st_uid != os.getuid() for p in target.rglob("*"))):
        raise ValueError(f"Unable to verify ownership of the single experiment checkpoint at {target}")
    shutil.rmtree(target)
    a.write_json(cleanup, {"target": str(target), "result": "removed"})
    print(f"Removed completed experiment checkpoint: {target}", flush=True)


def setup_adapter(arm, work):
    import torch
    from transformers import set_seed

    torch.cuda.empty_cache()
    free, _ = torch.cuda.mem_get_info(0)
    if free < 24 * 2**30:
        raise RuntimeError(f"Need 24 GiB free VRAM for {arm}; observed {free / 2**30:.2f} GiB.")
    torch.set_num_threads(3)
    set_seed(42)
    snapshot = model_snapshot(arm, work)
    adapter = qwen25vl.Qwen25VLAdapter(model_id=str(snapshot), model_family="qwen3_vl", device_map="cuda:0",
                                      attn_implementation="sdpa", patch_embed_memory_format="channels_last_3d")
    template = adapter.processor.chat_template or adapter.processor.tokenizer.chat_template
    if a.text_hash(template) != TEMPLATE_HASH:
        raise ValueError("AutoProcessor did not select the verified official template")
    return adapter


def run_model(arm, out, inputs, generation, mock):
    work = out / arm
    work.mkdir(exist_ok=True)
    predictions = {}
    adapter = None
    started = time.monotonic()
    performed = 0
    with closing(sqlite3.connect(work / "predictions.sqlite")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS batches (offset INTEGER PRIMARY KEY, records BLOB NOT NULL)")
        for start in range(0, len(inputs), BATCH_SIZE):
            batch = inputs[start:start + BATCH_SIZE]
            saved = db.execute("SELECT records FROM batches WHERE offset=?", (start,)).fetchone()
            if saved:
                rows = json.loads(gzip.decompress(saved[0]))
            else:
                if mock:
                    outputs = [(f"<{row['gold_label']}>", 1, 1) for row in batch]
                else:
                    if adapter is None:
                        adapter = setup_adapter(arm, work)
                    generated = adapter.generate_batch(batch, "mpr_minimal_v1", generation)
                    outputs = [(v.raw_output, v.prompt_token_count, v.output_token_count) for v in generated]
                rows = []
                for row, (raw, prompt_tokens, output_tokens) in zip(batch, outputs, strict=True):
                    label, form = extract_answer(raw)
                    rows.append({"pair_id": row["input_id"], "response": raw, "label": label, "form": form,
                                 "prompt_tokens": prompt_tokens, "output_tokens": output_tokens,
                                 "at_token_cap": output_tokens >= generation["max_new_tokens"]})
                with db:
                    db.execute("INSERT INTO batches VALUES (?,?)", (start, gzip.compress(
                        json.dumps(rows, ensure_ascii=False).encode("utf-8"), compresslevel=3)))
                performed += len(batch)
            if [r["pair_id"] for r in rows] != [r["input_id"] for r in batch]:
                raise ValueError(f"Resume batch order differs for {arm} at offset {start}")
            predictions.update((r["pair_id"], r) for r in rows)
            done = len(predictions)
            if done == SMOKE_ROWS:
                forms = Counter(r["form"] for r in predictions.values())
                print(f"{arm} first {SMOKE_ROWS} response forms: {dict(forms)}; "
                      f"token cap reached: {sum(r['at_token_cap'] for r in predictions.values())}", flush=True)
                if not forms["marker"]:
                    raise RuntimeError(f"{arm} produced no final-line answer markers in the smoke sample")
            if done == SMOKE_ROWS or done % 64 == 0 or done == len(inputs):
                eta = f"; ETA {(len(inputs)-done)*(time.monotonic()-started)/performed/60:.1f} min" if performed else ""
                print(f"{arm}: {done}/{len(inputs)}{eta}", flush=True)
    a.write_json(work / ("summary.json" if len(inputs) == N_PAIRS else "smoke_summary.json"),
                 {"pairs": len(predictions), "response_forms": dict(Counter(r["form"] for r in predictions.values())),
                  "at_token_cap": sum(r["at_token_cap"] for r in predictions.values()),
                  "strict_correct": sum(predictions[r["input_id"]]["form"] == "marker" and
                                        predictions[r["input_id"]]["label"] == r["gold_label"] for r in inputs),
                  "new_rows": performed, "wall_seconds_this_invocation": time.monotonic() - started})
    return predictions


def summarize(rows, results):
    arms = list(results)
    groups = {"all": rows}
    for field in ("text_dependency", "source_language", "gui_language"):
        for value in sorted({r[field] for r in rows}):
            groups[f"{field}:{value}"] = [r for r in rows if r[field] == value]
    report = {"models": arms, "primary": "terminal_marker", "statistics": {}}
    for name, forms in (("terminal_marker", {"marker"}), ("terminal_marker_or_bare", {"marker", "bare"})):
        scores = {r["pair_id"]: [int(p["form"] in forms and p["label"] == r["gold_answer"])
                                 for p in (results[arm][r["pair_id"]] for arm in arms)] for r in rows}
        by_group = {}
        for group, data in groups.items():
            keys = {r["pair_id"]: r["parallel_id"] for r in data}
            s = stats(keys, scores, {"qgo_minus_thinking": (0, 1)})
            s["accuracy_pct"] = {arm: round(100 * n / len(keys), 4) for arm, n in zip(arms, s["correct"], strict=True)}
            s["qgo_wins_losses"] = [sum(scores[k][0] - scores[k][1] == d for k in keys) for d in (1, -1)]
            by_group[group] = s
        report["statistics"][name] = by_group
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("plan", "mock", "smoke", "run"))
    cli.add_argument("--bundle", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--max-new-tokens", type=int, default=4096)
    args = cli.parse_args()
    if args.max_new_tokens < 16:
        cli.error("Use at least 16 generation tokens")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    rows, inputs = prepare(args.bundle.resolve(), out)
    if args.stage == "plan":
        return
    mock = args.stage == "mock"
    hw = None if mock else hardware_metadata()
    if hw is not None and not hw["cuda_available"]:
        raise RuntimeError("CUDA is required for the external baseline evaluation")
    generation = {"do_sample": False, "num_beams": 1, "max_new_tokens": args.max_new_tokens,
                  "eos_token_id": [151645, 151643], "pad_token_id": 151643}
    lock_json(out / "contract.json", {"models": {k: list(v) for k, v in MODELS.items()},
              "inputs_sha256": read_json(out / "plan.json")["manifest_sha256"],
              "mode": "mock" if mock else "gpu", "generation": generation, "template_sha256": TEMPLATE_HASH,
              "seed": 42, "batch_size": BATCH_SIZE, "dtype": "bfloat16", "attention": "sdpa",
              "processor": "checkpoint_defaults", "patch_embed_memory_format": "channels_last_3d",
              "hardware": hw, "software": software_versions(),
              "code_sha256": {p.name: file_hash(p) for p in (Path(__file__), Path(qwen25vl.__file__),
                                                             Path(qwen3_memory.__file__))}})
    limit = N_PAIRS if args.stage == "run" else SMOKE_ROWS
    if args.stage == "smoke":
        run_model("qgo", out, inputs[:limit], generation, mock=False)
        return
    results = {}
    for arm in MODELS:
        results[arm] = run_model(arm, out, inputs[:limit], generation, mock)
        if args.stage == "run":
            cleanup_model(arm, out / arm)
    report = summarize(rows[:limit], results)
    a.write_json(out / ("summary.json" if args.stage == "run" else "smoke_summary.json"), report)
    print(report["statistics"]["terminal_marker"]["all"], flush=True)


if __name__ == "__main__":
    main()
