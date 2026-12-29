"""Render the paper's comparison tables from archived results without model inference."""

import argparse
import csv
import gzip
import json
import subprocess
import sys
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
ART = REPORTS.parents[1] / "artifacts"
PHASE = REPORTS / "phase_b"
OUTPUT = HERE / "TABLES.md"
MODELS = {
    "qwen3_vl_8b": "Qwen3-VL-8B",
    "qwen3_vl_4b": "Qwen3-VL-4B",
    "internvl35_8b": "InternVL3.5-8B",
    "internvl35_4b": "InternVL3.5-4B",
    "internvl25_8b": "InternVL2.5-8B",
    "uitars_15_7b": "UI-TARS-1.5-7B",
    "minicpm_v45": "MiniCPM-V 4.5",
}
TWO = ("qwen3_vl_8b", "internvl35_4b")


def load(path):
    with (gzip.open(path, "rt", encoding="utf-8") if path.suffix == ".gz"
          else path.open(encoding="utf-8")) as fp:
        return json.load(fp)


def table(headers, rows):
    def line(cells):
        assert len(cells) == len(headers)
        return "| " + " | ".join(map(str, cells)) + " |"

    return "\n".join([line(headers), line(["---"] + ["---:"] * (len(headers) - 1)),
                      *(line(row) for row in rows)])


def interval(pp, low, high):
    return f"{pp:+.2f} [{low:+.2f}, {high:+.2f}]"


def paired(result):
    return interval(result["delta_pp"], *result["ci95"])


def concordance():
    root = HERE.parents[3]
    analysis = root / "01_code/results/analysis"
    with (root / "annotation/rel_text_dependency/outputs/rel_annotations_integrated_366.csv").open(
            encoding="utf-8") as fp:
        annotations = list(csv.DictReader(fp))
    assert len(annotations) == len({r["parallel_id"] for r in annotations}) == 366
    labels = Counter(r["text_dependency"] for r in annotations)
    rows = []
    for key, name in (("qwen", "Qwen2.5-VL-7B"), ("internvl", "InternVL2.5-8B")):
        path = analysis / key / "rel_text_dependency_adjudicated_v1"

        def read(stem):
            with (path / f"rel_textdep_{stem}.csv").open(encoding="utf-8") as f:
                return list(csv.DictReader(f))

        counts = {r["text_dependency"]: int(r["n_items"]) for r in read("item_counts")}
        assert counts == labels == {"dependent": 302, "independent": 64}
        rates = {r["text_dependency"]: float(r["adjusted_concordance_bonus"])
                 for r in read("adjusted_bonuses_generation_correct")}
        contrast, = read("probability_did_generation_correct")
        assert contrast["contrast"] == "dependent_bonus_minus_independent_bonus"
        assert int(contrast["nsim"]) == 2000
        d, i = rates["dependent"], rates["independent"]
        assert isclose(d - i, float(contrast["estimate"]))
        rows.append([name, f"{100*d:+.2f}", f"{100*i:+.2f}",
                     interval(*(100*float(contrast[k]) for k in ("estimate", "conf.low", "conf.high")))])
    return [
        "## Language concordance in REL",
        "The initial mixed-effects analyses estimate adjusted gains from language concordance "
        "for 302 text-dependent and 64 text-independent items. The difference is computed before "
        "rounding. Intervals use 2,000 draws from the fitted fixed-effect distribution with the "
        "random-intercept standard deviation held fixed. These models predate the V1 evaluation.",
        table(["Model", "Dependent", "Independent", "Difference [95% CI]"], rows),
    ]


