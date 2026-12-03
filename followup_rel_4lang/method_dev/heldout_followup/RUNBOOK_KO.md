# 6언어 GUI 정렬 · 개발 실험 실행 기록

여기에는 최종 방법을 정하기 전에 수행한 실험의 실행 조건을 보존한다.
동결 방법과 본평가를 재현할 때는 [최종 보고서](../reports/SELECTIVE_ALIGNMENT_FINAL_REPORT_KO.md)와 [실행 안내](../stem_only/README_KO.md)를 사용한다.

P1 보정 사례, P2 편집 입력, B200 기능점검은 [P1·P2 검토 자료](P1_P2_REVIEW_KO.md)에서 확인할 수 있다.

## Text-dependent 개발 세트에서 OCR·임베딩 비교

6언어 개발 158문항·4,740쌍과 화면 948개를 고정한다. 전체가 text-dependent이며 라우팅을 적용하지 않는다. OCR에는 화면 이미지만 전달한다. 임베딩 비교에서는 기존 PP-OCRv5 목록과 `R_stem`의 원문 참조 범위를 고정한다. 후보 목록과 참조를 그대로 유지하고 인코더만 바꾼다.

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && source followup_rel_4lang/method_dev/scripts/personal_cache_env.sh && PYTHONPATH=01_code/src .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.component_experiments --run
```

이 명령으로 PP-OCRv5, 6언어 EasyOCR, PP-OCRv6·v5 조합을 비교하고 이어서 LaBSE, multilingual-e5-base, BGE-M3를 평가한다. 임베딩은 PP-OCRv5와 OCR 포함률 우승 조건에서 비교한다. OCR 동률은 기존 PP-OCRv5, 임베딩 동률은 LaBSE를 우선한다. PP-OCRv6 전용 환경은 개인 캐시의 `venvs/mpr-ocr-v6`이고, 이전 Paddle 3.3.0을 재사용한다. Hugging Face 가중치의 쓰기 위치는 개인 `huggingface/hub`로 통일했다. EasyOCR 자체 배포 가중치는 기존 EasyOCR 전용 캐시를 쓴다. 같은 명령의 `--plan`은 다운로드 없이 입력과 저장공간을 점검한다. 결과와 로그는 `text_dependent_components_v1/{COMPLETE.json,run.log}`에 저장된다.

아래 두 명령은 개별 비교를 실행할 때 쓴다.

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 MKL_NUM_THREADS=3 PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.component_benchmark ocr
cd /home/jovyan/seungjae/mpr-gui-crosslocale && OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 MKL_NUM_THREADS=3 PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.component_benchmark embedding --download
```

첫째 명령은 PP-OCRv5와 저장된 4언어 EasyOCR 출력의 원문 일치, 정규화 일치, 부분 포함 및 누락을 집계한다. 둘째 명령은 LaBSE, multilingual-e5-base, BGE-M3 dense를 같은 후보에서 평가한다. 기존 임베딩을 재사용하며, 없는 모델은 고정 revision의 필요한 가중치만 개인 캐시에 내려받는다. 상위 1개에 목표가 든 비율은 OCR에 목표가 있는 경우와 전체에서의 비율을 모두 계산한다. 보고서는 `artifacts/text_dependent_components_v1`에 기록한다.

추가 OCR 인벤토리는 `component_ocr easyocr --download` 또는 `component_ocr ppocrv6 --download`로 산출한다. 같은 명령에 `--plan`을 붙이면 새 OCR 대상 수를 확인한다. EasyOCR은 기존 `.venv`를 사용하고 보관 4언어를 재사용해 프랑스어·일본어 화면 316개만 읽는다. PP-OCRv6은 PP-OCRv6을 지원하는 PaddleOCR가 설치된 개인 Python 환경에서 실행한다. 영어·프랑스어·일본어·중국어 632개만 새로 읽고 러시아어·태국어는 기존 PP-OCRv5를 사용한다. 두 출력은 각각 `text_dependent_components_v1/{easyocr,ppocrv6}/inventories.jsonl.gz`에 저장된다. `component_benchmark ocr --inventory NAME=PATH`로 공통 이미지에서 비교하고, `component_benchmark embedding --inventory NAME=PATH --use-inventory NAME`으로 선택한 OCR에서 재검증할 수 있다.

## 본문·보기 통합 추출의 zero-shot / one-shot 비교

