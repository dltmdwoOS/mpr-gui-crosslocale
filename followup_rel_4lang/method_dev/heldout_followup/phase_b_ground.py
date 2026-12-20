"""Four conditions per screenshot in the original Qwen grounding protocol."""

from pathlib import Path
import time

from followup_rel_4lang.grounding_eval import run_qwen3_grounding as g
from .phase_b_inputs import OUT, GROUND, p, q, a


def run(adapter, bundle, db, check_space):
    import torch
    from qwen_vl_utils import process_vision_info

    contract = q.read_json(GROUND / "run_contract.json")
    if contract["generation"] != {"do_sample": False, "num_beams": 1, "max_new_tokens": 64}:
        raise ValueError("Grounding decoding mismatch")
    processor = adapter.processor
    processor.tokenizer.padding_side = "left"
    model = adapter.model
    groups = p.oi.read_rows(OUT / "ground.jsonl.gz")
    done = p.records(db, "grounding")

    def predict(row):
        image = Path(bundle) / row["image_path"]
        if q.file_hash(image) != row["image_sha256"]:
            raise ValueError("Image mismatch")
        messages = [
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "image": str(image)},
                        {"type": "text", "text": g.PROMPT.format(text=text)},
                    ],
                }
            ]
            for text in row["texts"]
        ]
        rendered = [
            processor.apply_chat_template(msg, tokenize=False, add_generation_prompt=True) for msg in messages
        ]
        images, videos = process_vision_info(messages, image_patch_size=16)
        inputs = processor(text=rendered, images=images, videos=videos, padding=True, return_tensors="pt").to(
            model.device
        )
        start = time.monotonic()
        with torch.inference_mode():
            tokens = model.generate(**inputs, **contract["generation"])
        raw = processor.batch_decode(
            tokens[:, inputs.input_ids.shape[1] :],
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        )
        return dict(
            seconds=time.monotonic() - start,
            answers=[dict(text=t.strip(), **g._score(t.strip(), row)) for t in raw],
            prompt_tokens=inputs.attention_mask.sum(1).tolist(),
        )

    pending = [r for r in groups if r["pair_id"] not in done]
    pending.sort(key=lambda r: sum(map(len, r["texts"])), reverse=True)
    for i, row in enumerate(pending):
        check_space(3)
        result = predict(row)
        if len(result["answers"]) != 4:
            raise ValueError("Grounding batch size")
        p.save(db, "grounding", {row["pair_id"]: result})
        if i % 25 == 0 or i == len(pending) - 1:
            print("grounding", len(done) + i + 1, "/", len(groups), result["seconds"])
    if len(p.records(db, "grounding")) != 1896:
        raise ValueError("Incomplete grounding")
