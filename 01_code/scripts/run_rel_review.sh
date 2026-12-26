#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD:$PWD/01_code/src"
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME=$XDG_CACHE_HOME/huggingface HF_HUB_CACHE=$XDG_CACHE_HOME/huggingface/hub TORCH_HOME=$XDG_CACHE_HOME/torch PIP_CACHE_DIR=$XDG_CACHE_HOME/pip
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=120 HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0
export PADDLE_HOME="$XDG_CACHE_HOME/paddle" HOME=/home/jovyan/seungjae
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
root=followup_rel_4lang/method_dev
out=$root/artifacts/review_v1
module=followup_rel_4lang.method_dev.heldout_followup
stage=${1:-check}
mkdir -p "$out" "$XDG_CACHE_HOME/tmp"
export TMPDIR="$XDG_CACHE_HOME/tmp"
exec 9>"$out/.lock"
flock -n 9 || { echo "Review already running"; exit 1; }
py=.venv/bin/python
setup_ocr() {
    local env="$XDG_CACHE_HOME/venvs/mpr-review-ocr"
    if [[ ! -x "$env/bin/python" ]]; then
        "$py" -m venv "$env"
    fi
    local ocr="$env/bin/python"
    # Mirror the solver's package search order after the OCR-local dependencies.
    # The solver inherits torch and its CUDA runtime from the base interpreter.
    "$py" - "$env" <<'PY'
import os, site, sys
from pathlib import Path
env = Path(sys.argv[1])
dest = env / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages/mpr_torch.pth"
if (dest.is_symlink() or not dest.resolve().is_relative_to(Path(os.environ["XDG_CACHE_HOME"]) / "venvs")
        or dest.parent.stat().st_uid != os.getuid() or (dest.exists() and dest.stat().st_uid != os.getuid())):
    raise RuntimeError("Unsafe OCR package path")
paths = "".join(p + "\n" for p in site.getsitepackages() if Path(p).is_dir())
if not dest.exists() or dest.read_text() != paths:
    dest.write_text(paths)
PY
    "$ocr" -c 'import torch; print("OCR torch", torch.__version__, torch.__file__, flush=True)'
    if ! "$ocr" -c 'from importlib.metadata import version; assert version("rapidocr")=="3.10.0" and version("paddlepaddle-gpu")=="3.3.0"' 2>/dev/null; then
        "$ocr" -m pip install -r "$root/requirements-ocr-gpu.txt" astor protobuf httpx
        "$ocr" -m pip install --no-deps --index-url https://www.paddlepaddle.org.cn/packages/stable/cu130/ paddlepaddle-gpu==3.3.0
    fi
    "$ocr" -u -m "$module.review_ocr" "$@"
}
run_review() {
    echo "$(date -u) $stage"
    case "$stage" in
        audit) "$py" -c "from $module.review_controls import audit; audit()" ;;
        ocr-smoke) setup_ocr --smoke ;;
        check) "$py" -u -c "from $module.review_external import preflight; preflight()" ;;
        prepare|all)
            if [[ ! -f "$out/ready.json" ]]; then
                "$py" -u -c "from $module.review_external import preflight, images; preflight(); images()"
                setup_ocr
                "$py" -u -c "from $module.review_external import gemma; gemma()"
                "$py" -u -c "from $module.review_external import finish; finish()"
            fi ;;
        solve) test -f "$out/ready.json" || { echo "Run prepare first"; exit 1; } ;;
        *) echo "Expected check, audit, ocr-smoke, prepare, solve, or all"; exit 2 ;;
    esac
    if [[ "$stage" == solve || "$stage" == all ]]; then
        for model in qwen3_vl_8b internvl35_4b; do
            "$py" -u -c "from $module.review_solver import solve; solve('$model')"
        done
    fi
    echo "$(date -u) $stage complete"
}
# Keep the background exit code and a separate log per command.
exec > >(sed -u -E 's|https?[^[:space:]]+|[URL]|g' | tee -a "$out/$stage.log") 2>&1
run_review