Text-dependent 개발 집합에서 의미 문항 24개를 고정한다. 모든 보기에 이름이 있는 문항, 이름 없는 보기가 있는 문항, 문장에 포함된 비인용 이름이나 다중 이름이 있는 문항을 8개씩 뽑았다. 세 분류의 후보에서 고정 문자열 `options-shot-v1`을 포함한 SHA-256 순서로 선택했다. 분류별 앱 중복을 피했고 전체에서 앱당 최대 2개를 넣었다. 문항마다 원문 6언어를 모두 사용해 비교 입력은 144개다. 표본은 주요 보기 유형을 비교하기 위해 균형을 맞췄다.

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && source followup_rel_4lang/method_dev/scripts/personal_cache_env.sh && PYTHONPATH=01_code/src .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.option_extraction --run
```

동일 Gemma 3 12B BF16에서 기존 본문 전용 128토큰, 통합 zero-shot 256토큰, 통합 one-shot 256토큰을 순서대로 비교한다. 두 통합 조건의 유일한 프롬프트 차이는 가상 예시 하나다. 두 조건 모두 응답 전체를 감싼 단일 Markdown 코드 블록을 허용하고 제거 건수와 원본 응답을 보존한다. 본문 대조는 기존 파서를 사용한다. 기존 Hub 캐시를 사용한다. 생성을 제외한 입력 검증은 `--plan`으로, 실제 문항 하나의 세 조건 점검은 `--smoke`로 수행한다. 독립적인 추출 단계 비교이며 PP-OCRv5 Mobile·LaBSE 치환과 solver 평가는 후속 단계다.

`artifacts/option_extraction_v1/manifest.json`에 문항 ID, 언어, 프롬프트와 입력 해시를 보존한다. `summary.json`에는 본문과 보기의 정확 위치 정밀도·재현율, 보기 유형별 재현율, 이름 없는 보기의 오탐률, JSON 실패와 입력·출력 토큰을 기록한다. Zero-shot과 one-shot의 재현율 차이는 같은 의미 문항을 묶는 paired bootstrap으로 집계한다. 원본 응답과 매핑은 `predictions.jsonl.gz`, 진행 로그는 `run.log`에 저장된다. 중단 후 같은 명령으로 다시 실행하면 저장된 모델 호출을 재사용한다.

### One-shot 프롬프트 정제 비교

같은 144개 원문 입력에서 정제한 one-shot만 생성한다. 기존 본문 전용과 기존 one-shot 결과는 표본·모델·프롬프트·파서 계약을 확인해 재사용한다. 새 지시에서는 이름이 담긴 따옴표 내부만 복사하고, 전체가 시각적 묘사인 보기에는 빈 배열을 반환하도록 명시한다. 예시에는 다중 인용 이름과 문장에 포함된 비인용 이름도 넣었다. 결과는 이미 본 개발 표본에서의 개선 정도를 보여준다.

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && source followup_rel_4lang/method_dev/scripts/personal_cache_env.sh && PYTHONPATH=01_code/src .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.option_extraction --refine-one-shot --run
```

결과와 진행 로그는 `artifacts/option_extraction_refined_v1`에 저장한다. `--plan`은 이전 결과와 입력 해시를 검증한다.

### Qwen3-VL-8B의 본문·보기 정렬과 본문 정렬 비교

위 24문항의 30개 불일치 방향을 모두 사용한다. 각 조건은 같은 720쌍·144개 화면으로 구성한다. 첫째 조건은 저장된 정제 one-shot의 본문·보기 추출을 사용한다. 둘째는 기존 본문 전용 프롬프트의 추출과 원문 보기 A–D를 사용한다. 두 조건은 보관 PP-OCRv5 Mobile 목록과 LaBSE 1위 후보를 쓴다. 점수 하한과 1·2위 점수차 보류를 사용하지 않는다. 원문과 동일한 후보 유지, 숫자·식별자·위치·중복 보기 검사는 적용한다. 새로 겹치는 보기가 생기면 그 쌍의 보기 편집을 취소한다.

`--prepare`는 보관된 편집 결과를 검증해 두 조건의 입력을 조립한다. `--solve`는 이전 LaBSE 평가의 Qwen3-VL-8B-Instruct `0c351dd` 설정과 풀이 코드를 불러와 두 조건을 평가한다. BF16·SDPA, 배치 4, 라벨 전용 응답을 사용한다. 같은 쌍에서 두 조건의 화면과 문항 문자열이 같으면 한 번만 풀이한다. `--download`는 누락된 모델 파일을 개인 Hub 캐시에 받는다.

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && source followup_rel_4lang/method_dev/scripts/personal_cache_env.sh && PYTHONPATH=01_code/src .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.query_options_study --solve --download
```

`artifacts/query_options_qwen3_8b_top1_v1`에 선택한 두 조건의 `solver_queue.json`, `prepared.json`, 풀이 후 `solver/result.json`을 저장한다. `artifacts/query_options_qwen25_top1_v1`에는 문항별 치환 근거와 본문 전용 one-shot 입력을 보존한다. 해당 프롬프트의 입력을 준비할 때는 `--prepare --one-shot`을 사용한다. 이전 점수차 0.10 입력은 `artifacts/query_options_qwen25_v1`에 보존한다.

본문 전용 two-shot은 같은 개발 표본에서 인용된 이름 2개를 추출하는 예시와 참조가 없어 빈 배열을 반환하는 예시를 사용한다. 명령에 `--prepare --two-shot`을 지정하면 해당 프롬프트의 추출을 생성하고 동일한 Top-1 규칙으로 `R_stem` 일치율을 집계한다. 저장 위치는 `artifacts/query_options_qwen25_top1_two_shot_v1`이다.

## Gemma 추출과 임베딩 검색의 R_stem 비교

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.embedding_study --run
```

