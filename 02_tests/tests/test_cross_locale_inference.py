import gzip
import hashlib
import json
from argparse import Namespace
from pathlib import Path

import pytest
import torch
from mpr_crosslocale.analysis.summarize_cross_locale import summarize
from mpr_crosslocale.inference import run_cross_locale
from mpr_crosslocale.inference.label_scoring import summarize_label_logprobs
from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter, main
from mpr_crosslocale.inference.runtime import (
    existing_success_ids,
    hardware_metadata,
    select_item_shard,
)
from mpr_crosslocale.inference.system_prompts import build_system_prompt
from mpr_crosslocale.models.internvl25 import (
    InternVL25Adapter,
    _is_usable_tokenizer,
    dynamic_preprocess,
    ensure_generation_mixin,
)
from mpr_crosslocale.models.qwen25vl import (
    Qwen25VLAdapter,
    _model_class,
    _vision_process_kwargs,
)


def write_manifest(path: Path) -> None:
    rows = []
    for dimension in ("wf", "wi", "au", "ap", "ael", "rel", "ri", "si"):
        for language in ("en", "ja"):
            rows.append(
                {
                    "sample_id": f"{dimension}::1/foo.jpg::{language}",
                    "parallel_id": f"{dimension}::1/foo.jpg",
                    "dimension": dimension,
                    "language": language,
                    "question_raw": f"Question {language}? A: one B: two C: three D: four",
                    "question_stem": f"Question {language}?",
                    "options": {"A": "one", "B": "two", "C": "three", "D": "four"},
                    "option_order": ["A", "B", "C", "D"],
                    "answer_raw": "A",
                    "gold_label": "A",
                    "image_paths": [f"data/{language}/foo.jpg"],
                    "num_images": 1,
                    "frame_order": "single_image",
                }
            )
    path.write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n",
        encoding="utf-8",
    )


def test_item_shards_keep_languages_and_conditions_together():
    rows = [{"parallel_id": f"item-{i}", "input_id": f"{i}-{lang}-{condition}"}
            for i in range(30) for lang in ("en", "zh") for condition in ("O", "R", "C", "F")]
    shards = [select_item_shard(rows, 8, index) for index in range(8)]
    flattened = [r["input_id"] for shard in shards for r in shard]
    assert len(flattened) == len(set(flattened)) == len(rows)
    assert set(flattened) == {r["input_id"] for r in rows}
    for pid in {r["parallel_id"] for r in rows}:
        assert sum(any(r["parallel_id"] == pid for r in shard) for shard in shards) == 1
    with pytest.raises(ValueError):
        select_item_shard(rows, 8, 8)


def test_cross_locale_dry_run_shards_partition_the_full_plan(tmp_path):
    manifest = tmp_path / "manifest.jsonl"
    write_manifest(manifest)
    all_ids = set()
    seen = set()
    for index in range(4):
        output = tmp_path / f"shard-{index}.jsonl"
        main(["--manifest", str(manifest), "--output", str(output), "--dry-run",
              "--language-pairs", "en:ja", "ja:en", "--num-shards", "4", "--shard-index", str(index)])
        rows = [json.loads(line) for line in output.read_text().splitlines()]
        ids = {r["input_id"] for r in rows}
        assert not seen & ids
        seen |= ids
        all_ids.update(ids)
    full = tmp_path / "full.jsonl"
    main(["--manifest", str(manifest), "--output", str(full), "--dry-run",
          "--language-pairs", "en:ja", "ja:en"])
    assert all_ids == {json.loads(line)["input_id"] for line in full.read_text().splitlines()}


def test_cross_locale_rejects_changed_generation_contract(tmp_path):
    manifest = tmp_path / "manifest.jsonl"
    write_manifest(manifest)
    output = tmp_path / "dry.jsonl"
    options = ["--manifest", str(manifest), "--output", str(output), "--dry-run",
               "--language-pairs", "en:ja"]
    main(options + ["--max-new-tokens", "2"])
    with pytest.raises(ValueError, match="different experiment contract"):
        main(options + ["--max-new-tokens", "3"])


