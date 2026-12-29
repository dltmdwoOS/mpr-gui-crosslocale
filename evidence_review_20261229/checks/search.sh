set -eu
export TZ=Asia/Seoul
date -Is
pwd
git worktree list
git rev-parse --is-shallow-repository
git branch -a --format='%(refname:short) %(objectname)'
for p in 01_code/results/analysis followup_rel_4lang/artifacts/qwen3_single4090_20261107 followup_rel_4lang/rstem_ropts_inputs annotation/rel_text_dependency/outputs followup_20261115_20261128/analysis_6x6_rest_20261122 followup_20261115_20261128/model_results_20261116; do
 echo "$p"
 git log --all --format='%H' -- "$p"
done
echo "Objects across refs"
git rev-list --objects --all | rg -i '(internvl35([_-]8b)?|internvl3[._]5|qwen3(_vl_8b)?|6x6).*(full_6x6|/rel_full/(results|predictions)|/full_rel/(results|predictions)|rq1_adjusted|rel_textdep_probability|_glmm.csv|6x6[._].*zip)|rel_annotations.*csv|02-mpr|server_archive.*\.(zst|tar|zip)' || true
echo "Other working files"
rg --files --hidden --no-ignore -g '!.git' -g '!**/site-packages/**' -g '!**/.cache/**' . ../mpr-reproduction | rg -i 'full_6x6|rq1_adjusted_concordance|rel_textdep_probability_did|rel_annotations.*csv|[.]rds$|internvl35.*/(full_rel|rel_full)/|02-mpr|server_archive.*\.(zst|tar|zip)' || true
date -Is
