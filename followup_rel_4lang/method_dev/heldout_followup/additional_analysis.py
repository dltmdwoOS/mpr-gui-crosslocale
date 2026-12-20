"""Existing seven-model REL predictions, grouped without new inference."""

import csv
from collections import defaultdict
import gzip

import numpy as np

from . import archive as a


def cluster_totals(records):
    clusters = defaultdict(lambda: [0, 0])
    for row, delta in records:
        cell = clusters[row["parallel_id"]]
        cell[0] += delta
        cell[1] += 1
    return np.array([clusters[key] for key in sorted(clusters)])


def effect(records):
    total = sum(delta for _, delta in records)
    return {"pairs": len(records), "delta_pp": round(100 * total / len(records), 4),
            "recovery": sum(delta == 1 for _, delta in records),
            "regression": sum(delta == -1 for _, delta in records)}


def text_interaction(records):
    subsets = [[r for r in records if r[0]["text_dependency"] == label]
               for label in ("dependent", "independent")]
    rng = np.random.default_rng(20261109)
    bootstrap = []
    for rows in subsets:
        values = cluster_totals(rows)
        draws = values[rng.integers(0, len(values), (10000, len(values)))].sum(1)
        bootstrap.append(100 * draws[:, 0] / draws[:, 1])
    dependent, independent = [effect(rows) for rows in subsets]
    return {"dependent": dependent, "independent": independent,
            "interaction_pp": round(dependent["delta_pp"] - independent["delta_pp"], 4),
            "interaction_ci95_pp": np.percentile(bootstrap[0] - bootstrap[1], [2.5, 97.5]).round(4).tolist()}


def analyze(out):
    source = a.ROOT / "followup_rel_4lang/artifacts/mpr_gui_rel_margin010_20261201/paired_outcomes.csv.gz"
    saved = defaultdict(dict)
    with gzip.open(source, "rt", encoding="utf-8") as stream:
        for r in csv.DictReader(stream):
            control = "REL_O" if r["population"] == "REL_6x6" else "PDF_O"
            if r["condition"] in (control, "Current"):
                saved[r["model"], r["population"], r["condition"]][r["pair_id"]] = r
    result = {}
    for (model, population, condition), original in sorted(saved.items()):
        if condition not in ("REL_O", "PDF_O"):
            continue
        revised = saved[model, population, "Current"]
        pairs = [(original[k], int(revised[k]["generated_correct"]) - int(original[k]["generated_correct"]))
                 for k in sorted(original.keys() & revised.keys())]
        by_direction, by_source, by_gui = defaultdict(list), defaultdict(list), defaultdict(list)
        for row, delta in pairs:
            lang, gui = row["source_language"], row["gui_language"]
            by_direction[f"{lang}->{gui}"].append((row, delta))
            by_source[lang].append((row, delta))
            by_gui[gui].append((row, delta))
        result.setdefault(model, {})[population] = {
            "original_condition": condition, "all": effect(pairs), "text_dependency": text_interaction(pairs),
            "source_language": {k: effect(v) for k, v in by_source.items()},
            "gui_language": {k: effect(v) for k, v in by_gui.items()},
            "language_direction": {k: effect(v) for k, v in by_direction.items()},
            "leave_one_gui_language_out": {k: effect([r for r in pairs if r[0]["gui_language"] != k]) for k in by_gui},
        }
    a.write_json(out / "archived_analysis.json", result)