def test_portable_eval_preserves_pair_specific_text_and_detects_corrupt_images(tmp_path):
    bundle = tmp_path / "relocated"
    image = bundle / "images/example.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"image")
    inputs = bundle / "inputs.jsonl.gz"
    row = {
        "pair_id": "cross_locale::rel::example::q=en::gui=ja", "parallel_id": "rel::example",
        "dimension": "rel", "source_language": "en", "gui_language": "ja",
        "question_raw": "Where is Search? A: one B: two C: three D: four",
        "question": "Where is 検索? A: one B: two C: three D: four",
        "image_path": "images/example.png", "image_sha256": hashlib.sha256(b"image").hexdigest(),
        "gold_answer": "A",
    }
    with gzip.open(inputs, "wt", encoding="utf-8") as stream:
        stream.write(json.dumps(row) + "\n")
    config = Path(__file__).resolve().parents[2] / "01_code/configs/models/qwen3_vl_8b_4090_channels_last.yaml"
    args = ["--localized-inputs", str(inputs), "--repo-root", str(bundle),
            "--model-config", str(config), "--language-pairs", "en:ja", "--dry-run"]
    for version, text, condition in (("localized", row["question"], "localized_mismatch"),
                                     ("original", row["question_raw"], "raw_mismatch")):
        output = tmp_path / f"{version}.jsonl"
        flags = args + ["--question-version", version, "--output", str(output)]
        main(flags)
        prediction = json.loads(output.read_text())
        assert prediction["input_id"] == row["pair_id"] and prediction["image_path"] == str(image)
        assert prediction["condition"] == condition and text in prediction["rendered_prompt"]

    translated = "Where is Recherche? A: one B: two C: three D: four"
    first = {**row, "question_translated": translated}
    second = {**first, "gui_language": "fr", "pair_id": "cross_locale::rel::example::q=en::gui=fr"}
    with gzip.open(inputs, "wt", encoding="utf-8") as stream:
        for example in (first, second):
            stream.write(json.dumps(example) + "\n")
    output = tmp_path / "explicit.jsonl"
    main(["--localized-inputs", str(inputs), "--repo-root", str(bundle), "--model-config", str(config),
          "--explicit-pairs", "--question-version", "translated", "--dry-run", "--output", str(output)])
    predictions = [json.loads(line) for line in output.read_text().splitlines()]
    assert [p["input_id"] for p in predictions] == [first["pair_id"], second["pair_id"]]
    assert all(p["condition"] == "translated_mismatch" and translated in p["rendered_prompt"] for p in predictions)

    image.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="Screenshot checksum differs"):
        main(args + ["--output", str(tmp_path / "invalid.jsonl")])


def test_system_prompt_modes():
    fixed, fixed_language, version = build_system_prompt("english_fixed", "ja")
    aligned, aligned_language, same_version = build_system_prompt("query_aligned", "ja")

    assert fixed_language == "en"
    assert aligned_language == "ja"
    assert version == same_version
    assert fixed != aligned


def test_qwen_model_family_rejects_unknown_family():
    with pytest.raises(ValueError, match="Unsupported Qwen model_family"):
        _model_class("unknown")


def test_qwen3_uses_vision_patch_size_from_processor():
    image_processor = type("ImageProcessor", (), {"patch_size": 16})()
    processor = type("Processor", (), {"image_processor": image_processor})()

    assert _vision_process_kwargs("qwen3_vl", processor) == {"image_patch_size": 16}
    assert _vision_process_kwargs("qwen2_5_vl", processor) == {}


def test_internvl_builds_numbered_multi_image_prompt():
    question = InternVL25Adapter.build_question(
        {
            "image_paths": ["one.png", "two.png"],
            "question_raw": "Which option is correct?",
        },
        "mpr_label_only_v1",
    )

    assert question.count("<image>") == 2
    assert question.startswith("Image-1: <image>\nImage-2: <image>\n")
    assert question.endswith("Respond with exactly one label: A, B, C, or D.")


