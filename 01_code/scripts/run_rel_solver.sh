#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 4 ]]; then
  echo "Usage: bash $0 frozen_chain|small_pair|qwen3_vl_4b|35_8b|35_4b|25_8b|25_8b_b1|uitars|minicpm BUNDLE_ROOT [localized|original|both|heldout|frozen|remaining] [OUTPUT_DIR]" >&2
  exit 2
fi
runner="$(cd "$(dirname "$0")" && pwd -P)/run_rel_solver.sh"
repo="$(cd "$(dirname "$runner")/../.." && pwd -P)"
bundle="$(cd "$2" && pwd -P)"
artifacts="$repo/followup_rel_4lang/method_dev/artifacts"
batch=4
case "$1" in
  frozen_chain)
    [[ $# -eq 2 ]] || { echo "frozen_chain takes only BUNDLE_ROOT" >&2; exit 2; }
    mkdir -p "$artifacts"
    exec 8>"$artifacts/.rel_frozen_chain.lock"
    flock -n 8 || { echo "The REL frozen chain is already active" >&2; exit 1; }
    for solver in 35_8b uitars minicpm; do
      echo "Starting REL frozen chain stage $solver"
      MPR_REL_EVICT_ON_SUCCESS=1 MPR_REL_MIN_FREE_GPU_GIB=32 bash "$runner" "$solver" "$bundle" frozen
    done
    echo "All three REL frozen chain stages completed"
    exit 0
    ;;
  small_pair)
    [[ $# -eq 2 ]] || { echo "small_pair takes only BUNDLE_ROOT" >&2; exit 2; }
    mkdir -p "$artifacts"
    exec 8>"$artifacts/.rel_small_pair.lock"
    flock -n 8 || { echo "The two-model REL run is already active" >&2; exit 1; }
    bash "$runner" qwen3_vl_4b "$bundle" both
    exec bash "$runner" 35_8b "$bundle" both
    ;;
  qwen3_vl_4b)
    tag="qwen3_vl_4b"
    config="qwen3_vl_4b_4090_channels_last.yaml"
    ;;
  35_8b)
    tag="internvl35_8b"
    config="internvl3_5_8b_4090.yaml"
    ;;
  35_4b)
    tag="internvl35_4b"
    config="internvl3_5_4b_4090.yaml"
    ;;
  25_8b|25_8b_b1)
    tag="internvl25_8b"
    config="internvl2_5_8b.yaml"
    if [[ "$1" == 25_8b_b1 ]]; then batch=1; fi
    ;;
  uitars)
    tag="uitars_15_7b"
    config="uitars_1_5_7b_4090.yaml"
    ;;
  minicpm)
    tag="minicpm_v45"
    config="minicpm_v4_5_8b_4090.yaml"
    batch=1
    ;;
  *) echo "Unknown REL solver: $1" >&2; exit 2 ;;
esac

version="${3:-localized}"
case "$version" in
  original|localized) versions=("$version"); experiment="${tag}_rel_b${batch}_$version" ;;
  frozen) versions=(localized); experiment="${tag}_rel_b${batch}_localized" ;;
  both) versions=(original localized); experiment="${tag}_rel_b${batch}" ;;
  heldout)
    [[ "$tag" == qwen3_vl_4b ]] || { echo "heldout is configured for qwen3_vl_4b" >&2; exit 2; }
    versions=(original translated localized)
    experiment="${tag}_heldout_b${batch}"
    ;;
  remaining)
    [[ "$tag" == qwen3_vl_4b ]] || { echo "Only Qwen3-VL-4B has a completed held-out run to reuse" >&2; exit 2; }
    versions=(localized)
    experiment="${tag}_rel_b${batch}_completed"
    ;;
  *) echo "Unknown question version: $version" >&2; exit 2 ;;
