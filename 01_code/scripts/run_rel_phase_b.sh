#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD:$PWD/01_code/src"
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME=$XDG_CACHE_HOME/huggingface HF_HUB_CACHE=$XDG_CACHE_HOME/huggingface/hub TORCH_HOME=$XDG_CACHE_HOME/torch PIP_CACHE_DIR=$XDG_CACHE_HOME/pip
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=120
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
out=followup_rel_4lang/method_dev/artifacts/rel_phase_b_v1
mkdir -p "$out"
exec 9>"$out/.run.lock"
case "${1:-}" in
    all|preprocess|inference) ;;
    *) echo "Usage: $0 {all|preprocess|inference}" >&2; exit 2 ;;
esac
exec 8>"$out/.controller.lock"
flock -n 8 || { echo "Controller already active"; exit 1; }
echo $$ > "$out/queue.pid"
echo "Controller $$ waiting for exclusive access"
flock 9
exec >>"$out/run.log" 2>&1
echo "$(date -u +%FT%TZ) starting $1 pid $$"
echo $$ > "$out/run.pid"
trap 'echo "$(date -u +%FT%TZ) exit $?"' EXIT
module=followup_rel_4lang.method_dev.heldout_followup
guard() {
    .venv/bin/python - <<'PY'
import torch,shutil
from pathlib import Path
stats=dict(line.split() for line in Path('/sys/fs/cgroup/memory.stat').read_text().splitlines())
available=(int(Path('/sys/fs/cgroup/memory.max').read_text())-int(Path('/sys/fs/cgroup/memory.current').read_text())+int(stats['inactive_file']))/2**30
vram=torch.cuda.mem_get_info()[0]/2**30
disk=shutil.disk_usage('.').free/2**30
print("RAM (incl reclaimable), VRAM, disk free GiB",available,vram,disk)
if min(available,vram)<32 or disk<6:
    raise SystemExit("Insufficient resource headroom")
PY
}

stage() {
    echo "$(date -u +%FT%TZ) phase_b $1"
    .venv/bin/python -u -m "$module.phase_b" "$1" 2>&1 | sed -u -E 's|https?[^[:space:]]+|[URL]|g'
}
if [[ $1 != inference ]]; then
    stage prepare
    guard
    stage extract
    stage freeze
fi
if [[ $1 != preprocess ]]; then
    for solver in qwen3_vl_8b internvl35_4b; do
        guard
        stage "$solver"
    done
    stage analyze
fi
