#!/usr/bin/env bash
set -eu
PYTHON=$HOME/.cache/venvs/mpr-rel-bridge/bin/python
export PYTHONPATH="$PWD/name_audit_v2/work/cuda_mlx:$PYTHONPATH"
# Locate only the dependencies of the active project interpreter.
LIBS=$("$PYTHON" - <<'PY'
from importlib.metadata import distribution
names=('nvidia-cudnn-cu13','nvidia-cuda-runtime','nvidia-nccl-cu13','nvidia-cublas','nvidia-cuda-nvrtc','nvidia-cufft','nvidia-nvjitlink')
print(':'.join(sorted(set(str(distribution(n).locate_file(f.parent)) for n in names for f in distribution(n).files if '.so.' in f.name))))
PY
)
export LD_LIBRARY_PATH="$LIBS:${LD_LIBRARY_PATH:-}"
export MLX_CUDA=1