def test_internvl_batch_preserves_image_tiles_prompt_and_label_order():
    from types import SimpleNamespace

    labels = dict(zip("ABCD", range(4, 8), strict=True))
    rows = [{"image_paths": [str(i)], "question_raw": f"Question {i}?", "gold_label": label}
            for i, label in enumerate(labels, 1)]

    class Tokenizer:
        padding_side = "right"
        pad_token_id = 0

        def convert_tokens_to_ids(self, value):
            return {"<IMG_CONTEXT>": 1, "<end>": 2}[value]

        def __call__(self, prompts, return_tensors, padding):
            assert self.padding_side == "left"
            contexts = [p.count("<IMG_CONTEXT>") for p in prompts]
            assert contexts == [2, 4, 6, 8]
            data = torch.tensor([[0] * (8 - n) + [1] * n + [3] for n in contexts])
            return {"input_ids": data, "attention_mask": data.ne(0).long()}

        def encode(self, label, add_special_tokens):
            return [labels[label]]

        def batch_decode(self, rows, **kwargs):
            assert rows == [[4, 2], [5, 2], [6, 2], [7, 2]]
            return list(labels)

    class Template:
        sep = "<end>"
        roles = ("user", "assistant")

        def __init__(self):
            self.messages = []

        def append_message(self, role, text):
            self.messages.append(f"{role}: {text or ''}")

        def get_prompt(self):
            return self.system_message + "\n" + "\n".join(self.messages)

    calls = []

    def generate(**kwargs):
        calls.append(kwargs)
        assert kwargs["input_ids"].shape == kwargs["attention_mask"].shape == (4, 9)
        assert kwargs["pixel_values"].flatten().tolist() == [1, 2, 2, 3, 3, 3, 4, 4, 4, 4]
        assert kwargs["eos_token_id"] == 2 and kwargs["output_logits"] and kwargs["return_dict_in_generate"]
        logits = torch.zeros(4, 8)
        logits[:, 4:] = torch.eye(4) * 10
        return SimpleNamespace(sequences=torch.tensor([[i, 2, 0] for i in labels.values()]), logits=(logits,))

    adapter = object.__new__(InternVL25Adapter)
    adapter.tokenizer = Tokenizer()
    adapter.model = SimpleNamespace(
        device="cpu", num_image_token=2, conv_template=Template(), generate=generate, system_message="default",
    )
    adapter._prepare_images = lambda paths: (torch.full((int(paths[0]), 1), int(paths[0])), (int(paths[0]),))
    outputs = adapter.generate_batch(rows, "mpr_label_only_v1", {"max_new_tokens": 2},
                                     system_prompt="English prompt", score_labels=True)
    assert len(calls) == 1 and adapter.tokenizer.padding_side == "right"
    assert [o.raw_output for o in outputs] == list(labels)
    assert [o.label_summary.scored_predicted_label for o in outputs] == list(labels)
    assert [o.prompt_token_count for o in outputs] == [3, 5, 7, 9]
    assert [o.visual_token_count for o in outputs] == [2, 4, 6, 8]
    assert all(o.output_token_count == 2 for o in outputs)
    assert all(o.rendered_prompt.startswith("English prompt\nuser: <image>") for o in outputs)


def test_internvl_dynamic_preprocess_respects_visual_budget():
    from PIL import Image

    image = Image.new("RGB", (1792, 448))
    tiles = dynamic_preprocess(image, max_num=7, image_size=448, use_thumbnail=True)

    assert 1 < len(tiles) <= 8
    assert all(tile.size == (448, 448) for tile in tiles)


def test_internvl_generation_compatibility_is_noop_when_generate_exists():
    language_model = type(
        "InternLM2ForCausalLM",
        (),
        {
            "generate": lambda self: None,
            "_supports_default_dynamic_cache": classmethod(lambda cls: True),
        },
    )()
    model = type("Model", (), {"language_model": language_model})()

    assert ensure_generation_mixin(model) is False
    assert model.language_model._supports_default_dynamic_cache() is False


def test_internvl35_native_language_model_is_left_untouched():
    language_class = type(
        "Qwen3ForCausalLM",
        (),
        {
            "generate": lambda self: None,
            "_supports_default_dynamic_cache": classmethod(lambda cls: True),
        },
    )
    model = type("Model", (), {"language_model": language_class()})()

    assert ensure_generation_mixin(model) is False
    assert model.language_model.__class__ is language_class
    assert model.language_model._supports_default_dynamic_cache() is True


def test_model_factory_builds_internvl35_family(monkeypatch):
    captured = {}
    monkeypatch.setattr(run_cross_locale, "InternVL25Adapter", lambda **kwargs: captured.update(kwargs) or "ok")
    config = {
        "model_id": "OpenGVLab/InternVL3_5-8B", "model_family": "internvl3_5",
        "revision": "9bb6a56ad9cc69db95e2d4eeb15a52bbcac4ef79", "attn_implementation": "eager",
        "use_flash_attn": False, "max_num": 7,
    }
    adapter = run_cross_locale._build_model_adapter(Namespace(attn_implementation=None, device_map="cuda:0"), config)

    assert adapter == "ok"
    assert captured["model_id"] == "OpenGVLab/InternVL3_5-8B"
    assert captured["use_flash_attn"] is False
    assert captured["max_num"] == 7


