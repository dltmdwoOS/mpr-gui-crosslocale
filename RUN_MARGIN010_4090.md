# RTX 4090 · MPR-GUI 6×6 margin 0.10

## 1. 가상환경 설치 및 CUDA 확인

```bash
cd /workspace/mpr-gui-crosslocale
uv venv --python /venv/main/bin/python --seed .venv
.venv/bin/python -m pip install \
  -r 01_code/requirements-qwen3-4090.txt -e './01_code[models]'
.venv/bin/python -m pip check
source followup_rel_4lang/qwen3_4090_env.sh
"$PYTHON_BIN" -c 'import torch; assert torch.cuda.is_available(); print(torch.__version__, torch.cuda.get_device_name(0)); print(torch.ones(1, device="cuda"))'
.venv/bin/hf download Qwen/Qwen3-VL-8B-Instruct --revision "$QWEN3_REVISION"
```

## 2. ZIP 전송 완료 후 원본 체크섬으로 검증 및 압축 해제

```bash
cd /workspace/mpr-gui-crosslocale
export BUNDLE="$PWD/mpr_gui_6x6_margin010_eval"
sha256sum -c mpr_gui_6x6_margin010_eval.zip.sha256 &&
  unzip -n mpr_gui_6x6_margin010_eval.zip -d "$BUNDLE" &&
  test -s "$BUNDLE/evaluation/localized_questions.jsonl.gz" &&
  (cd "$BUNDLE" && sha256sum --quiet -c evaluation/image_checksums.sha256)
```

## 3. 실행 함수 정의 (새 tmux 셸에서도 실행)

```bash
cd /workspace/mpr-gui-crosslocale
source followup_rel_4lang/qwen3_4090_env.sh
export BUNDLE="$PWD/mpr_gui_6x6_margin010_eval"
export BATCH_SIZE=4
mkdir -p results/margin010
set -o pipefail

run_margin010() {
  local name="$1"
  shift
  "$PYTHON_BIN" -u -m mpr_crosslocale.inference.run_cross_locale \
    --localized-inputs "$BUNDLE/evaluation/localized_questions.jsonl.gz" \
    --repo-root "$BUNDLE" \
    --model-config 01_code/configs/models/qwen3_vl_8b_4090_channels_last.yaml \
    --batch-size "$BATCH_SIZE" --seed 42 --score-labels --resume \
    --output "results/margin010/${name}.jsonl" \
    --failures-out "results/margin010/${name}_failures.jsonl" \
    --missing-out "results/margin010/${name}_missing.jsonl" \
    --sample-manifest-out "results/margin010/${name}_plan.json" \
    "$@" 2>&1 | tee -a "results/margin010/${name}.log"
}
```

## 4. Dry-run 36개 확인 후 GPU smoke 36개 실행

```bash
run_margin010 dry_b4 --sample-size 1 --dry-run
```

```bash
run_margin010 smoke_b4 --sample-size 1
```

### 배치 4에서 GPU 메모리 부족이 확인된 경우

```bash
export BATCH_SIZE=3
run_margin010 smoke_b3 --sample-size 1
```

## 5. 통과한 배치로 편집판 전체 실행 (중단 후 같은 명령으로 재개)

```bash
run_margin010 "localized_b${BATCH_SIZE}"
```

### 같은 환경에서 원문 대조군을 다시 실행할 경우

```bash
run_margin010 "original_b${BATCH_SIZE}" --question-version original
```

## 6. 편집판 6×6 집계 및 원문과 짝지어 비교

```bash
"$PYTHON_BIN" -m mpr_crosslocale.analysis.summarize_cross_locale \
  --input "results/margin010/localized_b${BATCH_SIZE}.jsonl" \
  --json-out "results/margin010/localized_b${BATCH_SIZE}_summary.json" \
  --csv-out "results/margin010/localized_b${BATCH_SIZE}_summary.csv"
```

```bash
ORIGINAL="results/margin010/original_b${BATCH_SIZE}.jsonl"
if [ ! -f "$ORIGINAL" ]; then
  ORIGINAL=followup_rel_4lang/artifacts/qwen3_single4090_20261107/full_6x6.jsonl.gz
fi

"$PYTHON_BIN" - "$BUNDLE/evaluation/localized_questions.jsonl.gz" \
  "$ORIGINAL" "results/margin010/localized_b${BATCH_SIZE}.jsonl" <<'PY' |
import gzip
import json
import sys

def read_rows(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]

inputs = {row["pair_id"]: row for row in read_rows(sys.argv[1])}
original, localized = (
    {row["input_id"]: row for row in read_rows(path) if row["status"] == "success"}
    for path in sys.argv[2:]
)
assert len(inputs) == 79020
assert inputs.keys() == original.keys() == localized.keys(), "성공 ID가 입력 계획과 다릅니다"
assert all(
    original[key]["gold_label"] == localized[key]["gold_label"] == row["gold_answer"]
    for key, row in inputs.items()
), "정답 라벨이 일치하지 않습니다"

groups = {
    "all": list(inputs),
    "mismatch": [key for key, row in inputs.items() if row["source_language"] != row["gui_language"]],
    "edited": [key for key, row in inputs.items() if row["question"] != row["question_raw"]],
}
for name, keys in groups.items():
    scores = [(original[key]["correct"], localized[key]["correct"]) for key in keys]
    before = sum(a for a, _ in scores)
    after = sum(b for _, b in scores)
    print(f"{name}: n={len(keys)} original={before/len(keys):.2%} localized={after/len(keys):.2%} "
          f"delta={100*(after-before)/len(keys):+.2f} pp "
          f"wrong_to_right={sum(not a and b for a, b in scores)} "
          f"right_to_wrong={sum(a and not b for a, b in scores)}")
PY
  tee "results/margin010/localized_b${BATCH_SIZE}_paired.txt"
```