36문항에서 검증한 Gemma 추출 프롬프트와 128토큰 상한을 그대로 사용한다. 입력은 원문 언어와 질문 본문이다. JSON 이름 배열을 코드로 원문 위치에 연결하고, 두 인코더는 화면별 OCR 문자열을 검색한다. 자동 치환은 원문 위치, OCR 목록, 숫자와 식별자, 편집 겹침 검사를 통과해야 한다. 보기 A–D는 모든 조건에서 원문과 같다.

이전 60문항·1,790쌍의 보정 세트에서 LaBSE와 multilingual-e5-base를 비교한다. 의미 문항 단위 5-fold 평가와 전체 보정 적합에서 각각 적용 정밀도 90% 이상 및 적용 30건 이상을 요구한다. 통과 모델 중 교차 검증 재현율이 높은 쪽을 선택한다. LaBSE가 1%p 이내면 LaBSE를 사용한다. 두 모델이 모두 미달하면 O, R_stem, F_stem을 평가하고 자동 조건의 본평가는 생략한다.

본평가는 두 이전 패널에서 제외된 112문항·3,345쌍으로 고정한다. 보관된 R 본문이 원문에 참조 치환만 적용한 결과와 같은지 확인하고 R_stem을 만든다. F_stem은 보관된 F 본문과 원래 보기를 조합한다. 동일한 Qwen3-VL-8B 실행에서 모든 조건을 풀고 같은 쌍의 동일 입력은 한 번만 풀이한다. 주 비교는 A−R_stem이며, 의미 문항 단위 10,000회 bootstrap으로 95% CI를 계산한다.

같은 명령으로 중단된 실험을 이어갈 수 있다. 기존 개인 캐시가 있으면 가중치를 재사용하고, 필요한 모델만 고정 revision으로 단계별로 내려받는다. 실행 로그, 보정 기준, 편집 진단, 완료 결과는 다음 경로에 저장된다.

```text
followup_rel_4lang/method_dev/artifacts/rstem_embedding_v1/run.log
followup_rel_4lang/method_dev/artifacts/rstem_embedding_v1/calibration.json
followup_rel_4lang/method_dev/artifacts/rstem_embedding_v1/editor_diagnostics.json
followup_rel_4lang/method_dev/artifacts/rstem_embedding_v1/COMPLETE.json
```

같은 명령의 `--plan`은 다운로드와 추론 없이 전체 패널과 입력 대조를 확인한다. `--mock`은 별도 출력 경로의 소규모 CPU 테스트다.

### LaBSE, Gemma D, 보류 시 Gemma의 solver 비교

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.labse_solver_study --run
```

동일한 112문항·3,345쌍에서 `LaBSE`는 1·2위 점수차 0.1과 기존 안전 검사를 유지한다. `Gemma_D`는 저장된 본문을 쓴다. `Hybrid`는 LaBSE가 후보 점수차 때문에 보류한 원문 위치에만 같은 질문의 저장된 Gemma D 선택을 적용한다. 나머지 위치는 LaBSE 결과를 유지한다. 두 방법을 독립적으로 평가하는 데 필요한 새 편집 호출은 없고, 보고서의 Gemma 호출 수와 시간은 실제 사용할 경우의 기록 기반 비용이다.

같은 Qwen3-VL-8B 실행 계약의 기존 `O`, `R_stem`, `F_stem` 예측은 정확히 같은 질문·이미지 입력에서 재사용한다. 새 조건끼리 같은 입력도 한 번만 푼다. `artifacts/labse_solver_study_v1/COMPLETE.json`에서 전체 및 Gemma를 호출할 쌍의 paired 효과를 확인한다. 로그는 같은 폴더의 `run.log`에 기록한다. `--plan`은 예상 신규 풀이 수와 편집 집계를 저장하고, `--mock`은 별도 경로에 CPU 모의 풀이를 실행한다.

### 단계별 진단과 후보 선택 실험

`stem_stage_audit`는 기존 출력으로 각 참조 구간의 추출, OCR 내 목표 이름 유무, 후보 선택, 실제 반영을 대조한다. 36문항에서는 Qwen strict/P1-S, Qwen D와 JSON 형식을 보정한 Gemma D를 비교한다. 112문항에서는 Qwen strict/P1-S와 Gemma 추출에 LaBSE/E5를 붙인 결과를 대조한다. LaBSE 점수 하한만 제거한 진단도 포함한다. `stage_counts.json`은 집계, `spans.jsonl.gz`는 원문 구간별 실패 이유다. GPU 없이 실행하며 새 `--out` 경로가 필요하다.

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.stem_match_study --run
```

