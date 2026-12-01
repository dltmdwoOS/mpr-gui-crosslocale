#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 4 ]]; then
  echo "Usage: bash $0 small_pair|qwen3_vl_4b|35_8b|35_4b|25_8b|25_8b_b1 BUNDLE_ROOT [localized|original|both|heldout] [OUTPUT_DIR]" >&2
  exit 2
fi
runner="$(cd "$(dirname "$0")" && pwd -P)/run_rel_solver.sh"
repo="$(cd "$(dirname "$runner")/../.." && pwd -P)"
bundle="$(cd "$2" && pwd -P)"
artifacts="$repo/followup_rel_4lang/method_dev/artifacts"
batch=4
case "$1" in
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
  *) echo "Unknown REL solver: $1" >&2; exit 2 ;;
esac

version="${3:-localized}"
case "$version" in
  original|localized) versions=("$version"); experiment="${tag}_rel_b${batch}_$version" ;;
  both) versions=(original localized); experiment="${tag}_rel_b${batch}" ;;
  heldout)
    [[ "$tag" == qwen3_vl_4b ]] || { echo "heldout is configured for qwen3_vl_4b" >&2; exit 2; }
    versions=(original translated localized)
    experiment="${tag}_heldout_b${batch}"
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
if [[ "$version" == heldout ]]; then
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.frozen_rel_eval prepare \
    --bundle "$bundle" --out "$out" --model-config "$model_config"
  inputs="$out/heldout_questions.jsonl.gz"
  smoke_inputs="$out/heldout_smoke.jsonl.gz"
  scope=(--explicit-pairs)
  smoke_scope=()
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
spec = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))
if spec["model_family"].startswith("internvl"):
    import einops
    import timm
else:
    import qwen_vl_utils
    from transformers import Qwen3VLForConditionalGeneration

def complete(snapshot):
    index = snapshot / "model.safetensors.index.json"
    weights = (set(json.loads(index.read_text())["weight_map"].values())
               if index.is_file() else {"model.safetensors"})
    required = {"config.json", "generation_config.json", "preprocessor_config.json", "tokenizer_config.json"}
    if spec["model_family"] == "internvl2_5":
        required |= {"tokenizer.model", "modeling_internlm2.py", "modeling_internvl_chat.py"}
    elif spec["model_family"] == "internvl3_5":
        required |= {"tokenizer.json", "modeling_internvl_chat.py", "configuration_internvl_chat.py"}
    else:
        required |= {"tokenizer.json", "chat_template.json", "video_preprocessor_config.json"}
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
if [[ "$tag" == qwen3_vl_4b ]]; then args+=(--device-map cuda:0); fi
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

for question_version in "${versions[@]}"; do
  target="$out"
  if [[ "${#versions[@]}" -gt 1 ]]; then target="$out/$question_version"; fi
  echo "Solving REL $question_version · $tag · batch $batch"
  "$python" -u -m mpr_crosslocale.inference.run_cross_locale "${args[@]}" \
    --localized-inputs "$inputs" --question-version "$question_version" \
    --output "$target/predictions.jsonl" --failures-out "$target/failures.jsonl"
  "$python" -m mpr_crosslocale.analysis.summarize_cross_locale \
    --input "$target/predictions.jsonl" --json-out "$target/summary.json" --csv-out "$target/summary.csv"
done

if [[ "$version" == heldout ]]; then
  "$python" -u -m followup_rel_4lang.method_dev.heldout_followup.frozen_rel_eval summarize --out "$out"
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
