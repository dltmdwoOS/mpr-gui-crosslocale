# 본문 전용 정렬 · 실행 안내

PP-OCRv5 Mobile이 화면을 읽고, Gemma 3 12B가 질문 본문의 GUI 이름을 추출한다. LaBSE가 OCR 목록의 1위 후보를 고르면, 코드가 검증된 본문 위치에만 치환을 적용한다. 보기는 원문과 동일하다. 평가 VLM은 수정된 질문과 스크린샷으로 A–D 답을 생성한다. 전체 방법과 결과는 [최종 보고서](../reports/SELECTIVE_ALIGNMENT_FINAL_REPORT_KO.md)에 있다.

[기본 설정](../configs/stem_only_v1.json)에 Gemma 프롬프트와 JSON 형식 재시도 1회, OCR 언어별 가중치, LaBSE 풀링·정규화, 추론 환경을 기록했다. **최종 결과를 재현하려면 `--margin 0.10`을 지정한다.** 후보가 둘 이상일 때 LaBSE 1·2위 점수차가 0.10 미만이면 해당 이름을 그대로 둔다. 절대 유사도 하한은 없다. 원문 이름이 이미 화면 목록에 있거나 숫자·식별자가 바뀌거나 치환 위치가 겹쳐도 보류한다. 본문 추출과 화면 인식은 독립적으로 수행한다. 평가의 text dependency는 결과 분석용 주석이다.

## 실행

저장소 루트에서 실행한다. `.venv`와 `.venv-ocr-gpu`는 설정의 `packages.inference`와 `packages.ocr`에 맞춘 Linux CUDA 환경이다. OCR에는 기존 [Paddle CUDA 요구사항](../requirements-ocr-gpu.txt)과 CUDA 13용 Paddle 3.3.0을 사용한다. Gemma와 Qwen은 분리된 프로세스에서 순차 실행한다. 저장소 이력에서 설정에 고정된 solver commit을 읽을 수 있어야 한다.

```bash
PYTHONPATH=01_code/src .venv/bin/python -u -m followup_rel_4lang.method_dev.stem_only.pipeline --input path/to/mcq.jsonl --data-root "$PWD" --margin 0.10 --out followup_rel_4lang/method_dev/artifacts/stem_only_run
```

입력은 JSONL 또는 JSONL.gz다. `source_language`와 `gui_language`에는 `en`, `fr`, `ja`, `ru`, `th`, `zh`를 쓴다. 화면 경로는 `--data-root` 아래에 둔다. `image_sha256`은 선택 필드이며 지정하면 실제 파일과 대조한다. 정확도를 계산할 때만 `gold_answer`를 제공한다.

```json
{"pair_id":"example-en-ja","source_language":"en","gui_language":"ja","image_path":"assets/example.png","question_stem":"Which tab is next to “Settings”?","options":{"A":"The blue tab","B":"The red tab","C":"The left tab","D":"The right tab"},"gold_answer":"A"}
```

기본 캐시는 `/home/jovyan/seungjae/.cache`다. 다른 개인 캐시나 OCR Python 경로는 `--cache`와 `--ocr-python`으로 지정한다. 가중치가 빠져 있을 때는 `--download`를 붙이면 필요한 모델 파일을 같은 캐시에 채운다. 이미 있는 파일은 재사용한다. Gemma 신규 다운로드에는 해당 체크포인트에 접근할 수 있는 Hugging Face 계정이 필요하다.

### MPR-GUI 6×6 질문 세트 생성

공식 QA와 스크린샷을 각각 `qas/`와 `images/`에 둔 release 경로를 넘긴다. 기존 6×6 평가와 같은 단일 화면 범위인 `wf`, `wi`, `au`, `ap`, `ael`, `rel`을 사용한다. 언어가 일치하는 조합과 편집 가능한 이름이 없는 질문은 원문을 보존한다. LaBSE 1·2위 점수차가 0.10 미만인 이름은 원문으로 남긴다. 보기 문자열과 순서는 유지한다.

```bash
PYTHONPATH=01_code/src .venv/bin/python -u -m followup_rel_4lang.method_dev.stem_only.pipeline --release-root 01_code/data/raw/mpr_gui_bench --edit-only --margin 0.10 --out followup_rel_4lang/method_dev/artifacts/mpr_gui_6x6_margin010_v1
```

`--plan`을 붙이면 화면 경로·해시를 검사하고 처리할 쌍, 고유 화면과 본문 수를 출력한다. `--edit-only`는 풀이 모델을 로드하지 않는다. `localized_questions.jsonl.gz`는 원래 입력 ID, 화면 경로와 해시, 원문 본문과 수정 본문, 보기, 편집·보류 기록을 담는다. `question`은 원래 질문 형식에서 본문에만 치환을 반영한 최종 입력이다.

## RTX 4090에서 생성된 6×6 질문 평가