별도 60문항·1,790쌍에서 저장된 Gemma 추출을 사용한다. 같은 Gemma가 조건에 따라 전체 OCR 또는 LaBSE 상위 10개 후보를 보고 원문 이름마다 OCR ID 또는 `null`을 돌려준다. 코드는 후보 집합, 숫자·식별자, 원문 구간과 겹침을 확인한 후 질문 본문을 조립한다. 저장된 P1-S와 점수 하한을 제거하고 1·2위 점수차 0.1만 유지한 LaBSE도 같은 표본의 대조로 포함한다. 주 지표는 R_stem이 실제 바뀌어야 하는 쌍에서 본문 전체가 R_stem과 정확히 같은 비율이다. R_stem이 그대로인 질문을 잘못 바꾼 건수도 `result.json`에 기록된다. 문항 풀이를 호출하지 않는다. `--plan`과 `--mock`은 GPU 없이 실행할 수 있다.

## P1 이후 순차 재설계 실험

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && nohup env PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.redesign --run >> followup_rel_4lang/method_dev/artifacts/redesign_overnight_v1.log 2>&1 < /dev/null &
```

기존 Qwen3-VL-8B P1 풀이를 대조로 읽는다. 기존 P1/P2 작업이 실행 중이면 작업 잠금이 풀린 뒤 시작한다. 이전 단계가 완료되어야 다음 단계로 넘어간다. 같은 명령으로 재개하면 완료된 편집 파일, 개별 편집 호출 캐시와 풀이 SQLite를 재사용한다. 완료 표시는 `artifacts/redesign_overnight_v1/COMPLETE.json`이다.

| 단계 | 고정 문항 | 비교와 산출물 |
| --- | --- | --- |
| 1 | held-out에서 선택한 60문항·1,790쌍 | P1 S, 단순 D-S, 단순 J-S를 편집 단계에서 비교. `1_editor.json` |
| 2 | 1단계와 동일한 60문항·1,790쌍 | Qwen3-VL-8B에서 O, P1 S, D-S, J-S의 paired 정확도. `screen_solve/result.json`, `2_decision.json` |
| 3 | 1·2단계와 의미 문항이 겹치지 않는 36문항·1,065쌍 | 2단계에서 고른 방식의 Qwen/Gemma 본문과, Qwen이 별도로 생성한 동일 선택지 참조 편집을 교차 조립. O와 P1 S도 포함. `3_editor.json`, `extension_solve/result.json` |

1·2단계는 단일 참조 24문항, 다중 참조 24문항, 본문 참조 없음 12문항이다. 3단계는 차례로 12, 18, 6문항이다. 다중 범주는 한 언어 이상에서 참조 이름이 두 개 이상인 문항으로 정의한다. 각 문항의 모든 가용 불일치 언어 방향을 유지하고, OCR 포함률을 기준으로 나누어 뽑으며 반복 문자열 문항을 두 집합에 배분한다. 선별에 새 모델 예측이나 정오답을 쓰지 않는다. `manifest.json`에 확정 목록과 코드 체크섬을 저장한다. 두 집합은 이미 관찰한 원래 held-out의 후속 평가이며 추정치는 구성한 패널에 해당한다.

`prompts.json`에 실험에서 사용한 지시를 기록한다. D의 첫 호출은 본문에서 원문 이름 배열을 반환한다. D의 후속 호출과 J는 동일한 `stem_edits` 형식으로 원문 이름과 정확한 OCR 문자열을 짝짓는다. J는 이 두 작업을 한 응답에서 수행한다. 보기 편집은 같은 방식으로 보기 안의 명시적 GUI 이름만 수정하며 나머지 보기 문장을 보존한다. 코드가 유일한 원문 위치 또는 유일하게 인용된 이름을 찾고, 모호한 범위, 숫자 변경, 겹치는 편집 및 OCR 목록에 없는 치환을 건너뛴다. 새 중복 보기는 보기 묶음을 원문으로 복원한다. JSON 최상위 구조 오류만 한 번 다시 요청한다. P1과 새 D의 대비에는 프롬프트와 검증 변경이 함께 들어간다. D와 J의 대비에는 첫 추출 시점에 볼 수 있는 정보와 호출 구조가 함께 바뀐다.

J는 D 대비 정확도 차이 점추정이 −1%p 이상, 95% paired bootstrap 하한이 −2%p 이상, 편집 계산시간이 D의 85% 이하이며, 참조 매핑과 불일치한 적용 치환이 쌍당 0.02건을 초과해 늘지 않을 때만 3단계로 보낸다. 그 밖에는 D로 계속한다. 이 기준은 다음 후보를 고르는 규칙이며 실용 개선은 각 후보와 O의 직접 비교로 판단한다. 두 모델의 편집 단계는 동일한 지시·검증기를 사용한다. Gemma와 Qwen의 내부 시간 기록 범위가 다르므로 3단계 처리비용은 각 단계의 실행 시간도 함께 참고한다.

최대 신규 풀이는 2단계 3,580행, 3단계 4,260행이다. 실제 풀이는 O/P1 S와 텍스트가 같은 입력을 재사용하고 신규 조건끼리 중복된 입력도 제거하므로 더 적을 수 있다. 기존 속도로 잡은 목표는 약 7시간이며, Gemma 실측 속도, 모델 다운로드, 기존 P1/P2 대기에 따라 달라진다. 부족한 가중치는 개인 표준 Hub 캐시에 단계별로 내려받아 이후 실행에서 재사용한다. [Gemma 라이선스](https://huggingface.co/google/gemma-3-12b-it)에 동의한 Hugging Face 로그인 또는 기존 인증 환경이 필요하다.

GPU 없이 표본을 확인할 때는 같은 Python 모듈에 `--plan`을 사용한다. CPU 모의 실행은 `--mock --out followup_rel_4lang/method_dev/artifacts/redesign_mock`처럼 실험 출력과 다른 경로를 사용한다.

### Gemma JSON 형식 보정 후 풀이

3단계 확장 표본의 저장 응답만 재생한다. 두 편집기의 응답 전체가 Markdown 코드 블록 하나이면 바깥 펜스만 제거하고 기존 JSON, 원문 위치, OCR, 숫자, 충돌 검사를 적용한다. 이름 추출, Qwen 본문, Qwen 보기의 결과가 원래 조건과 같은지 검증한다. Gemma 가중치나 새 편집 호출 없이 보정 본문과 새 풀이 큐를 만들 수 있다.

```bash
PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.redesign_replay --prepare
```

같은 명령의 `--run`은 원래 순차 실험의 잠금을 기다린 뒤, 원래 풀이 설정과 입력이 일치하는 예측을 재사용해 남은 행을 푼다. 원래 3단계가 정상 완료되면 1,494행을 재사용하고 **새 입력 453행**만 풀이한다. 완료 결과는 `artifacts/redesign_gemma_replay_v1/extension_solve/result.json`에 남긴다. `O_opt`는 원문 본문과 Qwen 보기 편집을 합친 조건이며 기존 실행의 `G_opt`와 입력이 같다. 보정 후 `G_opt`는 보정된 Gemma 본문과 동일한 Qwen 보기를 사용한다.

### 동일한 Gemma D를 held-out 전체에 적용

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -u -m followup_rel_4lang.method_dev.heldout_followup.gemma_d_heldout --run
```

