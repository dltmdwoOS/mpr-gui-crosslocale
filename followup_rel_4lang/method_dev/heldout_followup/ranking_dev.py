"""Development-only paired ranking study. Reuses frozen OCR, extraction and vectors."""

from collections import defaultdict, Counter
from contextlib import closing
import argparse
import sqlite3
import time
import numpy as np

from .phase_b_inputs import a, p, w, q, bank, OUT, OLD
from .archived_alignment import reference_rows
from .diagnostics import expected, mappings
from .statistics import stats
from .gui_ranking import choose, best, relative, fusion, rerank, admit, rescue, valid, edit, coverage_cut

ROOT = a.ARTIFACTS / "ranking_dev_v2"
BASE = "labse"
MODELS = (BASE, "bge_m3", "e5")


def inputs():
    rows = a.inputs("main")
    ordered = p.oi.read_rows(OLD / "development/original.jsonl.gz")
    frozen = p.oi.read_rows(OLD / "development/proposed.jsonl.gz")
    if len(rows) != 4740 or len(ordered) != len(rows):
        raise ValueError("Expected 4740 development pairs")
    path = OUT / "diagnostics.jsonl.gz"
    if q.file_hash(path) != q.read_json(OUT / "ready.json")["manifest"][path.name]:
        raise ValueError("Changed extraction cache")
    cached = {r["pair"]: r for r in p.oi.read_rows(path) if r["split"] == "development"}
    with closing(
        sqlite3.connect((p.oi.OCR_RUN / "journal.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        images = p.read_subset(db, "ocr", {v["image"] for v in cached.values()})
    inv = {
        k: w.inventory_labels(v["visible_strings"])
        for k, v in images.items()
        if v["status"] == "success"
    }
    data = {}
    for o, v in zip(ordered, frozen, strict=True):
        key = "::".join(o[k] for k in ("parallel_id", "source_language", "gui_language"))
        row = rows[key]
        d = cached[o["pair_id"]]
        if (
            p.ocr_key(row) != d["image"]
            or p.source_payload(row) != d["payload"]
            or p.render(p.fields(row)) != o["question_raw"]
            or dict(v, question_raw=o["question_raw"]) != o
        ):
            raise ValueError(key)
        data[key] = dict(
            row,
            names=d["names"],
            inventory=inv[d["image"]],
            frozen=v["question_raw"],
            fold=int(a.text_hash(row["parallel_id"]), 16) % 5,
        )
    if data.keys() != rows.keys():
        raise ValueError("Development key mismatch")
    return data, ordered


def rank_all(data, banks):
    pools = defaultdict(set)
    for row in data.values():
        for f in range(5):
            if row["fold"] != f:
                pools[f, row["source_language"]].update(row["names"])
    anchors = {
        k: (sorted(ns), np.stack([banks[BASE][name] for name in sorted(ns)])) for k, ns in pools.items()
    }
    result = defaultdict(dict)
    elapsed = Counter()
    for key, row in data.items():
        names, inv = row["names"], row["inventory"]
        labels = sorted(inv.values())
        source_names, matrix = anchors[row["fold"], row["source_language"]]

        def predict(name):
            scores = {}
            variants = {}
            for model, vectors in banks.items():
                start = time.perf_counter()
                x = np.stack([vectors[t] for t in labels])
                scores[model] = x @ vectors[name]
                variants[model] = best(labels, scores[model])
                if model == BASE:
                    candidates = x
                elapsed[model] += time.perf_counter() - start
            raw = scores[BASE]
            start = time.perf_counter()
            variants["relative"] = relative(labels, raw)
            elapsed["relative"] += time.perf_counter() - start
            start = time.perf_counter()
            variants["rrf"] = admit(fusion(labels, *scores.values()), variants[BASE])
            elapsed["rrf"] += time.perf_counter() - start
            start = time.perf_counter()
            others = (
                matrix
                if name not in source_names
                else np.delete(matrix, source_names.index(name), axis=0)
            )
            diff, ratio = rerank(labels, raw, candidates, others)
            variants["csls_gap"] = diff
            variants["csls"] = admit(diff, variants[BASE])
            variants["ratio"] = admit(ratio, variants[BASE])
            variants["csls_relative"] = admit(diff, variants["relative"])
            variants["ratio_relative"] = admit(ratio, variants["relative"])
            elapsed["neighborhood"] += time.perf_counter() - start
            return variants

        choices = choose(row["question_stem"], names, inv, predict)
        for arm in (
            *MODELS,
            "relative",
            "rrf",
            "csls_gap",
            "csls",
            "ratio",
            "csls_relative",
            "ratio_relative",
        ):
            result[arm][key] = {pos: rank[arm] for pos, rank in choices.items()}
    return result, elapsed


def calibrate(data, arms):
    ids = list(data)
    folds = np.array([r["fold"] for r in data.values()])
    target = np.array([bool(edit(data[k], arms[BASE][k], 0.1)[1]) for k in ids])
    cuts = {}
    for arm, group in arms.items():
        if arm not in (*MODELS, "relative"):
            cuts[arm] = cuts["relative" if arm.endswith("_relative") else BASE]
            continue
        maximum = np.array(
            [
                max(
                    (
                        s.confidence
                        for pos, s in group[k].items()
                        if valid(data[k]["question_stem"][slice(*pos)], s.winner)
                    ),
                    default=0.0,
                )
                for k in ids
            ]
        )
        cuts[arm] = [
            0.10 if arm == BASE else coverage_cut(maximum[folds != f], target[folds != f].sum())
            for f in range(5)
        ]
    return cuts


def expand(data, arms, cuts, alternatives):
    # Fix the budget from the relative gate on training names only, without using R.
    records = [
        (row["fold"], k, pos)
        for k, row in data.items()
        for pos, base in arms[BASE][k].items()
        if 0 < base.confidence < 0.1
    ]
    budgets = []
    for f in range(5):
        budgets.append(
            sum(
                arms["relative"][k][pos].confidence >= cuts["relative"][f]
                for fold, k, pos in records
                if fold != f
            )
        )
    gates = {}
    for name in alternatives:
        alt = arms[name]
        thresholds = (
            cuts["relative"]
            if name == "relative"
            else [
                coverage_cut(
                    [alt[k][pos].confidence for fold, k, pos in records if fold != f], budgets[f]
                )
                for f in range(5)
            ]
        )
        gates[name] = thresholds
        tag = "rescue_" + name
        arms[tag] = {
            k: rescue(arms[BASE][k], alt[k], thresholds[row["fold"]]) for k, row in data.items()
        }
        cuts[tag] = [0.10] * 5
    return gates


def evaluate(data, ordered, arms, cuts, out, cross_ranks):
    # Read reference mappings only after ranking and threshold selection.
    refs = reference_rows(a.inputs("main"), "main")
    maps = mappings()
    totals = {arm: Counter() for arm in arms}
    langs = defaultdict(Counter)
    overlap = Counter()
    blocked = defaultdict(Counter)
    subset = defaultdict(Counter)
    scores = {}
    files = defaultdict(list)
    for (key, row), o in zip(data.items(), ordered, strict=True):
        stem = row["question_stem"]
        truth = refs[key]["stem"]
        need = {
            pos: w.norm(t)
            for pos, t in expected(row, maps[row["parallel_id"]]).items()
            if t and w.norm(t) != w.norm(stem[slice(*pos)])
        }
        scores[key] = []
        for arm, group in arms.items():
            new, changes = edit(row, group[key], cuts[arm][row["fold"]])
            text = p.render(p.fields(dict(row, question_stem=new)))
            if arm == BASE:
                if text != row["frozen"]:
                    raise ValueError("V1 replay mismatch " + key)
                original_hit = new == truth
                original_edits = changes
            if arm.startswith("rescue_"):
                if not original_edits.items() <= changes.items():
                    raise ValueError("Attempted to overwrite V1")
            files[arm].append(dict(o, question_raw=text))
            hit = new == truth
            scores[key].append(int(hit))
            right = sum(need.get(pos) == w.norm(t) for pos, t in changes.items())
            totals[arm].update(
                edited=int(new != stem),
                edits=len(changes),
                aligned=right,
                required=len(need),
                exact=int(hit),
                exact_changed=int(hit and truth != stem),
                gains=int(hit and not original_hit),
                losses=int(not hit and original_hit),
                delta_inputs=int(text != row["frozen"]),
            )
            langs[row["gui_language"]][arm] += int(hit)
        for pos, target in need.items():
            if pos in arms[BASE][key] and arms[BASE][key][pos].confidence < 0.10:
                for tag, ranks in cross_ranks.items():
                    blocked[tag].update(total=1, top1=int(w.norm(ranks[key][pos].winner) == target))
                for arm, group in arms.items():
                    item = group[key][pos]
                    accepted = (
                        item.confidence > 0
                        and item.confidence >= cuts[arm][row["fold"]]
                        and valid(stem[slice(*pos)], item.winner)
                    )
                    blocked[arm].update(
                        total=1,
                        top1=int(w.norm(item.winner) == target),
                        eligible=int(target in row["inventory"]),
                        pass_before_overlap=int(accepted),
                        pass_match=int(accepted and w.norm(item.winner) == target),
                    )
            if pos not in arms[BASE][key] or target not in row["inventory"]:
                continue
            ok = {name: w.norm(col[key][pos].winner) == target for name, col in arms.items()}
            overlap["".join(str(int(ok[m])) for m in MODELS)] += 1
            for arm, correct in ok.items():
                totals[arm].update(
                    eligible=1,
                    top1=int(correct),
                    promoted=int(correct and not ok[BASE]),
                    demoted=int(not correct and ok[BASE]),
                )
        for arm, hit in zip(arms, scores[key], strict=True):
            subset[row["parallel_id"]][arm] += hit
    if totals[BASE]["exact"] != 2930 or totals[BASE]["edited"] != 3453:
        raise ValueError("Frozen reference counts differ")

    for arm, c in totals.items():
        c["precision"] = c["aligned"] / max(c["edits"], 1)
        c["recall"] = c["aligned"] / c["required"]
        if arm != BASE:
            p.store_gzip(out / (arm + ".jsonl.gz"), files[arm])
    paired = stats(
        {k: r["parallel_id"] for k, r in data.items()},
        scores,
        {arm: (i, 0) for i, arm in enumerate(arms) if i},
    )
    paired["effects_pp"].update(
        stats(
            {k: r["parallel_id"] for k, r in data.items()},
            scores,
            {
                "relative_vs_raw_expansion": (
                    list(arms).index("rescue_relative"),
                    list(arms).index("rescue_labse"),
                )
            },
        )["effects_pp"]
    )
    replay = reuse(ordered, files)
    return dict(
        arms=list(arms),
        blocked=blocked,
        per_item=subset,
        counts=totals,
        cuts=cuts,
        by_gui_exact=langs,
        overlap=overlap,
        paired=paired,
        archived_input_estimates=replay,
    )


def reuse(ordered, files):
    # Input-level sensitivity only. The original four-slot batch may have changed.
    margin0 = p.oi.read_rows(OLD / "development/margin_000.jsonl.gz")
    v1 = files[BASE]
    report = {}
    for model in ("qwen3_vl_8b", "internvl35_4b"):
        saved = p.oi.read_rows(OUT / model / "development/outcomes.jsonl.gz")
        if [r["meta"] for r in saved] != ordered:
            raise ValueError("Archive order mismatch")
        report[model] = {}
        for arm, col in files.items():
            if not arm.startswith("rescue_"):
                continue
            labels = []
            items = {}
            changes = Counter()
            wins = losses = 0
            for i, (rec, row) in enumerate(zip(saved, col, strict=True)):
                if row == v1[i]:
                    src = "proposed"
                elif row == margin0[i]:
                    src = "margin_000"
                else:
                    changes["unavailable"] += 1
                    continue
                b = i // 4 * 4
                if col[b : b + 4] != v1[b : b + 4] and col[b : b + 4] != margin0[b : b + 4]:
                    changes["different_batch_rows"] += 1
                gold = row["gold_answer"]
                x, y = (int(rec["arms"][k][0] == gold) for k in ("proposed", src))
                wins += y > x
                losses += y < x
                labels.append([x, y])
                items[i] = row["parallel_id"]
            if not changes["unavailable"]:
                changes.update(wins=wins, losses=losses)
                report[model][arm] = dict(
                    changes=changes, paired=stats(items, dict(enumerate(labels)), {"delta": (1, 0)})
                )
            else:
                report[model][arm] = dict(changes=changes)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cross", action="store_true", help="Download and run the pinned BGE cross-encoder"
    )
    args = parser.parse_args()
    out = (ROOT.with_name("ranking_cross_v1") if args.cross else ROOT).resolve()
    if not out.is_relative_to(a.ARTIFACTS.resolve()) or out == OUT or out == OLD:
        raise ValueError(out)
    out.mkdir(parents=True, exist_ok=True)
    data, ordered = inputs()
    banks = {name: bank(name) for name in MODELS}
    arms, timing = rank_all(data, banks)
    cuts = calibrate(data, arms)
    alternatives = [BASE, "relative"]
    if args.cross:
        from .ranking_cross import add_cross, TAGS

        timing["cross"] = add_cross(arms, data, banks[BASE], out)
        alternatives.extend(TAGS)
    gates = expand(data, arms, cuts, alternatives)
    # Use the re-ranked gap only for V1 abstentions. Same units, fixed .10, no gold tuning.
    arms["rescue_csls"] = {
        k: rescue(arms[BASE][k], alt, 0.10) for k, alt in arms.pop("csls_gap").items()
    }
    cuts["rescue_csls"] = cuts.pop("csls_gap")
    cross_ranks = {name: arms.pop(name) for name in TAGS} if args.cross else {}
    report = evaluate(data, ordered, arms, cuts, out, cross_ranks)
    report["rescue_cuts"] = gates
    report["rescue_cuts"]["csls"] = [0.10] * 5
    report["relative_full_dev_cut"] = coverage_cut(
        [
            max(
                (
                    x.confidence
                    for pos, x in group.items()
                    if valid(data[k]["question_stem"][slice(*pos)], x.winner)
                ),
                default=0.0,
            )
            for k, group in arms["relative"].items()
        ],
        report["counts"][BASE]["edited"],
    )
    report["input_sha256"] = {arm: q.file_hash(out / (arm + ".jsonl.gz")) for arm in arms if arm != BASE}
    report["cpu_scoring_s"] = timing
    a.write_json(out / "summary.json", report)
    print(report["paired"])
    print(timing)


if __name__ == "__main__":
    main()
