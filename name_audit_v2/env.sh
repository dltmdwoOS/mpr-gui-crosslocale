# Source from the DEV repository root
export HOME="$(dirname "$PWD")" TZ=Asia/Seoul HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export XDG_CACHE_HOME="$HOME/.cache" HF_HOME="$HOME/.cache/huggingface" TORCH_HOME="$HOME/.cache/torch" PIP_CACHE_DIR="$HOME/.cache/pip"
export PYTHONPATH="$PWD/name_audit_v2:$PWD:$PWD/01_code/src" HF_HUB_CACHE="$HF_HOME/hub" TOKENIZERS_PARALLELISM=false PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR="$HOME/.cache/tmp"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
N=name_audit_v2
X=$N/work
P="$HOME/.cache/venvs/mpr-rel-bridge/bin/python"
umask 077