기존 36문항의 Gemma 모델과 지시, JSON 펜스 처리, 위치 검증을 유지한다. 추출 1,245건과 검증한 기존 편집 1,065쌍을 재사용한다. 이름이 없는 455쌍은 원문을 유지하므로 새 매칭 호출 대상은 4,680쌍이다. 진행 중인 풀이가 잠금을 해제하면 112문항 패널의 새 편집부터 시작한다. 현재 캐시에 있는 고정 Gemma revision을 사용한다. Solver를 호출하지 않는다.

`artifacts/gemma_d_heldout_v1/progress.json`에는 처리한 쌍 수와 같은 쌍의 보관 S, P1-S, Gemma D 일치율 집계가 기록된다. `COMPLETE.json`은 6,200쌍 전체와 새로 편집한 패널을 함께 보고한다. `run.log`는 실행 기록이다. 중단된 실행은 같은 명령으로 이어간다. `--plan`은 입력과 재사용을 점검하고, `--mock`은 별도 출력에 작은 CPU 테스트를 수행한다.

## P1과 P2를 독립 실행

리포지터리 루트에서 필요한 단위만 실행한다. 각 명령은 종료 후 다음 단위를 자동으로 시작하지 않는다.

```bash
PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.incremental plan
PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.incremental p1-edit
PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.incremental p1-solve
PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.incremental p2-pilot
```