def test_internvl_rejects_boolean_tokenizer_sentinel():
    tokenizer = type(
        "Tokenizer",
        (),
        {
            "__call__": lambda self: None,
            "batch_decode": lambda self: None,
            "convert_tokens_to_ids": lambda self: None,
            "encode": lambda self: None,
        },
    )()

    assert _is_usable_tokenizer(False) is False
    assert _is_usable_tokenizer(tokenizer) is True


def test_model_factory_builds_internvl_with_parallel_settings(monkeypatch):
    captured = {}

    def fake_adapter(**kwargs):
        captured.update(kwargs)
        return "internvl-adapter"

    monkeypatch.setattr(run_cross_locale, "InternVL25Adapter", fake_adapter)
    args = Namespace(attn_implementation=None, device_map=None)
    config = {
        "model_id": "OpenGVLab/InternVL2_5-8B",
        "model_family": "internvl2_5",
        "revision": "pinned",
        "dtype": "bfloat16",
        "device_strategy": "auto",
        "trust_remote_code": True,
        "attn_implementation": "eager",
        "use_flash_attn": False,
        "input_size": 448,
        "min_num": 1,
        "max_num": 7,
        "use_thumbnail": True,
    }

    adapter = _build_model_adapter(args, config)

    assert adapter == "internvl-adapter"
    assert captured["revision"] == "pinned"
    assert captured["max_num"] == 7
    assert captured["use_flash_attn"] is False


def test_internvl_rejects_sdpa_backend():
    args = Namespace(attn_implementation="sdpa", device_map=None)
    config = {
        "model_id": "OpenGVLab/InternVL2_5-8B",
        "model_family": "internvl2_5",
        "revision": "pinned",
    }

    with pytest.raises(ValueError, match="not 'sdpa'"):
        _build_model_adapter(args, config)


def test_label_scoring_entropy_and_margins():
    summary = summarize_label_logprobs(
        {"A": -0.1, "B": -2.0, "C": -3.0, "D": -4.0},
        gold_label="A",
        scoring_method="fixture",
    )

    assert summary.scored_predicted_label == "A"
    assert summary.gold_rank == 1
    assert summary.top1_top2_margin > 0
    assert summary.gold_vs_best_wrong_margin > 0
    assert summary.entropy > 0


def test_qwen_label_summary_uses_next_token_logits():
    adapter = object.__new__(Qwen25VLAdapter)
    adapter.processor = type(
        "Processor",
        (),
        {
            "tokenizer": type(
                "Tokenizer",
                (),
                {"encode": lambda self, label, add_special_tokens: [ord(label)]},
            )()
        },
    )()
    logits = torch.full((128,), -10.0)
    logits[ord("C")] = 3.0

    summary = adapter._summarize_label_logits(logits, {"gold_label": "C"})

    assert summary.scored_predicted_label == "C"
    assert summary.label_token_ids == {label: [ord(label)] for label in ("A", "B", "C", "D")}
    assert summary.scoring_method == "next_token_single_label"


def test_hardware_metadata_has_reproducibility_fields():
    metadata = hardware_metadata()

    assert set(metadata) == {
        "cuda_available",
        "cuda_runtime_version",
        "gpu_count",
        "gpus",
    }
    assert metadata["gpu_count"] == len(metadata["gpus"])
    assert all(
        set(gpu) == {
            "index",
            "name",
            "compute_capability",
            "total_memory_bytes",
        }
        for gpu in metadata["gpus"]
    )