def controlled(data):
    contrasts, translations = [], []
    for key, name in MODELS.items():
        c = data[key]
        arms = c["orcf"]
        assert all((v["items"], v["quartets"]) == (301, 8922) for v in arms.values())
        contrasts.append([name, *(f"{arms[a]['est_pp']:+.2f}" for a in
                                  ("R_minus_O", "C_minus_O", "F_minus_C", "F_minus_R"))])
        acc, diff = c["accuracy"], c["R_T"]
        assert isclose(acc["R"] - acc["T"], diff["pp"]) and diff["p_holm_primary2"] < .05
        translations.append([name, *(f"{acc[a]:.2f}" for a in "OTR"),
                             interval(diff["pp"], diff["lo"], diff["hi"])])
    avg = mean(c["R_T"]["pp"] for c in data.values())
    return [
        "## Controlled substitutions",
        "The 8,922 complete O/R/C/F quartets cover 301 eligible text-dependent REL items. "
        "R substitutes parallel references, C localizes the surrounding context, and F does both. "
        "The expressions in R come from parallel questions and may differ from visible labels.",
        table(["Model", "R−O", "C−O", "F−C", "F−R"], contrasts),
        "The separate O/T/R analysis averages directions within each of 158 development items "
        "(4,736 pairs). T translates annotated references in stems and options without the image. "
        f"The unweighted mean R−T was {avg:+.2f} pp. Each model's R−T passed Holm correction "
        "over its two primary comparisons.",
        table(["Model", "O", "T", "R", "R−T [95% CI]"], translations),
    ]


def rel(data):
    results = load(ART / "mpr_gui_rel_margin010_20261201/summary.json")["models"]
    common = load(REPORTS / "review/audit.json")["common"]
    assert common["pairs"] == 10947 and isclose(common["mean_pp"], data["common_mismatch_pp"])
    rows = []
    for key, name in MODELS.items():
        r = results[key]["REL_6x6"]["generated"]["all"]
        n = r["n_pairs"]
        a, b = r["correct"]
        saved = data["full"][key]
        assert (n, b - a) == (saved["n"], saved["net"])
        effect, lo, hi = r["effects_pp"]["Current_minus_REL_O"]
        assert abs(effect - saved["pp"]) <= .00051
        assert isclose(common["models_pp"][key], data["common_model_pp"][key])
        rows.append([name, f"{n:,}", f"{100*a/n:.2f}", f"{100*b/n:.2f}",
                     interval(saved["pp"], lo, hi)])
    return [
        "## Automatic alignment on MPR-GUI REL",
        "V1 changes selected stem references and preserves the options and screenshot. "
        "Each row uses all pairs with both outputs, including matched languages. "
        "InternVL3.5-8B lacks 1,500 original predictions. Batch sizes differed for four models "
        "and MiniCPM ran on different devices across conditions.",
        table(["Model", "Paired n", "O", "V1", "V1−O [95% CI]"], rows),
        f"The unweighted mean change was {data['mean_pp']:+.2f} pp. "
        "Restricting all models to their 10,947 common mismatched pairs yielded "
        f"{interval(common['mean_pp'], *common['ci'])} pp in a post hoc sensitivity analysis.",
    ]