- `plan`은 heldout의 보관 strict 추출을 CPU에서 재검증한다. `p1_cpu_plan/repair_plan.json`과 `p1_upper_delta/plan.json`에 편집 후보와 풀이 상한을 기록한다.
- `p1-edit`는 보정으로 추출 결과가 바뀌거나 새 repair 응답이 필요한 heldout 2,093쌍을 대상으로 S와 H를 다시 생성한다. `p1_exact_delta/plan.json`에 실제 MCQ 텍스트가 달라진 S/H 행 수와 풀이 배치 수를 기록한다. 중단된 실행의 개인 캐시에 완전한 Qwen3-8B snapshot이 있으면 재사용한다. 같은 출력 경로로 재개하면 완료된 편집 호출을 캐시에서 읽는다.
- `p1-solve`는 Qwen3-VL-8B로 변경된 행이 포함된 원래 배치를 풀이한 뒤 변경된 행의 예측만 교체한다. 미변경 입력과 O/T는 보관 예측을 사용한다. `p1_solver/summary.json`에 전체 6,200쌍 기준 결과를 기록한다. 보관 strict와 새 수정 입력의 예측을 결합하는 후속 분석이다. 모델 revision, 풀이 코드, 프롬프트와 이미지 검증은 유지한다.
- `p2-pilot`은 P1에 의존하지 않는다. 개발 6문항의 30방향 180쌍에서 repaired Qwen과 repaired Gemma CUDA BF16의 S/H 편집을 비교하고 합성 12사례로 추출을 비교한다. `--items 1`은 기능 점검, `--items 24`는 개발 720쌍 편집 비교에 쓴다. `p2_pilot_6items/{comparison,stress_comparison}/comparison.json`에서 기본 결과를 확인한다. 풀이 평가와 heldout 확장은 별도로 결정한다.

