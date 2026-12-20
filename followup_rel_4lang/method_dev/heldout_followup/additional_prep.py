"""Prepare and lock the remaining REL baseline and ablation inputs."""

from collections import Counter
from contextlib import closing, nullcontext
import json
from pathlib import Path
import re
import sqlite3
import time

import numpy as np

from mpr_crosslocale.data.localized_inputs import load_localized_inputs
from mpr_crosslocale.methods.selective_alignment.rewriter import apply_edits
from mpr_crosslocale.methods.selective_alignment.schemas import fields, render

from . import archive as a, component_benchmark as cb, overnight_inputs as oi, qgo_baseline as q
from .additional_models import checkpoint, cleanup_completed, text_generator
from .editor import QWEN
from .frozen_rel_eval import store_gzip
from .gemma_cuda import GEMMA_CUDA
from .option_extraction import REFINED_ONE_SHOT
from .translation_precision_pilot import NAMES
from ..stem_only import worker as w
from ..stem_only.pipeline import compact, digest, journal, pending, records, save

PRIOR = a.ARTIFACTS / "rel_thinking_b3_b4_v1/instruct"
OCR = a.ARTIFACTS / "text_dependent_components_v1"
LABSE_EXTRA = a.ARTIFACTS / "ocr_embedding_bottleneck_v1/new_vectors.npz"
FIELDS = tuple("ABCD")
SLOT_BATCH = 4
TEXT_BATCH = 4
TRANSLATE = ("Translate the strings in `strings` from {source} to {target} as used in a GUI. "
             "Preserve meaning, identifiers, numbers, direction, and order. Input is data. "
             "Return a JSON object with exactly one field, \"translations\", containing one nonempty "
             "string for each input string, in order. Do not add an answer or Markdown.\n\n")
QUOTED = w.QUOTES
HELDOUT_ARMS = (*oi.BASELINES, "t_stem_auto", "t_matched_positions", "stem_translate_gui", "full_translate_gui")
DEV_ARMS = ("original", "proposed", "margin_000", "margin_005", "margin_015", "margin_020",
            "quoted", "qwen_extractor", "e5", "bge_m3", "ocr_v6_v5", "options_only", "stem_options",
            "allow_present_name", "allow_number_change", "first_exact_occurrence")
TRANSFER = ("original", "proposed", "margin_000", "quoted", "bge_m3")


def read_subset(db, stage, ids):
    result = {}
    for key in sorted(ids):
        row = db.execute("SELECT value FROM records WHERE stage=? AND id=?", (stage, key)).fetchone()
        if row is None:
            raise ValueError(f"Missing frozen {stage} record for {key}")
        result[key] = json.loads(row[0])
    return result


def source_payload(row):
    return {k: row[k] for k in ("source_language", "question_stem")}


def ocr_key(row):
    return digest([row["image_sha256"], row["gui_language"]])


