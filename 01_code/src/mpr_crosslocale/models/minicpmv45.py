from __future__ import annotations

import torch
from PIL import Image

from mpr_crosslocale.inference.constrained_choice import LABELS
from mpr_crosslocale.inference.label_scoring import summarize_label_logprobs
from mpr_crosslocale.inference.prompts import build_prompt_text
from mpr_crosslocale.models.qwen25vl import QwenGenerateOutput, _clean_generation_kwargs, _torch_dtype


class MiniCPMV45Adapter:
    """Use the pinned MiniCPM native processor and expose first-token label scores."""

    def __init__(self, model_config, *, device_map=None, attn_implementation=None):
        from huggingface_hub import snapshot_download
        from transformers import AutoModel, AutoProcessor

        if model_config.get("enable_thinking", False):
            raise ValueError("MiniCPM REL label scoring requires thinking to be disabled")
        snapshot = snapshot_download(
            model_config["model_id"], revision=model_config["revision"], local_files_only=True,
        )
        # With the offline Hub ID, AutoProcessor can fall back to the tokenizer.
        # The local snapshot exposes MiniCPM's custom processor to the loader.
        common = {"trust_remote_code": True, "local_files_only": True}
        self.processor = AutoProcessor.from_pretrained(snapshot, **common)
        if not hasattr(self.processor, "tokenizer") or not hasattr(self.processor, "image_processor"):
            raise RuntimeError(f"MiniCPM's multimodal processor could not be loaded from {snapshot}")
        self.tokenizer = self.processor.tokenizer
        self.model = AutoModel.from_pretrained(
            snapshot, **common, dtype=_torch_dtype(model_config["dtype"]),
            device_map=device_map or model_config["device_strategy"],
            attn_implementation=attn_implementation or model_config["attn_implementation"],
            use_safetensors=True,
        ).eval()
        self.max_slice_nums = model_config["max_slice_nums"]
        self.label_ids = {label: self.tokenizer.encode(label, add_special_tokens=False) for label in LABELS}
        if any(len(ids) != 1 for ids in self.label_ids.values()):
            raise ValueError("Expected a single MiniCPM token per answer label")

    def generate_one(self, input_row, prompt_profile, generation_config, system_prompt=None, score_labels=False):
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        paths = input_row["image_paths"]
        with Image.open(paths[0]) as screenshot:
            image = screenshot.convert("RGB")
        question = build_prompt_text(input_row["question_raw"], prompt_profile)
        messages.append({"role": "user", "content": "(<image>./</image>)\n" + question})
        rendered = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True, enable_thinking=False,
        )
        inputs = self.processor([rendered], [[image]], max_slice_nums=self.max_slice_nums, return_tensors="pt")
        inputs = inputs.to(self.model.device)
        inputs.pop("image_sizes")
        generation = _clean_generation_kwargs(generation_config)
        if score_labels:
            generation.update(return_dict_in_generate=True, output_logits=True)
        with torch.inference_mode():
            output = self.model.generate(**inputs, tokenizer=self.tokenizer, **generation)
        summary = None
        sequences = output
        if score_labels:
            sequences = output.sequences
            if not output.logits:
                raise RuntimeError("MiniCPM generation returned no first-token logits")
            logprobs = output.logits[0][0].log_softmax(dim=-1)
            values = logprobs[[ids[0] for ids in self.label_ids.values()]].tolist()
            summary = summarize_label_logprobs(
                dict(zip(LABELS, values, strict=True)), gold_label=input_row["gold_label"],
                scoring_method="next_token_single_label", label_token_ids=self.label_ids,
            )
        generated = sequences[0].tolist()
        return QwenGenerateOutput(
            raw_output=self.tokenizer.decode(generated, skip_special_tokens=True).strip(),
            rendered_prompt=rendered,
            prompt_token_count=int(inputs["attention_mask"].sum().item()),
            output_token_count=len(generated),
            label_summary=summary,
        )
