#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
export HOME="$(dirname "$PWD")" TZ=Asia/Seoul HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export XDG_CACHE_HOME="$HOME/.cache" HF_HOME="$HOME/.cache/huggingface" TORCH_HOME="$HOME/.cache/torch" PIP_CACHE_DIR="$HOME/.cache/pip"
export PYTHONPATH="$PWD/name_audit_v2:$PWD:$PWD/01_code/src" HF_HUB_CACHE="$HF_HOME/hub" TOKENIZERS_PARALLELISM=false PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR="$HOME/.cache/tmp"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
umask 077
dest="$PWD/name_audit_v2/work"
if [[ $1 = child ]]; then
 shift
 run=$1; shift
 exec 8>"$dest/gpu.lock"
 if [[ $1 = translation ]]; then
   echo "$(date -Iseconds) waiting for exclusive GPU"
   flock 8
   source name_audit_v2/mlx_runtime.sh
 else
   flock -n 8 || { echo 'GPU audit lock busy'; exit 2; }
 fi
 echo $$ > "$run/worker.pid"
 export RUN="$run"
 trap 'rc=$?; echo "$rc" > "$run/exit_code"; echo "$(date -Iseconds) exit $rc"' EXIT
 "$HOME/.cache/venvs/mpr-rel-bridge/bin/python" -Bu "name_audit_v2/$1.py" "${@:2}"
else
 run=$(mktemp -d "$dest/$(date +%Y%m%dT%H%M%S)_${1}_XXXX")
 nohup setsid bash name_audit_v2/start.sh child "$run" "$@" > "$run/console.log" 2>&1 </dev/null &
 echo "$run"
fi