esac
out="${4:-$artifacts/$experiment}"
python="${PYTHON_BIN:-$repo/.venv/bin/python}"
inputs="$bundle/evaluation/localized_questions.jsonl.gz"
model_config="$repo/01_code/configs/models/$config"
[[ -s "$inputs" && -d "$bundle/images" ]] || { echo "Invalid evaluation bundle: $bundle" >&2; exit 1; }
mkdir -p "$out"
out="$(cd "$out" && pwd -P)"
exec 9>"$out/.run.lock"
flock -n 9 || { echo "This output already has an active run: $out" >&2; exit 1; }
exec > >(tee -a "$out/run.log") 2>&1

export XDG_CACHE_HOME="${MPR_CACHE_ROOT:-/home/jovyan/seungjae/.cache}"
export HF_HOME="$XDG_CACHE_HOME/huggingface" HF_HUB_CACHE="$XDG_CACHE_HOME/huggingface/hub"
export TORCH_HOME="$XDG_CACHE_HOME/torch" PIP_CACHE_DIR="$XDG_CACHE_HOME/pip"
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 NUMEXPR_NUM_THREADS=3
export PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$repo/01_code/src:$repo"

echo "REL $version · $tag · batch $batch"
cd "$repo"
scope=(--dimensions rel)
smoke_scope=(--sample-size 1 --language-pairs en:fr fr:ja zh:en ru:th)
smoke_inputs="$inputs"
remaining_args=(--bundle "$bundle" --out "$out"
                --heldout "${MPR_REL_QWEN4_HELDOUT:-$artifacts/qwen3_vl_4b_heldout_b4}"
                --model-config "$model_config")
if [[ "$version" == remaining ]]; then
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.rel_remaining prepare "${remaining_args[@]}"
  inputs="$out/remaining_questions.jsonl.gz"
  smoke_inputs="$out/remaining_smoke.jsonl.gz"
  scope=(--explicit-pairs)
  smoke_scope=()
elif [[ "$version" == heldout ]]; then
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.frozen_rel_eval prepare \
    --bundle "$bundle" --out "$out" --model-config "$model_config"
  inputs="$out/heldout_questions.jsonl.gz"
  smoke_inputs="$out/heldout_smoke.jsonl.gz"
  scope=(--explicit-pairs)
  smoke_scope=()
elif [[ "$version" == frozen ]]; then
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.rel_remaining verify --bundle "$bundle" --out "$out"
fi
if [[ "${MPR_REL_PLAN_ONLY:-0}" == 1 ]]; then exit 0; fi

evict=0
if [[ "${MPR_REL_EVICT_ON_SUCCESS:-0}" == 1 ]]; then
  [[ "$version" == frozen && ( "$tag" == internvl35_8b || "$tag" == uitars_15_7b || "$tag" == minicpm_v45 ) ]] || {
    echo "Cache eviction is supported only for the three frozen chain stages" >&2; exit 2;
  }
  evict=1
  finish=("$python" -u -m followup_rel_4lang.method_dev.heldout_followup.rel_remaining finish
          --bundle "$bundle" --out "$out" --model-config "$model_config" --batch-size "$batch")
  if [[ -s "$out/summary.json" ]]; then
    if "${finish[@]}"; then exit 0; else result=$?; fi
    if [[ "$result" != 3 ]]; then exit "$result"; fi
  fi
fi

HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 "$python" -u - "$model_config" <<'PY'
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import shutil
import sys

from huggingface_hub import HfApi, snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError
import torch
import yaml

if not torch.cuda.is_available():
    raise SystemExit("CUDA is required for the REL evaluation")
minimum_free = float(os.environ.get("MPR_REL_MIN_FREE_GPU_GIB", "0"))
if minimum_free:
    free, total = torch.cuda.mem_get_info(0)
    print(f"CUDA device 0 free VRAM: {free / 2**30:.2f} / {total / 2**30:.2f} GiB", flush=True)
    if free < minimum_free * 2**30:
        raise SystemExit(f"Need at least {minimum_free:g} GiB free VRAM before starting this stage")
spec = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))
family = spec["model_family"]
if family.startswith("internvl"):
    import einops
    import timm
elif family in {"qwen2_5_vl", "qwen3_vl"}:
    import qwen_vl_utils