평가 ZIP에는 스크린샷과 원문·편집문을 함께 넣는다. 경로는 ZIP 루트 기준이다. 생성 서버에서 아래 명령으로 편집 결과를 검증하고 ZIP을 만들 수 있다.

```bash
PYTHONPATH=01_code/src .venv/bin/python -m followup_rel_4lang.method_dev.stem_only.package_eval --run followup_rel_4lang/method_dev/artifacts/mpr_gui_6x6_margin010_v1 --release-root 01_code/data/raw/mpr_gui_bench --zip mpr_gui_6x6_margin010_eval.zip
```

4090 서버에서는 ZIP과 `.zip.sha256` 파일을 같은 디렉토리에 두고 `sha256sum -c mpr_gui_6x6_margin010_eval.zip.sha256`으로 전송을 확인한다. ZIP을 푼 디렉토리의 절대 경로를 `BUNDLE`에 지정한다. 평가 환경은 저장소의 `01_code` 설치 안내와 CUDA 지원 PyTorch를 사용한다. 화면과 질문은 ZIP에서 읽으므로 이 단계에는 풀이 VLM의 가중치만 필요하다.

```bash
PYTHONPATH=01_code/src .venv/bin/python -m mpr_crosslocale.inference.run_cross_locale --localized-inputs "$BUNDLE/evaluation/localized_questions.jsonl.gz" --repo-root "$BUNDLE" --model-config 01_code/configs/models/qwen3_vl_8b_4090_channels_last.yaml --batch-size 4 --seed 42 --score-labels --resume --output results/mpr_gui_margin010_qwen3vl8b.jsonl --failures-out results/mpr_gui_margin010_qwen3vl8b_failures.jsonl
```

`--sample-size 1 --dry-run`과 별도 출력 파일로 36개 프롬프트를 먼저 검사할 수 있다. 원문 대조군은 `--question-version original`과 별도 출력·실패 경로를 사용한다. 원문과 편집문은 같은 입력 ID와 화면·정답을 공유한다. `--mismatch-only`로 언어가 다른 쌍만 선택할 수 있다.

### InternVL3.5-4B REL 전체 평가

```bash
bash 01_code/scripts/run_internvl35_4b_rel.sh "$BUNDLE"
```

고정 BF16 revision을 개인 HF 캐시에 받거나 재사용한다. 실제 GPU batch 4를 한 번 확인한 뒤 REL 전체 13,176쌍을 푼다. `original`을 두 번째 인자로 주면 원문 대조군을 별도 경로에 저장한다. 기본 출력 아래의 `smoke.jsonl`, `predictions.jsonl`, `summary.json`, `summary.csv`와 `run.log`에서 검증과 본 실행을 확인할 수 있다. 같은 명령으로 성공한 예측부터 재개한다.

### InternVL2.5-8B REL 전체 평가

```bash
bash 01_code/scripts/run_internvl_rel.sh 25_8b "$BUNDLE"
```

같은 REL 입력을 기존 held-out 평가의 고정 BF16 revision과 이미지 설정으로 batch 4에서 푼다. 과거 batch 1 설정은 `25_8b_b1`로 선택한다. 사전 확인은 4문항의 출력과 A–D 점수를 검사한다. `original`을 번들 경로 뒤에 주면 원문 대조군을 별도로 실행한다.

### Qwen3-VL-4B와 InternVL3.5-8B의 REL 평가

```bash
bash 01_code/scripts/run_rel_solver.sh small_pair "$BUNDLE"
```

Qwen3-VL-4B, InternVL3.5-8B 순으로 실행한다. 각 모델에서 batch 4로 네 문항을 확인한 다음 동일한 REL 13,176쌍의 원문과 본문 편집문을 평가한다. 모델별로 이전 held-out에서 사용한 BF16 revision과 이미지 처리 설정을 사용한다. 두 조건은 같은 입력 ID 순서, 이미지, 정답, 프롬프트 양식, 디코딩 설정을 사용한다.

기본 출력 경로는 `followup_rel_4lang/method_dev/artifacts/qwen3_vl_4b_rel_b4`와 `followup_rel_4lang/method_dev/artifacts/internvl35_8b_rel_b4`다. 각 경로의 `run.log`에서 진행 상황을 확인할 수 있다. 원문과 본문 편집문 예측은 `original/`과 `localized/`에 저장된다. 두 실행이 끝나면 `paired_summary.json`에 생성 답변과 A–D 후보 점수 기준의 정확도 차이를 각각 기록한다. 같은 명령으로 재개하면 완료된 결과를 사용하고 일부만 저장된 배치는 원래 순서로 처리한다. 고정 체크포인트가 개인 HF 캐시에 없으면 필요한 용량을 확인하고 내려받는다.

### Qwen3-VL-4B의 최종 PDF held-out 재평가

```bash
bash 01_code/scripts/run_rel_solver.sh qwen3_vl_4b "$BUNDLE" heldout
```