def test_dry_run_and_mock_runner_without_model(tmp_path: Path):
    manifest = tmp_path / "manifest.jsonl"
    dry_output = tmp_path / "dry.jsonl"
    mock_output = tmp_path / "mock.jsonl"
    sample_manifest = tmp_path / "sample.json"
    write_manifest(manifest)

    main(
        [
            "--manifest",
            str(manifest),
            "--output",
            str(dry_output),
            "--language-pairs",
            "en:ja",
            "ja:en",
            "--dimensions",
            "wf",
            "wi",
            "au",
            "ap",
            "ael",
            "rel",
            "ri",
            "si",
            "--sample-size",
            "2",
            "--sample-unit",
            "semantic_items",
            "--sample-manifest-out",
            str(sample_manifest),
            "--dry-run",
        ]
    )
    dry_rows = [json.loads(line) for line in dry_output.read_text(encoding="utf-8").splitlines()]
    assert len(dry_rows) == 4
    assert all(row["status"] == "dry_run" for row in dry_rows)
    assert all(row["attn_implementation"] for row in dry_rows)
    assert all("torch" in row["software_versions"] for row in dry_rows)
    assert all("transformers" in row["software_versions"] for row in dry_rows)
    assert all("cuda_runtime_version" in row["hardware"] for row in dry_rows)
    assert all("gpus" in row["hardware"] for row in dry_rows)
    assert json.loads(sample_manifest.read_text(encoding="utf-8"))["n_evaluations"] == 4

    main(
        [
            "--manifest",
            str(manifest),
            "--output",
            str(mock_output),
            "--language-pairs",
            "en:ja",
            "ja:en",
            "--dimensions",
            "wf",
            "wi",
            "--sample-size",
            "1",
            "--sample-unit",
            "semantic_items",
            "--mock-model",
            "--resume",
        ]
    )
    assert len(existing_success_ids(mock_output)) == 2


def test_runner_rejects_mixed_model_output(tmp_path: Path):
    manifest = tmp_path / "manifest.jsonl"
    output = tmp_path / "mixed.jsonl"
    write_manifest(manifest)
    output.write_text(
        json.dumps({"model_id": "another/model", "status": "success"}) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Refusing to mix model"):
        main(
            [
                "--manifest",
                str(manifest),
                "--model-config",
                "configs/models/internvl2_5_8b.yaml",
                "--output",
                str(output),
                "--language-pairs",
                "en:ja",
                "--dimensions",
                "wf",
                "--sample-size",
                "1",
                "--dry-run",
            ]
        )


def test_aggregation_6x6_shape():
    rows = []
    for q_lang in ("en", "zh", "fr", "ru", "ja", "th"):
        for g_lang in ("en", "zh", "fr", "ru", "ja", "th"):
            rows.append(
                {
                    "status": "success",
                    "question_language": q_lang,
                    "gui_language": g_lang,
                    "dimension": "wf",
                    "matched": q_lang == g_lang,
                    "gold_label": "A",
                    "scored_predicted_label": "A",
                    "correct": True,
                    "parallel_id": f"wf::{q_lang}:{g_lang}",
                    "parse_success": True,
                    "generation_scoring_disagreement": False,
                    "gold_probability": 0.8,
                    "top1_top2_margin": 0.5,
                    "gold_vs_best_wrong_margin": 0.5,
                    "entropy": 0.7,
                }
            )

    summary = summarize(rows)

    assert summary["accuracy_matrix"]["en"]["ja"]["n"] == 1
    assert summary["matched_mean"] == 1.0
    assert summary["mismatch_mean"] == 1.0
    assert summary["macro_f1"] == 0.25


def test_cross_locale_real_batch_preserves_order_and_scores():
    from types import SimpleNamespace
    calls = []
    class Adapter:
        def generate_batch(self, rows, *args, **kwargs):
            calls.append(len(rows))
            return [r["input_id"] for r in rows]
        def generate_one(self, row, *args, **kwargs):
            calls.append(1)
            return row["input_id"]
    rows = [{"input_id":str(i),"question_language":"en"} for i in range(7)]
    args = SimpleNamespace(batch_size=4, mock_model=False, system_prompt_mode="english_fixed",score_labels=True)
    results = list(run_cross_locale.batch_outputs(rows,Adapter(),args,"mpr_label_only_v1",{}))
    assert calls == [4,3]
    assert [r[1] for r in results] == [str(i) for i in range(7)]
    assert all(r[2] is None for r in results)

    calls.clear()
    results = list(run_cross_locale.batch_outputs(
        rows, Adapter(), args, "mpr_label_only_v1", {}, completed={"0", "4", "5", "6"},
    ))
    assert calls == [4]
    assert [r[1] for r in results] == ["1", "2", "3"]


def test_cross_locale_batch_size_is_part_of_resume_contract(tmp_path):
    manifest = tmp_path / 'manifest.jsonl'
    write_manifest(manifest)
    output = tmp_path / 'predictions.jsonl'
    options=['--manifest',str(manifest),'--output',str(output),'--dry-run','--language-pairs','en:ja']
    main(options+['--batch-size','4'])
    with pytest.raises(ValueError, match='different experiment contract'):
        main(options+['--batch-size','3'])