if family == "qwen3_vl":
    from transformers import Qwen3VLForConditionalGeneration
elif family == "qwen2_5_vl":
    from transformers import Qwen2_5_VLForConditionalGeneration
elif family == "minicpmv":
    from transformers import AutoModel, AutoProcessor, Qwen3ForCausalLM

def complete(snapshot):
    index = snapshot / "model.safetensors.index.json"
    weights = (set(json.loads(index.read_text())["weight_map"].values())
               if index.is_file() else {"model.safetensors"})
    required = {"config.json", "preprocessor_config.json", "tokenizer_config.json"}
    if family == "internvl2_5":
        required |= {"tokenizer.model", "modeling_internlm2.py", "modeling_internvl_chat.py"}
    elif family == "internvl3_5":
        required |= {"tokenizer.json", "modeling_internvl_chat.py", "configuration_internvl_chat.py",
                     "configuration_intern_vit.py", "modeling_intern_vit.py", "conversation.py"}
    elif family == "minicpmv":
        required |= {"tokenizer.json", "configuration_minicpm.py", "modeling_minicpmv.py",
                     "image_processing_minicpmv.py", "processing_minicpmv.py", "tokenization_minicpmv_fast.py",
                     "modeling_navit_siglip.py", "resampler.py"}
    else:
        required |= {"tokenizer.json", "chat_template.json", "vocab.json", "merges.txt"}
    # The pinned UI-TARS checkpoint has no separate generation_config.json.
    if family != "qwen2_5_vl":
        required.add("generation_config.json")
    return all((snapshot / f).is_file() for f in weights | required)

cache = Path(os.environ["HF_HUB_CACHE"])
cache.mkdir(parents=True, exist_ok=True)
patterns = ("*.json", "*.py", "*.safetensors", "*.txt", "*.model", "*.tiktoken", "*.jinja")
kwargs = dict(repo_id=spec["model_id"], revision=spec["revision"], cache_dir=cache,
              allow_patterns=patterns, max_workers=3)
try:
    snapshot = Path(snapshot_download(**kwargs, local_files_only=True))
except LocalEntryNotFoundError:
    snapshot = None
if snapshot is None or not complete(snapshot):
    files = HfApi().model_info(spec["model_id"], revision=spec["revision"], files_metadata=True).siblings
    missing_bytes = 0
    for file in files:
        if not any(fnmatchcase(file.rfilename, p) for p in patterns):
            continue
        local = snapshot / file.rfilename if snapshot is not None else None
        if local is None or not local.is_file() or local.stat().st_size != file.size:
            missing_bytes += file.size
    free = shutil.disk_usage(cache).free
    if free < missing_bytes + 2 * 2**30:
        raise SystemExit(f"HF cache has {free / 2**30:.2f} GiB free; need "
                         f"{missing_bytes / 2**30:.2f} GiB for this checkpoint and 2 GiB of headroom")
    snapshot = Path(snapshot_download(**kwargs))
    if not complete(snapshot):
        raise SystemExit(f"Incomplete checkpoint at {snapshot}")
print(f"Using checkpoint {snapshot}", flush=True)
PY

export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
args=(--repo-root "$bundle" --model-config "$model_config" "${scope[@]}"
      --batch-size "$batch" --seed 42 --system-prompt-mode english_fixed
      --prompt-profile mpr_label_only_v1 --score-labels --resume --progress)
if [[ "$tag" == qwen3_vl_4b || "$tag" == uitars_15_7b ]]; then args+=(--device-map cuda:0); fi
"$python" -u -m mpr_crosslocale.inference.run_cross_locale "${args[@]}" --localized-inputs "$smoke_inputs" \
  --question-version "${versions[-1]}" "${smoke_scope[@]}" \
  --output "$out/smoke.jsonl" --failures-out "$out/smoke_failures.jsonl"

"$python" - "$out/smoke.jsonl" "$batch" <<'PY'
import json
import math
import sys
from pathlib import Path