기존 PDF의 208문항·6,200쌍과 보관된 O·T 문장을 검증한 뒤 현재 본문 편집문을 합친다. Qwen3-VL-8B의 batch 4와 BF16, SDPA, channels-last 이미지 패치 설정, 이미지 크기 범위, 영어 시스템 프롬프트, greedy 최대 2토큰을 따른다. 4B는 기존 4B 평가의 고정 revision을 사용한다. 보관된 pair 순서를 유지하며 각 조건에서 같은 네 pair를 한 배치로 처리한다.

한 배치로 GPU smoke를 수행한 뒤 O, T, 현재 편집문 순으로 평가한다. 기본 결과 디렉토리는 `followup_rel_4lang/method_dev/artifacts/qwen3_vl_4b_heldout_b4`다. `heldout_plan.json`에서 입력과 설정을 확인할 수 있고, `heldout_summary.json`은 전체와 텍스트 의존성별 생성 답변 정확도, 문항 단위 부트스트랩 95% 구간, A–D 후보 점수 기반 결과를 기록한다.

### REL 0.10 편집판 평가 재현

고정 평가 번들 경로를 `BUNDLE`에 지정하고, 아래 명령 중 한 줄씩 실행한다. 각 실행은 해당 모델의 고정 revision을 개인 HF Hub 캐시에서 확인한다. 빠진 가중치를 받기 전에 남은 디스크 공간을 검사하고, 4쌍의 GPU smoke가 통과하면 평가를 시작한다.

```bash
bash 01_code/scripts/run_rel_solver.sh qwen3_vl_4b "$BUNDLE" remaining
bash 01_code/scripts/run_rel_solver.sh 35_8b "$BUNDLE" frozen
bash 01_code/scripts/run_rel_solver.sh uitars "$BUNDLE" frozen
bash 01_code/scripts/run_rel_solver.sh minicpm "$BUNDLE" frozen
```

Qwen3-VL-4B는 기존 held-out 6,200쌍의 입력과 예측 계약을 검증하고 6,976쌍만 새로 풀어 전체 13,176쌍 예측을 저장한다. 기존 held-out 결과가 다른 경로에 있으면 `MPR_REL_QWEN4_HELDOUT`으로 지정한다. 나머지 모델은 REL 편집판 13,176쌍을 평가한다. Qwen3-VL-4B, InternVL3.5-8B, UI-TARS는 batch 4를 쓴다. MiniCPM은 기존 REL의 batch 1과 고정 체크포인트의 native image processing 및 thinking-off를 쓴다.

결과는 각각 `qwen3_vl_4b_rel_b4_completed`, `internvl35_8b_rel_b4_localized`, `uitars_15_7b_rel_b4_localized`, `minicpm_v45_rel_b1_localized`에 저장된다. 모델별 `run.log`, `predictions.jsonl`, `summary.json`을 확인한다. Qwen3-VL-4B의 신규 예측과 실행 계약은 하위 `remaining/`에도 보관한다. 같은 명령으로 재개할 수 있고, 모델 가중치는 캐시에 남으므로 결과를 확인한 후 필요한 경우 수동으로 삭제한다.

InternVL3.5-8B부터 세 모델을 연속 실행할 때는 `frozen_chain`을 사용한다. 각 모델의 고정 입력 13,176쌍과 결과 요약을 검증한 뒤 해당 revision만 담긴 모델 캐시 디렉토리를 지운다. 실패하면 다음 모델 시작 전에 멈춘다. 같은 명령으로 재개하면 완료된 모델의 결과를 확인하고 건너뛴다. 미완료 모델을 시작하기 전에 CUDA device 0에 32 GiB 이상의 빈 VRAM이 있는지 확인한다. 이후 가중치 다운로드의 디스크 검사와 GPU smoke가 각각 수행된다.

PDF 입력은 고정 Git 커밋 `e312f66fd906d40cb456f36c24887cb3caa161d9`에서 읽는다. 해당 커밋이 없는 경우 `git fetch origin results-6lang-method-heldout-20261128`로 가져온다. 다른 서버에서는 `MPR_CACHE_ROOT`와 `PYTHON_BIN`으로 개인 캐시와 Python을 지정할 수 있다. [REL 및 held-out 통합 실험 기록](../../artifacts/mpr_gui_rel_margin010_20261201/README_KO.md)

## 결과와 재개

- `results.jsonl`에는 원문 본문, 수정된 본문, 원문 보기, 치환과 보류 내역, 실제 응답을 기록한다.
- `summary.json`은 입력 수, 편집 수, 응답 파싱 수, 라벨이 제공된 쌍의 정확도를 집계한다.
- `journal.sqlite`에는 화면·원문별 중간 결과와 solver 배치를 보존한다. 같은 명령을 다시 실행하면 완료한 화면 인식, 이름 추출과 풀이를 재사용한다.
- `manifest.json`의 입력·코드·설정 해시로 재개를 검사한다. 입력이나 코드가 바뀌면 새 출력 폴더를 사용한다. 실행 단계는 `run.log`에서 확인한다.
