#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONPATH="$PWD:$PWD/01_code/src"
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME=$XDG_CACHE_HOME/huggingface HF_HUB_CACHE=$XDG_CACHE_HOME/huggingface/hub TORCH_HOME=$XDG_CACHE_HOME/torch PIP_CACHE_DIR=$XDG_CACHE_HOME/pip
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false
export HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=120 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export PADDLE_HOME="$XDG_CACHE_HOME/paddle" HOME=/home/jovyan/seungjae
unset TRANSFORMERS_CACHE HUGGINGFACE_HUB_CACHE
umask 077
out=followup_rel_4lang/method_dev/artifacts/poly_solver
mkdir -p "$out" "$XDG_CACHE_HOME/tmp"
export TMPDIR="$XDG_CACHE_HOME/tmp"
if [[ ${1:-} == background ]]; then
  nohup bash 01_code/scripts/run_poly_solver.sh all >>"$out/run.log" 2>&1 </dev/null &
  echo "PID $!"
  exit 0
fi

exec 9>"$out/.lock"
flock -n 9 || { echo "Pilot already running"; exit 1; }
module=followup_rel_4lang.method_dev.heldout_followup.poly_solver
run() { .venv/bin/python -u -m "$module" "$1"; }
case ${1:-all} in
  all) run check; run translate; run solve; run score ;;
  check|translate|smoke|solve|score) run "$1" ;;
  *) exit 2 ;;
esac