기본 출력은 `followup_rel_4lang/method_dev/artifacts/p1p2_incremental_v1`이다. 모델이 필요할 때만 이 실행기가 개인 캐시를 먼저 조회하고 없으면 고정 revision을 내려받는다. [Gemma 모델 페이지](https://huggingface.co/google/gemma-3-12b-it)에서 라이선스에 동의하고 Hugging Face에 로그인해야 최초 다운로드가 가능하다.

## 기존 전체 재실행 경로

[Gemma 모델 페이지](https://huggingface.co/google/gemma-3-12b-it)에서 라이선스 동의를 마치고, 접근 권한이 있는 Hugging Face 계정으로 로그인한 뒤 실행한다. 기존 `.venv`를 사용한다. `HF_TOKEN`을 기존 환경에서 제공하거나 개인 HF 홈에서 인증한 상태면 스크립트에 토큰을 적을 필요가 없다.

```bash
cd /home/jovyan/seungjae/mpr-gui-crosslocale && PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.launch --run --p2-heldout --out followup_rel_4lang/method_dev/artifacts/p1p2_b200_v1
```

- **P1**은 main 4,740쌍과 heldout 6,200쌍에서 동일한 고정 Qwen3-8B로 strict와 repaired의 추출 및 S/H 편집을 새로 수행한다. 고정 O/T와 함께 Qwen3-VL-8B가 같은 B200 환경에서 모든 조건을 재풀이한다. 기존 RTX 4090 예측은 이 비교에 합치지 않는다.
- **P2**는 개발 720쌍과 합성 추출 12사례에서 repaired Qwen3와 Gemma를 먼저 편집 단계에서 비교한다. Qwen3-VL-8B의 동일 큐에서 개발 O/T 및 양쪽 편집 조건을 평가한다. `--p2-heldout`은 같은 편집 계약으로 heldout 6,200쌍의 후속 비교도 실행한다. 이 플래그를 빼면 P2는 개발 파일럿까지만 진행한다.
- **모델과 저장공간**은 원래 Qwen3-8B 및 Qwen3-VL-8B revision을 유지한다. P2의 `google/gemma-3-12b-it@96b6f1ec`는 CUDA BF16으로 고정한다. 기존 T는 MLX 4-bit Gemma로 생성된 보관 대조다. 실행기는 누락된 이미지의 SHA를 검증하고, 가중치는 개인 표준 Hub 캐시에서 내려받고 재사용한다. 단계별 디스크 확인에는 8GiB 여유분을 포함한다.
- **확인과 재개**는 같은 명령과 `--out`으로 진행한다. `--run`을 `--plan`으로 바꾸면 GPU나 다운로드 없이 쌍 수, 누락 이미지, 추론 상한만 출력한다. 최종 결과는 `editor_metrics/*/comparison.json`, `solver/p1_*.json`, `solver/p2_*.json`에 기록된다. 표본 smoke에는 별도 `--out`과 `--p1-items 1 --p2-items 1`을 사용한다.

아래에는 CPU 진단과 별도 백엔드·모델로 실험할 때 쓰는 하위 명령이 있다.

현재 방법은 `533633c`의 코드, 비교 대상 원시 결과는 `e312f66`의 아카이브를 사용한다. 입력은 Git에서 직접 스트리밍하고 필요한 결과만 저장한다. 리포지터리 루트에서 실행한다. 기존 `.venv`에 NumPy와 pytest가 있으며, 편집 입력 준비와 CPU mock은 표준 라이브러리로 실행된다.

```bash
export PYTHONPATH=01_code/src
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME=/home/jovyan/seungjae/.cache/huggingface
export TORCH_HOME=/home/jovyan/seungjae/.cache/torch
export PIP_CACHE_DIR=/home/jovyan/seungjae/.cache/pip
out=followup_rel_4lang/method_dev/artifacts
```

## P0 · 기존 예측으로 검증

```bash
.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.analyze \
  --out "$out/heldout_followup_p0_reproduced"
```

`oracle_gap.json`은 원래 heldout 점수와 검증된 공통 쌍의 historical REL 결과를 기록한다. 두 실행의 O 텍스트, historical R 텍스트, 정답, 이미지 SHA, 실행 계약 및 O의 실제 생성 라벨 일치도를 대조한다. 주 해석은 동일 historical 실행 안의 `R−O`와 동일 heldout 안의 `H−O`에 둔다. `R−H`는 서로 다른 큐에서 생성된 예측을 비교한 서술값이다. 8B InternVL3.5의 원래 4언어 결과는 확인 가능한 raw archive에서 빠져 있어, 기본값은 프랑스어·일본어가 들어간 3,707쌍이다. 원시 `results.jsonl[.gz]`와 실행 계약을 확보하면 `--internvl35-rel4 DIR`로 추가할 수 있다. 원래 4언어 bundle manifest의 SHA가 맞을 때만 그 실행의 이미지를 검증된 쌍에 포함한다.

`diagnostics.json`은 extraction precision/recall/F1, 이름 개수별 OCR coverage, all-referent coverage, 정렬·abstention·fallback 집계를 기록한다. `partial`은 정규화 후 길이 3 이상 문자열의 단방향 포함을 보는 보조 지표다. `alignment_recall`에는 원문 그대로 이미 일치하던 참조도 들어간다. Matching은 추출 위치와 매핑 대상이 모두 맞는 경우를 집계한다. 이 지표들은 매핑 기반 proxy다. `option_review_sample.json`은 언어별로 경고 유무를 나누어 뽑은 보기 검수 36쌍이며, 자동 숫자·관계 경고는 의미 오류와 구분한다.

## P1 · Qwen3 고정 편집기의 occurrence 보정

보정은 원문 필드에 정확히 한 번만 존재하는 문자열의 양의 정수 occurrence를 0으로 해석한다. 원래 코드 경로를 먼저 재생하여 출력을 재현하고, 보정판에서 요청 메시지가 달라진 repair는 새 호출로 남긴다. 아래 두 명령은 GPU를 사용하지 않는다.

```bash
.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.repair \
  --out "$out/heldout_followup_p1_plan_new"

.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.solve_delta \
  --model qwen3_vl_8b \
  --repair-plan "$out/heldout_followup_p1_plan_new/repair_plan.json"
```

계획은 보정으로 추출값이 바뀐 2,088쌍 및 새 repair가 필요한 5쌍을 포함한다. 실제 편집 후에는 stem과 A–D 렌더링이 달라진 행을 고르고, 그 행이 속한 기존 배치 전체를 재실행한다. S와 H를 둘 다 다시 편집하므로 H의 보기 변경도 반영된다. 전후 통계의 분모에는 미변경 예측과 fallback이 포함된다.

GPU를 사용할 때는 원래 Qwen3-8B snapshot과 편집 환경을 준비한 뒤 새 출력 경로를 사용한다. 실제 실행은 다음과 같다.

```bash
.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.repair \
  --out "$out/heldout_followup_p1_run" \
  --qwen-snapshot /path/to/snapshots/47719a242beab8f9aecc40ce3928b034dd5dd559

.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.solve_delta \
  --model qwen3_vl_8b \
  --edits "$out/heldout_followup_p1_run/candidate_edits.jsonl.gz"

.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.solve_delta \
  --model qwen3_vl_8b \
  --edits "$out/heldout_followup_p1_run/candidate_edits.jsonl.gz" \
  --solver-repo /path/to/frozen-solver-source --data-root /path/to/rel-assets \
  --run --out "$out/heldout_followup_p1_qwen8_solver"
```

`--solver-repo`는 원래 풀이 코드가 있는 저장소 루트다. Qwen3의 경우 `6664400`의 `01_code/src`만 작은 별도 경로에 꺼내 써도 된다. 이미지 저장소는 `--data-root`로 지정한다. 새 solver 실행 전 이미지 SHA와 코드·패키지·GPU 기록을 확인한다. 예를 들어 B200에서 RTX 4090의 기존 예측과 새 예측을 결합하는 실행은 환경 검증에 실패한다. 다른 환경을 쓸 때는 그 환경에서 strict/repaired 양쪽을 같은 큐로 새로 비교해야 한다. 편집 캐시와 풀이 SQLite 배치 기록은 동일한 명령과 출력 경로로 재개할 수 있다. 한 출력 디렉터리에는 한 프로세스만 실행한다.

현재 확보한 source-only 폴더는 `artifacts/heldout_followup_solver_sources/{qwen,internvl}`이다. Qwen3-VL 8B/4B와 UI-TARS는 `qwen`, InternVL 세 모델은 `internvl`을 지정한다. 각각 원래 풀이 계약의 소스 파일 12개와 SHA가 일치한다. InternVL 소스는 `6664400`의 `01_code/src`에 기존 `artifacts/rstem_ropts_20261110/rstem_internvl_patches/000*.patch`를 순서대로 적용해 만들었다. MiniCPM의 기록된 `9332dc4` 소스는 현재 Git과 결과 아카이브에서 확보하지 못했다. 해당 checkout을 확보하면 같은 delta 실행기를 사용할 수 있다.

6언어 main 158문항의 입력·OCR·기존 풀이 예측은 있고, 고정 Qwen3의 raw extraction 응답 묶음은 조사한 아카이브에 없다. 기존 `extractions.jsonl[.gz]`를 확보하면 `repair --split main --main-extractions FILE`과 `solve_delta --split main`을 사용한다. Heldout과 main의 원래 결과는 각각의 비교 대상으로 유지한다.

## P2 · Gemma와 Qwen3의 편집 전용 파일럿

```bash
.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.pilot prepare \
  --items 24 --out "$out/heldout_followup_p2_bundle"
```

개발 158문항 중 OCR coverage와 보기 길이의 중앙값으로 만든 네 층에서 24문항을 선택한다. 각 문항의 30방향을 사용해 **720쌍**을 만들며, 선택에 모델 답이나 heldout 결과를 쓰지 않는다. 개발 문항에 다중 참조가 없으므로 별도 `stress.json.gz`에 다중 이름과 같은 이름의 반복을 포함하는 합성 추출 입력 12개를 둔다. `--items 1`은 실제 모델의 소규모 기능 점검에 쓸 수 있다. 두 번들에는 입력과 필요한 OCR 문자열만 들어간다.

```bash
.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.pilot edit \
  --bundle "$out/heldout_followup_p2_bundle/pilot.json.gz" \
  --backend qwen --snapshot /path/to/qwen/snapshots/47719a242beab8f9aecc40ce3928b034dd5dd559 \
  --out "$out/heldout_followup_p2_qwen"
```

Gemma는 기존 T 생성에 사용한 Apple Silicon Mac과 `mlx-lm==0.32.2` 환경에서 실행한다. 메서드 코드와 준비한 작은 번들만 Mac에 있으면 된다. 모델은 기존 **로컬** MLX 4-bit snapshot을 지정한다. Gemma의 chat template에는 원래 system과 user 내용을 한 user turn으로 합쳐 전달한다. 두 모델이 받는 지시와 데이터는 같고, 출력은 기존 strict JSON 검증기로 들어간다. 입력 4,096 및 단계별 출력 cap을 공유한다.

```bash
PYTHONPATH=01_code/src python -m followup_rel_4lang.method_dev.heldout_followup.pilot edit \
  --bundle /path/to/pilot.json.gz --backend gemma \
  --snapshot /path/to/gemma/snapshots/86cc6a8dedbc456dd0e4af01a9d09f396f77e558 \
  --out /path/to/gemma-pilot
```

합성 입력은 `--bundle /path/to/stress.json.gz --extraction-only`로 평가한다. Linux에서는 `--backend mock`으로 같은 코드 경로를 실행할 수 있다. 실제 Gemma 생성과 GPU Qwen 생성은 해당 장비에서 기능 점검이 필요하다. 파일럿 산출물은 준비된 머신에서 다음과 같이 비교한다.

```bash
.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.pilot compare \
  --bundle "$out/heldout_followup_p2_bundle/pilot.json.gz" \
  --runs "$out/heldout_followup_p2_qwen" /path/to/gemma-pilot \
  --out "$out/heldout_followup_p2_compare"
```

두 결과의 JSON 구조 성공, exact-span F1, OCR이 있을 때의 매핑 대응, 실제 치환 precision 및 alignment recall, repair·출력 상한·시간을 검토한다. 보기 의미 보존은 검수 표본에서 판정한다. Qwen3 BF16/CUDA와 Gemma MLX 4-bit의 차이는 editor 구성 전체의 차이다. 이후 downstream에 진입하면 원래 O·T와 보정 Qwen3를 함께 보고, 기존 208문항의 Gemma 결과는 관찰 후 후속 평가로 표시한다.

## 이후 비교

편집 전용 P3 교차 비교는 `pilot edit --use-extractions RUN/extractions.jsonl.gz`에 상대 모델이 만든 추출을 지정해 구성할 수 있다. 이때 해당 run의 `contract.json`과 `complete.json`도 함께 넘긴다. 두 backend를 한 머신에 적재할 필요가 없다. S부터 비교하면 H의 보기 전체 번역이 matcher 효과에 섞이는 것을 줄일 수 있다. P4의 독립 보기 번역 및 참조 span 중심 편집, P5의 routing 및 새 데이터 검증은 별도의 실험 조건이다.