def phase_b(summary, details):
    hit = details["ground"]["all"]
    o, ref, aligned, _, mcq_o, mcq_v = hit["correct"]
    ground = summary["primary"]["ground_v1_minus_o"]
    assert [o, ref, aligned] == summary["grounding"]["correct"][:3]
    assert ground["pairs"] == hit["n"] == 1896
    assert isclose(100*(aligned-o)/hit["n"], ground["delta_pp"])
    assert isclose(100*(mcq_v-mcq_o)/hit["n"], details["mcq_ground_subset"]["delta_pp"])
    small = details["no_th"]
    assert small["ground"]["pairs"] == small["mcq"]["pairs"] == 948
    new_hits = details["ground"]["hit_change_1"]
    before, after = new_hits["correct"][-2:]
    recovered, lost = new_hits["mcq_flips"]
    assert before + recovered - lost == after
    assert hit["ground_flips"] == [new_hits["n"], details["ground"]["hit_change_-1"]["n"]]
    arms = {"original": "O", "t_stem_auto": "Translated extracted names",
            "t_matched_positions": "Translated at V1 positions", "stem_translate_gui": "Full stem translation",
            "full_translate_gui": "Stem and options translated", "ocr_augmented": "OCR inventory",
            "retrieved_hint": "Retrieved hint", "b_inline": "Inline", "proposed": "V1"}
    scores, changed = {}, {}
    n = 6200
    for key in TWO:
        r = summary[key]["heldout"]["generation"]["all"]
        assert (r["n_items"], r["n_pairs"]) == (208, n)
        scores[key] = dict(zip(r["arms"], r["correct"], strict=True))
        for arm in arms:
            count = details[key + "_heldout"][arm]["changed_vs_O"]
            assert changed.setdefault(arm, count) == count
    rows = [[label, f"{changed[a]:,}", *(f"{100*scores[m][a]/n:.2f}" for m in TWO)] for a, label in arms.items()]
    contrast = [[name, *(paired(details[m + "_heldout"]["proposed-" + a]) for m in TWO)]
                for a, name in (("original", "V1−O"), ("t_matched_positions", "V1−translated at V1 positions"))]
    inline = summary["primary"]["inline_minus_v1"]
    return [
        "## Linked grounding and question answering",
        "Qwen3-VL-8B, 158 items, four languages. Grounding uses a short reference description. "
        "The linked task uses the full multiple-choice question. The grounding O and R runs "
        f"scored {o:,} and {ref:,} hits. V1 scored {aligned:,}. The MCQ counts were "
        f"{mcq_o:,} and {mcq_v:,} for O and V1. Changes are relative to O.",
        table(["Pairs", "Grounding [95% CI]", "MCQ [95% CI]"],
              [["All 1,896", paired(ground), paired(details["mcq_ground_subset"])],
               ["948 excluding Thai on either side", paired(small["ground"]), paired(small["mcq"])]]),
        f"Among {new_hits['n']} pairs that changed from a grounding miss to a hit, "
        f"{before} already had correct original MCQ answers. Of the {new_hits['n']-before} "
        f"originally incorrect answers, {recovered} became correct. Another {lost} changed from "
        "correct to incorrect. This is a descriptive subset selected by the grounding outcome.",
        "## Follow-up comparisons",
        "Both models saw the same 6,200 mismatched pairs from 208 previously observed items. "
        "The second column counts final texts that differ from O. These translations use automatic spans "
        "or full sentences, as indicated. Inline retains the source name next to its replacement.",
        table(["Input", "Changed", *(MODELS[m] for m in TWO)], rows),
        table(["Contrast", *(MODELS[m] + " [95% CI]" for m in TWO)], contrast),
        f"Mean Inline−V1 was {paired(inline)} pp (Holm p = {inline['holm']:.3f}). "
        f"The other primary comparison was grounding V1−O (Holm p = {ground['holm']:.6f}). "
        "The remaining Phase B intervals are exploratory.",
    ]


def other_screens(summary):
    control = load(REPORTS / "review/rescore.json")
    rows = []
    for k in TWO:
        inputs = load(REPORTS / "review" / k / "correct.json.gz")
        phase = summary[k]["heldout"]["generation"]["all"]
        for family in ("same_family", "other_family"):
            r = control[k][family]
            assert r["n_pairs"] == len(inputs) == 6200
            assert r["correct"] == [sum(v[arm] for v in inputs.values())
                                    for arm in ("original", "proposed", family)]
            assert r["correct"][:2] == phase["correct"][:2]
            o, v, alt = r["correct"]
            rows.append([MODELS[k], family.replace("_", " "), r["counts"]["control_edits"],
                         f"{100*alt/len(inputs):.2f}", f"{alt-o:+}", f"{v-o:+}",
                         interval(100*(v-alt)/len(inputs), *r["effects_pp"]["V1-control"][1:])])
    return [
        "## Screen control on the same follow-up pairs",
        "The solver image stays fixed. Only the OCR inventory comes from another image. "
        f"Family is inferred from filenames. V1 changed {control[TWO[0]]['same_family']['counts']['v1_edits']:,} "
        "inputs. The two net counts below "
        "show how much of each contrast comes from losses under the control.",
        table(["Model", "Donor screen", "Changed", "Control", "Control−O (count)", "V1−O (count)",
               "V1−control [95% CI]"], rows),
    ]


def ugif(data):
    rows = []
    for k in TWO:
        d = load(REPORTS / "ugif_results" / k / "results.json")
        group = d["groups"]["all"]
        n = group["n_pairs"]
        assert n == 2664 and [data[k][a] for a in d["arms"]] == group["correct"]
        a = data[k]
        ci = group["effects_pp"]["V1-O"]
        rows.append([MODELS[k], *(f"{100*a[name]/n:.2f}" for name in
                     ("original", "translation", "quoted", "proposed")),
                     interval(100*(a["proposed"]-a["original"])/n, *ci[1:])])
    return [
        "## UGIF-derived REL",
        "The 2,664 template variants cover 274 questions on 104 English Android screenshots. "
        "Five query languages and two quotation formats share English options. "
        "Intervals cluster by screenshot. This evaluates a derived MCQ task. "
        "No action sequences were scored.",
        table(["Model", "O", "Translated names", "Quoted rule", "V1", "V1−O [95% CI]"], rows),
    ]


