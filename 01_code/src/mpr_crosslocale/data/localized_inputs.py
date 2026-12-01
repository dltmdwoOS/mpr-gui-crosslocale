"""Read portable stem-localized evaluation inputs and verify their screenshots."""

from __future__ import annotations

from dataclasses import replace
import gzip
import json
from pathlib import Path

from mpr_crosslocale.data.cross_locale_sampling import CrossLocalePlan, build_cross_locale_plan
from mpr_crosslocale.data.schema import LANGUAGES
from mpr_crosslocale.data.validate_release import file_sha256


def load_localized_inputs(path: Path, bundle_root: Path, question_version: str) -> list[dict]:
    image_root = (bundle_root / "images").resolve()
    if image_root != bundle_root / "images":
        raise ValueError("The evaluation image directory must be inside the bundle")
    question_key = {"localized": "question", "original": "question_raw", "translated": "question_translated"}[question_version]
    mismatch_condition = {"localized": "localized_mismatch", "original": "raw_mismatch",
                          "translated": "translated_mismatch"}[question_version]
    open_file = gzip.open if path.suffix == ".gz" else open
    images, seen, rows = {}, set(), []
    with open_file(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            pair, item = row["pair_id"], row["parallel_id"]
            src, gui = row["source_language"], row["gui_language"]
            if (pair in seen or src not in LANGUAGES or gui not in LANGUAGES
                    or pair != f"cross_locale::{item}::q={src}::gui={gui}"):
                raise ValueError(f"Invalid or duplicate evaluation pair {pair}")
            seen.add(pair)
            relative = Path(row["image_path"])
            image = (bundle_root / relative).resolve()
            if relative.is_absolute() or relative.parts[:1] != ("images",) or not image.is_relative_to(image_root):
                raise ValueError(f"Expected a bundle-relative screenshot for {pair}")
            if image not in images:
                images[image] = file_sha256(image)
            if images[image] != row["image_sha256"]:
                raise ValueError(f"Screenshot checksum differs for {pair}: {image}")
            question, label = row[question_key], row["gold_answer"]
            if not isinstance(question, str) or not question.strip() or label not in ("A", "B", "C", "D"):
                raise ValueError(f"Expected a scored multiple-choice question for {pair}")
            matched = src == gui
            condition = "canonical_matched" if matched else mismatch_condition
            rows.append({
                "input_id": pair, "parallel_id": item, "semantic_item_id": item,
                "condition": condition, "matched": matched, "dimension": row["dimension"],
                "question_language": src, "gui_language": gui, "question_sample_id": f"{item}::{src}",
                "gui_sample_id": f"{item}::{gui}", "question_raw": question, "gold_label": label,
                "image_paths": [str(image)], "num_images": 1, "frame_order": "single_image",
            })
    if not rows:
        raise ValueError("The localized evaluation set contains no rows")
    return rows


def plan_explicit_localized_inputs(rows):
    """Keep the explicit pairs and their order, including sparse item/direction coverage."""
    pairs = list(dict.fromkeys((row["question_language"], row["gui_language"]) for row in rows))
    return CrossLocalePlan(
        rows=rows, language_pairs=pairs, n_semantic_items=len({row["parallel_id"] for row in rows}),
        n_evaluations=len(rows), missing=[],
    )


def plan_localized_inputs(rows, language_pairs, dimensions, sample_size, sample_unit, seed):
    sources = {}
    by_id = {row["input_id"]: row for row in rows}
    for row in rows:
        # The original planner selects by item, direction and dimension. Pair-specific
        # question text is supplied only after that selection, so it is never recombined.
        for role, language in (("question", row["question_language"]), ("gui", row["gui_language"])):
            sample_id = row[f"{role}_sample_id"]
            sources.setdefault(sample_id, {
                "sample_id": sample_id, "parallel_id": row["parallel_id"], "language": language,
                "dimension": row["dimension"], "question_raw": "", "answer_raw": "", "gold_label": None,
                "image_paths": [], "num_images": 1, "frame_order": "single_image",
            })
    plan = build_cross_locale_plan(list(sources.values()), language_pairs, dimensions,
                                   sample_size, sample_unit, seed)
    missing = [row["input_id"] for row in plan.rows if row["input_id"] not in by_id]
    if missing:
        raise ValueError(f'The portable bundle is missing {len(missing)} planned pairs, including {missing[0]}')
    return replace(plan, rows=[by_id[row["input_id"]] for row in plan.rows])
