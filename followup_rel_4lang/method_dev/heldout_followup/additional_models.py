"""Pinned, sequential checkpoint handling for the additional REL campaign."""

from contextlib import contextmanager
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
from types import SimpleNamespace

from . import archive as a, qgo_baseline as qgo


@contextmanager
def checkpoint(spec, work):
    from huggingface_hub import HfApi, snapshot_download

    model, revision = spec["model_id"], spec["revision"]
    hub = Path(os.environ["HF_HUB_CACHE"]).resolve()
    target = hub / ("models--" + model.replace("/", "--"))
    if not hub.is_relative_to(a.ROOT.parent.resolve()) or target.is_symlink():
        raise ValueError(f"Invalid personal cache location: {target}")
    work.mkdir(parents=True, exist_ok=True)
    marker = work / "cache.json"
    identity = {"target": str(target), "revision": revision}
    if not marker.exists():
        a.write_json(marker, {**identity, "created_here": not target.exists()})
    acquired = qgo.read_json(marker)
    if any(acquired[k] != v for k, v in identity.items()):
        raise ValueError(f"Cache identity changed for {model}")
    hub.mkdir(parents=True, exist_ok=True)
    snapshot = target / "snapshots" / revision
    patterns = ("*.json", "*.safetensors", "*.txt", "*.model", "*.jinja", "*.py")
    # The pinned BGE revision predates its safetensors release.
    if model == "BAAI/bge-m3":
        patterns += ("pytorch_model.bin",)
    info = HfApi().model_info(model, revision=revision, files_metadata=True)
    files = {f.rfilename: f.size for f in info.siblings if "/" not in f.rfilename or
             (model == "sentence-transformers/LaBSE" and f.rfilename == "2_Dense/model.safetensors")}
    files = {n: size for n, size in files.items() if any(fnmatchcase(n, p) for p in patterns)}
    if (info.sha != revision or "config.json" not in files
            or not any(n.endswith(".safetensors") or n == "pytorch_model.bin" for n in files)):
        raise ValueError(f"Unexpected pinned checkpoint files for {model}")
    missing = sum(size for n, size in files.items() if not (snapshot / n).is_file()
                  or (snapshot / n).stat().st_size != size)
    if shutil.disk_usage(hub).free < missing + 4 * 2**30:
        raise RuntimeError(f"{model} needs {missing / 2**30:.2f} GiB plus 4 GiB workspace reserve")
    if missing:
        print(f"Checkpoint {model}: {missing / 2**30:.2f} GiB to download", flush=True)
        got = Path(snapshot_download(model, revision=revision, cache_dir=hub, allow_patterns=sorted(files),
                                     max_workers=3))
        if got != snapshot or any(not (snapshot / n).is_file() or (snapshot / n).stat().st_size != size
                                  for n, size in files.items()):
            raise ValueError(f"Incomplete pinned snapshot: {snapshot}")
    yield snapshot
    cleanup_completed(spec, work)


def cleanup_completed(spec, work):
    marker = work / "cache.json"
    receipt = work / "cache_cleanup.json"
    if not marker.is_file() or receipt.exists():
        return
    acquired = qgo.read_json(marker)
    if not acquired["created_here"]:
        return
    model, revision = spec["model_id"], spec["revision"]
    hub = Path(os.environ["HF_HUB_CACHE"]).resolve()
    target = hub / ("models--" + model.replace("/", "--"))
    snapshots = target / "snapshots"
    if (acquired != {"target": str(target), "revision": revision, "created_here": True}
            or not hub.is_relative_to(a.ROOT.parent.resolve()) or target.is_symlink()):
        raise ValueError(f"Cannot verify the completed checkpoint identity for {model}")
    if target.exists():
        if (not shutil.rmtree.avoids_symlink_attacks or snapshots.is_symlink()
                or {p.name for p in snapshots.iterdir()} != {revision}
                or any(p.lstat().st_uid != os.getuid() for p in (target, *target.rglob("*")))):
            raise ValueError(f"Cannot verify exclusive ownership of {target}")
        shutil.rmtree(target)
        print(f"Cleared completed stage checkpoint {model}", flush=True)
    a.write_json(receipt, {"target": str(target), "revision": revision, "result": "absent"})


def text_generator(spec, snapshot):
    import torch
    from transformers import AutoModelForCausalLM, AutoProcessor, AutoTokenizer, Gemma3ForConditionalGeneration, set_seed

    torch.set_num_threads(3)
    set_seed(42)
    gemma = spec["model_id"].startswith("google/")
    free = torch.cuda.mem_get_info(0)[0] / 2**30
    minimum = 32 if gemma else 20
    if free < minimum:
        raise RuntimeError(f"{spec['model_id']} needs {minimum} GiB free VRAM, found {free:.2f}")
    if gemma:
        processor = AutoProcessor.from_pretrained(snapshot, local_files_only=True)
        tokenizer = processor.tokenizer
        cls, attention = Gemma3ForConditionalGeneration, "eager"
    else:
        tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
        cls, attention = AutoModelForCausalLM, "sdpa"
    tokenizer.padding_side = "left"
    model = cls.from_pretrained(snapshot, local_files_only=True, dtype=torch.bfloat16,
                                device_map="cuda:0", attn_implementation=attention).eval()

    def generate(prompts, cap):
        options = {"add_special_tokens": False, "padding": True, "return_tensors": "pt"}
        if gemma:
            rendered = [processor.apply_chat_template([{"role": "user", "content": [{"type": "text", "text": p}]}],
                                                       tokenize=False, add_generation_prompt=True) for p in prompts]
            encoded = processor(text=rendered, **options)
        else:
            rendered = [tokenizer.apply_chat_template([{"role": "user", "content": p}], tokenize=False,
                                                      add_generation_prompt=True, enable_thinking=False) for p in prompts]
            encoded = tokenizer(rendered, **options)
        if set(encoded) - {"input_ids", "attention_mask", "token_type_ids"}:
            raise ValueError("Unexpected non-text inputs in the preprocessing stage")
        encoded = encoded.to("cuda:0")
        if encoded.input_ids.shape[-1] > 4096:
            raise ValueError("Text stage exceeded the 4096-token input limit")
        with torch.inference_mode():
            tokens = model.generate(**encoded, do_sample=False, num_beams=1, max_new_tokens=cap,
                                    use_cache=True, logits_to_keep=1)
        return tokenizer.batch_decode(tokens[:, encoded.input_ids.shape[-1]:], skip_special_tokens=True,
                                      clean_up_tokenization_spaces=False)

    return generate


def solver_predictor(spec, snapshot):
    import torch
    from transformers import set_seed
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    from mpr_crosslocale.inference.system_prompts import ENGLISH_FIXED_PROMPT

    torch.set_num_threads(3)
    available = torch.cuda.mem_get_info(0)[0] / 2**30
    if available < 24:
        raise RuntimeError(f"Solver needs 24 GiB free VRAM, found {available:.2f}")
    set_seed(42)
    if spec.get("trust_remote_code") and snapshot.name != spec.get("revision"):
        raise ValueError("The remote-code solver requires a local snapshot of its pinned revision")
    adapter = _build_model_adapter(SimpleNamespace(attn_implementation=None, device_map="cuda:0"),
                                   {**spec, "model_id": str(snapshot)})
    return lambda rows: adapter.generate_batch(rows, "mpr_label_only_v1", spec["generation"],
                                                system_prompt=ENGLISH_FIXED_PROMPT, score_labels=True)