def verify_grid(counts):
    """Recount both scoring rules and check paired input metadata using the original runs."""
    original = {}
    for idx, filename in enumerate(("qwen3_single4090_20261107/full_6x6.jsonl.gz",
                                    "mpr_gui_6x6_margin010_20261201/run/localized_b4.jsonl.gz")):
        total, generated, first = Counter(), Counter(), Counter()
        with gzip.open(ART / filename, "rt", encoding="utf-8") as fp:
            for line in fp:
                r = json.loads(line)
                uid, task, gold = r["input_id"], r["dimension"], r["gold_label"]
                image, = r["image_paths"]
                assert "/images/" in image and r["status"] == "success"
                meta = task, gold, image.rsplit("/images/", 1)[1], r["model_revision"], r["batch_size"]
                if idx == 0:
                    assert uid not in original
                    original[uid] = meta
                else:
                    assert original.pop(uid) == meta
                total[task] += 1
                generated[task] += r["parsed_generated_label"] == gold
                first[task] += r["scored_predicted_label"] == gold
        assert sum(total.values()) == counts["all"][0] == 79020
        for task, n in total.items():
            values = counts[task]
            assert (n, generated[task], first[task]) == (values[0], values[1+idx], values[3+idx]), task
    assert not original


def capabilities(replay):
    path = ART / "mpr_gui_6x6_margin010_20261201/by_dimension.csv"
    with path.open(encoding="utf-8") as f:
        counts = {r["dimension"]: tuple(int(r[k]) for k in
                  ("n", "original_generation_correct", "localized_generation_correct",
                   "original_correct", "localized_correct"))
                  for r in csv.DictReader(f) if r["subset"] == "all"}
    tasks = ("wf", "wi", "au", "ap", "ael", "rel")
    assert set(counts) == {*tasks, "all"} and counts["all"][0] == 79020
    assert counts["all"] == tuple(map(sum, zip(*(counts[k] for k in tasks))))
    rows = []
    if replay:
        verify_grid(counts)
    for task in (*tasks, "all"):
        n, a, b, first_o, first_v = counts[task]
        rows.append([task.upper(), f"{n:,}", f"{a:,}", f"{b:,}", f"{100*(b-a)/n:+.2f}",
                     f"{100*(first_v-first_o)/n:+.2f}"])
    return [
        "## Scope across all six capabilities",
        "Qwen3-VL-8B, full grid. Counts refer to generated answers. "
        "First-token scoring is shown separately. The overall row weights pairs equally.",
        table(["Task", "Pairs", "O correct", "V1 correct", "Generated Δ", "First-token Δ"], rows),
    ]


def render(replay=False):
    data = load(HERE / "evidence.json")
    summary = load(PHASE / "summary.json")
    details = load(PHASE / "details.json")
    blocks = [
        "# Manuscript tables",
        "Generated by [manuscript_tables.py](manuscript_tables.py). "
        "[Scope and sources](README_KO.md) · [Writing notes](WRITING_KO.md).",
        "O denotes the original input. Accuracies are percentages. Differences are percentage points "
        "unless marked as counts. Intervals use 95% paired cluster resampling by item unless specified. "
        "The tables retain each study's archived predictions, including repeated evaluations of identical inputs.",
        *concordance(), *controlled(data["controlled"]), *rel(data["rel"]), *phase_b(summary, details),
        *other_screens(summary), *ugif(data["ugif"]), *capabilities(replay),
    ]
    return "\n\n".join(blocks) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the checked-in tables")
    parser.add_argument("--replay", action="store_true", help="Also run paper and Phase B audits and recount both full grids")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled")
    if args.replay:
        for script, output in ((HERE / "audit.py", HERE / "evidence.json"),
                               (PHASE / "verify.py", PHASE / "details.json")):
            actual = subprocess.check_output([sys.executable, "-B", str(script)])
            if json.loads(actual) != load(output):
                raise SystemExit(f"Archive replay differs from {output.name}")
    text = render(args.replay)
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != text:
            raise SystemExit("Manuscript tables have changed")
        print("Manuscript tables verified.")
    else:
        print(text, end="")