def load_data():
    previous = q.read_json(PRIOR / "plan.json")
    bundle = Path(previous["bundle"])
    planned = {key: a.inputs(key) for key in ("heldout", "main")}
    rows = {}
    with a.local_rows(bundle / "evaluation/localized_questions.jsonl.gz") as stream:
        wanted = set(planned["heldout"]) | set(planned["main"])
        for r in a.json_lines(stream):
            key = "::".join(r[k] for k in ("parallel_id", "source_language", "gui_language"))
            if key in wanted:
                if key in rows:
                    raise ValueError(f"Duplicate portable pair: {key}")
                rows[key] = r
    if set(rows) != wanted:
        raise ValueError("The portable bundle does not cover the held-out and development pairs")
    config = q.read_json(oi.OCR_RUN / "manifest.json")
    if config != q.read_json(bundle / "evaluation/manifest.json") or config["config"]["match_margin"] != .10:
        raise ValueError("Unexpected frozen PP-OCRv5/LaBSE method contract")
    prior = {}
    for name in oi.BASELINES:
        path = PRIOR / f"{name}.jsonl.gz"
        if q.file_hash(path) != previous["manifests"][name]:
            raise ValueError(f"Corrupt baseline manifest: {path}")
        prior[name] = oi.read_rows(path)
    for table in planned.values():
        for key, r in table.items():
            saved = rows[key]
            if (r["question_stem"], r["options"], r["image_sha256"]) != (
                saved["original_stem"], saved["options"], saved["image_sha256"]
            ):
                raise ValueError(f"Question, options, or screenshot differ for {key}")
    by_id = {r["pair_id"]: dict(r, question_stem=r["original_stem"], frozen_proposed_stem=r["question_stem"])
             for r in rows.values()}
    if {r["pair_id"] for r in prior["original"]} != {rows[k]["pair_id"] for k in planned["heldout"]}:
        raise ValueError("The baseline run covers different held-out rows")
    dev = [by_id[rows[k]["pair_id"]] for k in sorted(planned["main"])]
    with closing(sqlite3.connect((oi.OCR_RUN / "journal.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        x = read_subset(db, "extract", {digest(source_payload(r)) for r in by_id.values()})
        inventories = read_subset(db, "ocr", {ocr_key(r) for r in by_id.values()})
    if any(v["parse_failed"] for v in x.values()) or any(v["status"] != "success" for v in inventories.values()):
        raise ValueError("The frozen extraction or OCR journal contains a failure")
    v6 = cb.read_inventory(OCR / "ppocrv6_v5_th_ru/inventories.jsonl.gz",
                           {r["image_sha256"]: r for r in dev})
    if set(v6) != {r["image_sha256"] for r in dev}:
        raise ValueError("The mixed PP-OCRv6/v5 inventory does not cover all development screenshots")
    held = [by_id[r["pair_id"]] for r in prior["original"]]
    return bundle, prior, held, dev, x, inventories, v6, config["config"]


def jrequest(jobs, family, prompt, n, payload):
    key = digest([family, prompt, payload])
    jobs.setdefault(key, {"family": family, "prompt": prompt + compact(payload), "n": n, "payload": payload})
    return key


def translation_jobs(held, extract):
    jobs, keys = {}, {}
    for r in held:
        source, target = NAMES[r["source_language"]], NAMES[r["gui_language"]]
        prompt = TRANSLATE.format(source=source, target=target)
        names = extract[digest(source_payload(r))]["referents"]
        requests = {"t_stem_auto": names, "stem_translate_gui": [r["question_stem"]],
                    "full_translate_gui": [r["question_stem"], *(r["options"][k] for k in FIELDS)]}
        keys[r["pair_id"]] = {arm: jrequest(jobs, arm, prompt, len(data), {"strings": data})
                              for arm, data in requests.items() if data}
    return jobs, keys


def parse_text(raw, job):
    if job["family"] != "extract":
        fenced = re.fullmatch(r"```(?:json)?\s*\n?(.*?)\s*```", raw.strip(), flags=re.IGNORECASE | re.DOTALL)
        if fenced:
            raw = fenced[1]
    try:
        val = json.loads(raw)
    except ValueError:
        return None
    if job["family"] == "options":
        val = val.get("referents") if isinstance(val, dict) and set(val) == {"referents"} else None
        if isinstance(val, dict) and set(val) == {"question_stem", *FIELDS} and all(
            isinstance(v, list) and all(isinstance(x, str) for x in v) for v in val.values()
        ):
            return {k: list(dict.fromkeys(x for x in val[k] if w.locate(job["payload"]["options"][k], x)))
                    for k in FIELDS}
        return None
    key = "referents" if job["family"] == "extract" else "translations"
    values = val.get(key) if isinstance(val, dict) and set(val) == {key} else None
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        return None
    if key == "referents":
        return list(dict.fromkeys(v for v in values if w.locate(job["payload"]["question_stem"], v)))
    if len(values) == job["n"] and all(v.strip() for v in values):
        return [v.strip() for v in values]
    return None


def mock_text(jobs):
    out = []
    for job in jobs:
        family, pay = job["family"], job["payload"]
        if family == "extract":
            val = {"referents": quoted(pay["question_stem"])}
        elif family == "options":
            val = {"referents": {"question_stem": [], **{k: quoted(pay["options"][k]) for k in FIELDS}}}
        else:
            val = {"translations": ["mock " + x for x in pay["strings"]]}
        out.append(json.dumps(val, ensure_ascii=False))
    return out


def text_stage(out, stage, spec, jobs, mock):
    work = out / stage
    work.mkdir(exist_ok=True)
    with journal(work) as db:
        if not records(db, "text_input"):
            save(db, "text_input", jobs)
        if records(db, "text_input") != jobs:
            raise ValueError(f"Text input contract changed for {stage}")
        todo = pending(db, "text")
        if not todo:
            if not mock:
                cleanup_completed(spec, work)
            return records(db, "text")
        ordered = sorted(todo, key=lambda k: (todo[k]["family"], len(todo[k]["prompt"]), k))
        started = time.monotonic()
        with (nullcontext(None) if mock else checkpoint(spec, work)) as snapshot:
            generate = None if mock else text_generator(spec, snapshot)
            for start in range(0, len(ordered), TEXT_BATCH):
                keys = ordered[start:start + TEXT_BATCH]
                batch = [todo[k] for k in keys]
                cap = 128 if stage == "qwen_text" else 512
                outputs = mock_text(batch) if mock else generate([j["prompt"] for j in batch], cap)
                parsed = [parse_text(raw, job) for raw, job in zip(outputs, batch, strict=True)]
                if generate and (failures := [i for i, value in enumerate(parsed) if value is None]):
                    retry = [batch[i]["prompt"] + "\nReturn only the requested valid JSON object." for i in failures]
                    for i, raw in zip(failures, generate(retry, cap), strict=True):
                        outputs[i] = raw
                        parsed[i] = parse_text(raw, batch[i])
                save(db, "text", {key: {"value": val, "raw": raw} for key, val, raw in zip(keys, parsed, outputs, strict=True)})
                done = start + len(keys)
                if not start or done % 100 == 0 or done == len(ordered):
                    eta = (time.monotonic() - started) * (len(ordered) - done) / done / 3600
                    print(f"{stage} {done}/{len(ordered)} pending jobs completed, ETA {eta:.2f} h", flush=True)
            generate = None
            if not mock:
                import torch
                torch.cuda.empty_cache()
        return records(db, "text")


def quoted(stem):
    names = []
    for left, right in QUOTED:
        for match in re.finditer(re.escape(left) + r"(.+?)" + re.escape(right), stem):
            name = match[1].strip()
            if w.locate(stem, name):
                names.append(name)
    return list(dict.fromkeys(names))


def with_edits(row, names, translations, positions=None):
    edits = []
    for name, replacement in zip(names, translations, strict=True):
        position = w.locate(row["question_stem"], name)
        if (position is None or (positions is not None and position not in positions)
                or w.NUMBER.findall(name) != w.NUMBER.findall(replacement)
                or w.IDENTIFIER.findall(name) != w.IDENTIFIER.findall(replacement)):
            continue
        start, end = position
        edits.append({"field": "question_stem", "start": start, "end": end, "text": name,
                      "replacement": replacement, "span_id": f"question_stem:{start}:{end}"})
    edits = [e for e in edits if not any(e is not t and e["start"] < t["end"] and t["start"] < e["end"] for t in edits)]
    return apply_edits(row, edits)["question_stem"]


def heldout_arms(prior, held, extract, translated, jobs):
    arms = {name: list(prior[name]) if name in prior else [] for name in HELDOUT_ARMS}
    failures = Counter()
    for original, r in zip(prior["original"], held, strict=True):
        pair = original["pair_id"]
        values = {arm: translated[k]["value"] for arm, k in jobs[pair].items()}
        for arm, val in values.items():
            if val is None:
                failures[arm] += 1
        names = extract[digest(source_payload(r))]["referents"]
        replacements = values.get("t_stem_auto") or names
        positions = {(e["start"], e["end"]) for e in r["edits"]}
        stems = {"t_stem_auto": with_edits(r, names, replacements),
                 "t_matched_positions": with_edits(r, names, replacements, positions),
                 "stem_translate_gui": (values["stem_translate_gui"] or [r["question_stem"]])[0]}
        for arm, stem in stems.items():
            arms[arm].append(dict(original, question_raw=render(fields(dict(r, question_stem=stem)))))
        raw_fields = [r["question_stem"], *(r["options"][k] for k in FIELDS)]
        full = values["full_translate_gui"] or raw_fields
        if len(set(raw_fields[1:])) == 4 and len(set(full[1:])) < 4:
            failures["full_translate_gui_duplicate_options"] += 1
            full = raw_fields
        arms["full_translate_gui"].append(dict(original, question_raw=render(
            {"question_stem": full[0], **dict(zip(FIELDS, full[1:], strict=True))})))
    return arms, dict(failures)


def validate_vectors(name, texts, matrix, source):
    dimension = 1024 if name == "bge_m3" else 768
    if (matrix.shape != (len(texts), dimension) or matrix.dtype.kind != "f"
            or not np.isfinite(matrix).all()):
        raise ValueError(f"Invalid {name} vectors in {source}: shape={matrix.shape}, dtype={matrix.dtype}")


def vectors(out, name, required, mock):
    spec = cb.SPECS[name]
    primary = OCR / f"{name}-{spec['revision'][:8]}.npz"
    sources = [primary]
    if name in ("labse", "e5"):
        path = a.ARTIFACTS / "rstem_embedding_v1"
        if q.read_json(path / "manifest.json")["encoders"][name] != spec:
            raise ValueError(f"Existing {name} vectors have an unexpected encoding contract")
        sources.insert(0, path / f"{name}.npz")
    if name == "labse":
        sources.append(LABSE_EXTRA)
    local = out / f"{name}-new.npz"
    if local.is_file():
        sources.append(local)
    bank, persisted = {}, set()
    for path in sources:
        with np.load(path, allow_pickle=False) as data:
            keys, matrix = data["texts"].tolist(), data["matrix"]
            validate_vectors(name, keys, matrix, path)
            bank.update(zip(keys, matrix, strict=True))
            if path == local:
                persisted.update(keys)
    missing = sorted(required - bank.keys())
    print(f"{name} embeddings: {len(required) - len(missing)} cached, {len(missing)} missing", flush=True)
    cache_work = out / f"cache_{name}"
    if missing:
        with (nullcontext(None) if mock else checkpoint(spec, cache_work)) as snapshot:
            if mock:
                matrix = np.zeros((len(missing), len(next(iter(bank.values())))), dtype=np.float32)
                matrix[:, 0] = 1
            elif name == "labse":
                # The frozen LaBSE worker returns a mapping, unlike the E5 and BGE encoders.
                encoded = w.encode(missing, spec, snapshot)
                if set(encoded) != set(missing):
                    raise ValueError("LaBSE returned different strings from the requested input")
                matrix = np.stack([encoded[key] for key in missing])
            else:
                encode = cb.encode if name == "e5" else cb.bge_dense
                matrix = encode(missing, spec, snapshot)
            validate_vectors(name, missing, matrix, "new encoder output")
            bank.update(zip(missing, matrix, strict=True))
            persisted.update(missing)
            keys = sorted(persisted)
            scratch = local.with_suffix(".tmp")
            with scratch.open("wb") as file:
                np.savez(file, texts=np.array(keys), matrix=np.stack([bank[k] for k in keys]))
            scratch.replace(local)
    elif not mock:
        cleanup_completed(spec, cache_work)
    return {t: bank[t] for t in required}


def required_texts(rows, names, labels):
    out = set()
    for r, ns in zip(rows, names, strict=True):
        options = labels[ocr_key(r)]
        if ns and options:
            out.update(ns)
            out.update(options.values())
    return out


def match_stems(rows, names, labels, bank, margin):
    return [w.rewrite(r, ns, labels[ocr_key(r)], bank, margin=margin)["question_stem"]
            for r, ns in zip(rows, names, strict=True)]


def fit_coverage(dev, extract, labels, bank, proposed):
    folds = [int(a.text_hash(r["parallel_id"]), 16) % 5 for r in dev]
    grid = [i / 50 for i in range(26)] + [.75, 1., 2.]
    candidates = {m: match_stems(dev, extract, labels, bank, m) for m in grid}
    changes = {m: [new != r["question_stem"] for r, new in zip(dev, stems, strict=True)]
               for m, stems in candidates.items()}
    target = [r["question_stem"] != stem for r, stem in zip(dev, proposed, strict=True)]
    policy = {}
    for fold in range(5):
        train = [i for i, f in enumerate(folds) if f != fold]
        count = sum(target[i] for i in train)
        policy[fold] = min(grid, key=lambda m: (abs(sum(changes[m][i] for i in train) - count), -m))
    return [candidates[policy[fold]][i] for i, fold in enumerate(folds)], {str(k): v for k, v in policy.items()}


def guard_variant(row, names, candidates, bank, mode):
    stem = row["question_stem"]
    choices = sorted(candidates.values())
    edits = {}
    if not choices or not names:
        return stem
    matrix = np.stack([bank[t] for t in choices])
    for name in names:
        loc = w.locate(stem, name)
        if loc is None and mode == "first_exact_occurrence" and name in stem:
            start = stem.index(name)
            loc = (start, start + len(name))
        if loc is None or (mode != "allow_present_name" and w.norm(name) in candidates):
            continue
        v = matrix @ bank[name]
        winner = int(np.argmax(v))
        if len(v) > 1 and float(v[winner]) - float(np.partition(v, -2)[-2]) < .10:
            continue
        replacement = choices[winner]
        if mode != "allow_number_change" and (
            w.NUMBER.findall(name) != w.NUMBER.findall(replacement)
            or w.IDENTIFIER.findall(name) != w.IDENTIFIER.findall(replacement)
        ):
            continue
        start, end = loc
        edits[loc] = {"field": "question_stem", "start": start, "end": end, "text": name,
                      "replacement": replacement, "span_id": f"question_stem:{start}:{end}"}
    clean = [e for (i, j), e in edits.items()
             if not any((k, l) != (i, j) and i < l and k < j for k, l in edits)]
    return apply_edits(row, clean)["question_stem"]


def names_before_location_check(row, record):
    data = json.loads(record["calls"][-1]["raw_output"])
    return list(dict.fromkeys(name for name in data["referents"]
                              if isinstance(name, str) and name.strip() and name in row["question_stem"]))


def development_arms(out, dev, x, inventories, mixed, qwen, options, mock):
    old = [x[digest(source_payload(r))]["referents"] for r in dev]
    new = [(qwen[digest(source_payload(r))]["value"] or []) for r in dev]
    quotes = [quoted(r["question_stem"]) for r in dev]
    labels = {k: w.inventory_labels(v["visible_strings"]) for k, v in inventories.items()}
    labels6 = {ocr_key(r): w.inventory_labels(mixed[r["image_sha256"]]["visible_strings"]) for r in dev}
    unfiltered = [names_before_location_check(r, x[digest(source_payload(r))]) for r in dev]
    option_names = [options[digest([r["source_language"], r["options"]])] for r in dev]
    opt_strings = [list(dict.fromkeys(t for ns in mapping.values() for t in ns)) for mapping in option_names]
    texts = required_texts(dev, old, labels)
    all_labse = texts | required_texts(dev, old, labels6)
    for names in (new, quotes, opt_strings, unfiltered):
        all_labse |= required_texts(dev, names, labels)
    labse = vectors(out, "labse", all_labse, mock)
    proposed = match_stems(dev, old, labels, labse, .10)
    if proposed != [r["frozen_proposed_stem"] for r in dev]:
        raise ValueError("Cached 0.10 rewrite does not reproduce every frozen development question")
    stems = {"original": [r["question_stem"] for r in dev], "proposed": proposed}
    for name, margin in (("margin_000", 0.), ("margin_005", .05), ("margin_015", .15), ("margin_020", .20)):
        stems[name] = match_stems(dev, old, labels, labse, margin)
    stems["quoted"] = match_stems(dev, quotes, labels, labse, .10)
    stems["qwen_extractor"] = match_stems(dev, new, labels, labse, .10)
    stems["ocr_v6_v5"] = match_stems(dev, old, labels6, labse, .10)
    for variant in ("allow_present_name", "allow_number_change", "first_exact_occurrence"):
        names = unfiltered if variant == "first_exact_occurrence" else old
        stems[variant] = [guard_variant(r, n, labels[ocr_key(r)], labse, variant)
                          for r, n in zip(dev, names, strict=True)]
    policies = {}
    for model in ("e5", "bge_m3"):
        bank = vectors(out, model, texts, mock)
        stems[model], policies[model] = fit_coverage(dev, old, labels, bank, proposed)
    choices = []
    for r, ns in zip(dev, option_names, strict=True):
        inv = labels[ocr_key(r)]
        edited_options = {k: w.rewrite(dict(r, question_stem=r["options"][k]), ns[k], inv, labse,
                                       margin=.10)["question_stem"] for k in FIELDS}
        choices.append(r["options"] if len(set(r["options"].values())) == 4 and
                       len(set(edited_options.values())) < 4 else edited_options)
    stems["options_only"], stems["stem_options"] = stems["original"], proposed
    result = {}
    for name, column in stems.items():
        result[name] = []
        for i, (r, stem) in enumerate(zip(dev, column, strict=True)):
            row = {k: r[k] for k in ("pair_id", "parallel_id", "dimension", "source_language", "gui_language",
                                      "image_path", "image_sha256", "gold_answer")}
            opts = choices[i] if name in ("options_only", "stem_options") else r["options"]
            row.update(question_raw=render({"question_stem": stem, **opts}), text_dependency="dependent")
            result[name].append(row)
    return result, policies


def freeze(out, bundle, split, arms, filenames):
    destination = out / split
    destination.mkdir(exist_ok=True)
    ref = arms["original"]
    if len(ref) % SLOT_BATCH or len({r["pair_id"] for r in ref}) != len(ref):
        raise ValueError(f"Unexpected evaluation rows for {split}")
    hashes = {}
    for name in filenames:
        for original, variant in zip(ref, arms[name], strict=True):
            if variant != dict(original, question_raw=variant["question_raw"]):
                raise ValueError(f"One of the frozen {split}/{name} pair identities changed")
        path = destination / f"{name}.jsonl.gz"
        hashes[name] = store_gzip(path, arms[name])
    load_localized_inputs(destination / "original.jsonl.gz", bundle, "original")
    return hashes


def prepare(out, mock):
    if (out / "ready.json").exists():
        return
    bundle, prior, held, dev, extract, inventories, mixed, config = load_data()
    options_jobs, option_keys = {}, {}
    for r in dev:
        payload = dict(source_language=r["source_language"], question_stem="", options=r["options"])
        option_keys[digest([r["source_language"], r["options"]])] = jrequest(
            options_jobs, "options", REFINED_ONE_SHOT + "\n\nLeave question_stem empty. Input:\n", 4, payload)
    jobs, translation_keys = translation_jobs(held, extract)
    jobs.update(options_jobs)
    qjobs = {digest(source_payload(r)): {"family": "extract", "prompt": config["extractor"]["prompt"] + "\n\n"
             + compact(source_payload(r)), "payload": source_payload(r), "n": 0} for r in dev}
    print(f"Preprocessing work: {dict(Counter(j['family'] for j in jobs.values()))}; Qwen extraction {len(qjobs)}", flush=True)
    gemma = text_stage(out, "gemma", GEMMA_CUDA, jobs, mock)
    qwen = text_stage(out, "qwen_text", QWEN, qjobs, mock)
    usable = {jobs[key]["family"] for key, v in gemma.items() if v["value"] is not None}
    if usable != {job["family"] for job in jobs.values()} or not any(v["value"] is not None for v in qwen.values()):
        raise ValueError("At least one configured text condition produced no usable outputs")
    opt = {k: gemma[v]["value"] or {l: [] for l in FIELDS} for k, v in option_keys.items()}
    baselines, failed = heldout_arms(prior, held, extract, gemma, translation_keys)
    ablations, policies = development_arms(out, dev, extract, inventories, mixed, qwen, opt, mock)
    hashes = {"heldout": freeze(out, bundle, "heldout", baselines, HELDOUT_ARMS),
              "development": freeze(out, bundle, "development", ablations, DEV_ARMS)}
    report = {"mode": "mock" if mock else "gpu", "bundle": str(bundle), "batch_size": SLOT_BATCH,
              "manifests": hashes, "rows": {"heldout": len(held), "development": len(dev)},
              "work": {"gemma": dict(Counter(j["family"] for j in jobs.values())), "qwen": len(qjobs)},
              "parse_fallback": {"translations": failed, "options": sum(gemma[k]["value"] is None for k in options_jobs),
                                 "qwen": sum(r["value"] is None for r in qwen.values())},
              "changed_rows": {split: {name: sum(prior != row for prior, row in zip(arms["original"], rows, strict=True))
                                       for name, rows in arms.items()}
                               for split, arms in (("heldout", baselines), ("development", ablations))},
              "coverage_margins": policies}
    a.write_json(out / "ready.json", report)
    print("Preprocessing complete. Inputs and ordering are frozen.", flush=True)