with Path(sys.argv[1]).open() as stream:
    success = {row["input_id"]: row for row in map(json.loads, stream) if row["status"] == "success"}
batch = int(sys.argv[2])
if len(success) != 4 or any(
    row["batch_size"] != batch or len(row["image_paths"]) != 1
    or row["prompt_token_count"] <= 0
    or row["label_scoring_method"] != "next_token_single_label"
    or set(row["label_logprobs"]) != set("ABCD")
    or not all(math.isfinite(v) for v in row["label_logprobs"].values())
    for row in success.values()
):
    raise SystemExit(f"Smoke did not produce four valid results with batch size {batch}")
print(f"Four-row GPU smoke passed with batch size {batch}", flush=True)
PY

if [[ "${MPR_REL_SMOKE_ONLY:-0}" == 1 ]]; then exit 0; fi

for question_version in "${versions[@]}"; do
  target="$out"
  if [[ "${#versions[@]}" -gt 1 ]]; then target="$out/$question_version"; fi
  if [[ "$version" == remaining ]]; then target="$out/remaining"; fi
  echo "Solving REL $question_version · $tag · batch $batch"
  "$python" -u -m mpr_crosslocale.inference.run_cross_locale "${args[@]}" \
    --localized-inputs "$inputs" --question-version "$question_version" \
    --output "$target/predictions.jsonl" --failures-out "$target/failures.jsonl"
  "$python" -m mpr_crosslocale.analysis.summarize_cross_locale \
    --input "$target/predictions.jsonl" --json-out "$target/summary.json" --csv-out "$target/summary.csv"
done
if [[ "$evict" == 1 ]]; then "${finish[@]}"; fi

if [[ "$version" == heldout ]]; then
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.frozen_rel_eval summarize --out "$out"
elif [[ "$version" == remaining ]]; then
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.rel_remaining merge "${remaining_args[@]}"
  "$python" -m mpr_crosslocale.analysis.summarize_cross_locale \
    --input "$out/predictions.jsonl" --json-out "$out/summary.json" --csv-out "$out/summary.csv"
elif [[ "$version" == both ]]; then
  "$python" - "$out" <<'PY'
import json
from pathlib import Path
import sys

out = Path(sys.argv[1])

def load(version):
    path = out / version / "predictions.jsonl"
    contract = json.loads(path.with_suffix(".jsonl.contract.json").read_text())
    if contract.pop("question_version") != version:
        raise SystemExit(f"Unexpected question version in {path}")
    with path.open() as stream:
        successes = [row for row in map(json.loads, stream) if row["status"] == "success"]
    rows = {row["input_id"]: row for row in successes}
    ids = contract["input_ids"]
    if len(ids) != len(successes) or set(ids) != rows.keys():
        raise SystemExit(f"Missing or duplicate successful predictions in {path}")
    return contract, rows

original_contract, original = load("original")
localized_contract, localized = load("localized")
if original_contract != localized_contract:
    raise SystemExit("Original and localized run contracts differ")
keys = ("image_path", "gold_label", "batch_size", "system_prompt", "hardware", "software_versions")
pairs = [(original[k], localized[k]) for k in original_contract["input_ids"]]
if any(any(a[k] != b[k] for k in keys) for a, b in pairs):
    raise SystemExit("Original and localized predictions do not share the evaluation settings")

summary = {"batch_size": original_contract["batch_size"]}
for scope, subset in {"all": pairs, "mismatch": [(a, b) for a, b in pairs if not a["matched"]]}.items():
    row = {"pairs": len(subset)}
    for mode, label in (("generated", "parsed_generated_label"), ("scored", "scored_predicted_label")):
        o = sum(a[label] == a["gold_label"] for a, _ in subset)
        l = sum(b[label] == b["gold_label"] for _, b in subset)
        row[mode] = {"original_correct": o, "localized_correct": l,
                     "localized_minus_original_pp": 100 * (l - o) / len(subset)}
    summary[scope] = row
path = out / "paired_summary.json"
path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
print(path, flush=True)
PY
fi
