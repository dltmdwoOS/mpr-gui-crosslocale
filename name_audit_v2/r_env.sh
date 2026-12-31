#!/usr/bin/env bash
# Per-user isolated R, required only for refitting the diagnostic models.
set -euo pipefail
source name_audit_v2/env.sh
export CONDA_PKGS_DIRS="$HOME/.cache/conda/pkgs" CONDA_ENVS_PATH="$HOME/.cache/conda/envs" CONDARC=/dev/null
export CONDA_REPODATA_THREADS=1 CONDA_FETCH_THREADS=1 CONDA_VERIFY_THREADS=1 CONDA_EXECUTE_THREADS=1
export MAMBA_DOWNLOAD_THREADS=1 MAMBA_EXTRACT_THREADS=1
args=(create -p "$HOME/.cache/conda/envs/mpr-audit-r44" --no-default-packages --override-channels -c conda-forge --solver libmamba -y r-base=4.4 r-lme4 r-emmeans r-broom.mixed r-dplyr r-readr r-tidyr r-geepack)
if [[ ${1:-} == --install ]]; then
 conda "${args[@]}"
else
 conda "${args[@]}" --dry-run --json
fi
