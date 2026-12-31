#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
export HOME="$(dirname "$PWD")" TZ=Asia/Seoul HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export XDG_CACHE_HOME="$HOME/.cache" HF_HOME="$HOME/.cache/huggingface" TORCH_HOME="$HOME/.cache/torch" PIP_CACHE_DIR="$HOME/.cache/pip"
export HF_HUB_CACHE="$HF_HOME/hub" TOKENIZERS_PARALLELISM=false PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR="$HOME/.cache/tmp"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
umask 077
dest="$PWD/name_audit_v2/work"
export PYTHONPATH="$dest/mlx_env:$PWD/name_audit_v2"
if [[ ${1:-} = child ]]; then
 export RUN=$2
 trap 'rc=$?; echo "$rc" > "$RUN/exit_code"; echo "$(date -Iseconds) exit $rc"' EXIT
 "$HOME/.cache/venvs/mpr-rel-bridge/bin/python" -Bu name_audit_v2/translation.py --run
else
 test -f "$dest/mlx_files.json"
 run=$(mktemp -d "$dest/$(date +%Y%m%dT%H%M%S)_mlx_XXXX")
 nohup setsid bash name_audit_v2/translate.sh child "$run" > "$run/console.log" 2>&1 </dev/null &
 echo "$run"
fi
