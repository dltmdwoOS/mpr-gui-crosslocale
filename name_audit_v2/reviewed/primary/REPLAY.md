# 명칭 검수 2.4.1 재현 방법

## 읽는 순서

확정판은 이 디렉터리다. 개발 저장소 루트에서 명령을 실행한다. Python의 최적화 옵션은 끈다. 각 묶음은 독립 단계다. 입력 검산과 통계 검산에는 네트워크와 GPU가 필요 없다. 재생성과 재추론에는 원본 자료가 별도로 필요하다.

- DEV 기준은 method-selective-alignment-dev의 `138039839477f6728547e13d484bcf92a1076281`이다. 이 버전 이후의 검수 코드는 별도 하위 디렉터리에 있다.
- ARC 기준은 results-6lang-method-heldout-20261128의 `e312f66fd906d40cb456f36c24887cb3caa161d9`이다. 생성기와 매핑의 원시 바이트를 Git 객체에서 읽는다.
- DIST 기준은 mpr-reproduction의 `5213236afdaf666a430a477587a420a81dac7b5e`이다. 문항 선택과 구분 기준, 일부 원시 결과, 배포판의 당시 주장을 대조했다.
- 검수판의 연결 해시는 `a5602ea28f0e7b157cc21d31970951eaf7b5d74445ed2d184165a34aaf99b35d`다. 상위 단계와의 연결은 `review_v2_4_1.lock.json`에 있다. 모든 시각은 별도 표기가 없으면 한국 시간이다.

[비교 그래프](compare.html)는 브라우저에서 파일을 직접 열어 사용한다. 인터넷 접속이 필요 없다. 표시된 차이와 구간은 비교별 압축 CSV를 읽어 구성했다. `python name_audit_v2/compare_results.py --verify`로 원자료를 다시 읽어 그래프의 모든 바이트를 확인할 수 있다.

## 1. 가장 작은 CPU 검산

전체 검산은 저장소 루트에서 `python3 -B name_audit_v2/clean_replay.py`로 실행한다. 별도 임시 디렉터리에 검산 자료를 복사하고 모델과 GPU를 사용하지 않는다. 아래 명령은 주요 검사를 따로 실행할 때 쓴다. 중간 커밋용 옵션 `--checkpoint`를 붙여도 해시 목록이 있는 확정판에서는 전체를 검산한다.

Python 3.11과 NumPy 1.26.4를 사용했다. 원시 이미지, 과거 SQLite, 모델, ARC의 원격 접속은 필요 없다. 처음 두 검사와 사례 조회는 Python 표준 라이브러리만 사용한다. 저장소를 복사할 때 Git LFS 포인터나 비어 있는 압축 파일이 있으면 검사가 중단된다.

```bash
export TZ=Asia/Seoul PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
N=name_audit_v2
python3 -B "$N/package_check.py"
python3 -B "$N/replay_inputs.py"
python3 -B "$N/cases.py" 'rel::3/clock_6.jpg::en::ja'
python3 -B "$N/verify_results.py"
python3 -B "$N/verify_groups.py"
python3 -B "$N/paper_supplement.py"
python3 -B "$N/within_choice.py"
python3 -B "$N/check_paper.py"
python3 -B "$N/numerical_bounds.py"
python3 -B "$N/execution_review.py"
python3 -B "$N/test_execution_review.py"
python3 -B "$N/seed_scope.py"
```

- `package_check.py`는 work를 제외한 파일의 SHA-256, 13,176개 키의 유일성, 100/212/그 외의 구분, 모든 패치 번호, 영향과 분모의 합, 원자료 점검 32개, 결과표의 표본 변화량 항등식을 확인한다. `SHA256SUMS` 자체의 해시는 Git으로 확인한다.
- `replay_inputs.py`는 저장한 원매핑으로부터 원문과 교정판을 따로 조립한다. 명칭의 필드·시작·끝·문구·역할·출처 해시와 표현 순서를 대조하고 원래 입력을 역복원한다. 명칭·문맥·보기·번역·단일 명칭 재시도, 중복 및 분석 대상, 물리 입력 해시와 사용 범위를 검산한다. `--emit`은 work/replayed_questions.jsonl.gz를 한 번만 만든다. 예전 파일이 있으면 덮어쓰지 않는다.
- `verify_results.py`는 재실험 생성기와 통계 모듈을 가져오지 않는다. 저장된 라벨, 원시 응답과 위치 좌표, 새 정답과 제외 집합에서 별도 대조행렬과 문항 단위 복원추출로 주요 표를 재집계한다. 점검한 수치와 표 해시는 `../tables/independent_check.csv`에서 확인한다. GLMM 재적합과 모든 보조 추정치는 이 검사와 구분한다. 예를 들어 `--only bridge --model internvl35_4b`로 범위를 좁힐 수 있다.
- `verify_groups.py`는 판정 원장·보기 중복·생성 라벨을 읽어 집단 대조 168개와 자동 정렬의 의존성 대조 56개를 별도로 계산한다. 문항별 정답 수와 쌍 수를 10,000회 직접 복원추출해 구간을 대조하고, 통제 비교에서 21개씩 묶은 8개 보정 집합의 양측 p값과 Holm 보정값을 확인한다. 보류 사례의 네 가지 가능한 정답을 각각 모든 조건에 적용해 [민감도 표](../tables/pending_bounds.csv)의 1,314개 추정치·구간·최솟값·최댓값도 대조한다.
- `execution_review.py`는 추론 전 계획과 입력 번호표, 실행 기록, 조건별 응답을 대조한다. 동일한 4행 묶음 내부의 한 응답 위치가 다른 문항이나 문자열에 재사용되면 실패한다. `test_execution_review.py`에서 교정으로 입력이 갈라지거나 합쳐질 때를 검증한다.
- `cases.py`의 기본값은 원문·역할·화면 해시와 조합을 열어본다. `--images`는 별도 제공한 실제 화면 해시를 확인하고, `--show-key`는 이차 확인 때만 사용한다. `--model qwen3_vl_8b` 선택 시 해당 평가가 있는지 확인한다.
- 분모가 바뀌는 세 가지 경우를 구분한다. 전체 원본은 v1, 두 판에 모두 남는 것은 common_v1과 common_v2, 교정판 전체는 v2다. v2에서 v1을 뺀 수치는 표본 이동과 입력·키 교정이 합쳐진 기술통계다. 같은 키 변화의 신뢰구간만 paired_change에 붙인다.

## 2. 원본 인계 자료 대조

이하 명령은 DEV 전체 복제본이 필요하다. 원본 체크아웃이나 11월 아카이브를 수정할 필요가 없다. 저자가 제공한 원래 키트 압축을 work 아래의 MPR_Name_Audit_Kit에 풀어 놓은 경우다. 최초 제공 파일은 루트의 KIT.sha256과 비교한다. ARC가 없다면 결과 브랜치의 위 커밋을 먼저 확보한다. DIST 기반 계산은 병렬 체크아웃과 Git 객체가 둘 다 있어야 한다.

```bash
source name_audit_v2/env.sh
git cat-file -e e312f66fd906d40cb456f36c24887cb3caa161d9^{commit}
KIT="$X/MPR_Name_Audit_Kit"
OUT=$(mktemp -d "$X/recheck.XXXXXX")
"$P" -B "$KIT/screen_v1.py" --repo "$PWD" --out "$OUT/replay"
diff -ru "$KIT/screen_v1" "$OUT/replay"
"$P" -B -m followup_rel_4lang.method_dev.rel_bridge.verify_archive
"$P" -B "$KIT/verify_links.py" --repo "$PWD" --screen "$OUT/replay"
```

원본 저장소의 근거가 전부 있는 연구자 환경에서는 `bash name_audit_v2/check_archive.sh`를 추가한다. 실행마다 비어 있는 하위 디렉터리를 만들고 12단계 중 한 단계라도 실패하면 종료한다. [39개 표의 파일명·행 수·해시](archive_replay.csv)를 다시 확인한다. 이 중 37개는 DEV 기준 커밋과 바이트가 같고, Git에서 제외한 B1_clock.csv와 B4_Venus_invalid.csv는 [기존 32개 표 검산 기록](../../v1_checks.csv)에 있는 SHA-256과 일치해야 한다. 32개는 39개에 포함된다. 이전 작업의 16개 REL 정오 파일이 있으면 행과 중복 횟수를 대조한다. 원격이나 과거 분석 폴더를 갱신하지 않는다. 기존 표가 재생되는지는 당시 명칭의 대응이 맞는지와 별도로 판단한다.

판정 직전의 366문항, 원문 2,196개, 약식 화면 카드와 가려진 답안 대조에는 cards.py, overview.py, compare_view.py를 썼다. 진단용 OCR, 임베딩과 보조 모델을 정답으로 사용하지 않았다. 검토한 판단을 재현하는 기준은 보존된 판정 원장과 영상의 SHA다. 새로운 검수자 판단까지 자동 재생할 수는 없다.

## 3. CPU에서 생성기와 실행 경로 검사

기본 연구 환경은 저장소의 부모를 개인 홈으로 두며 별도 가상 환경 mpr-rel-bridge에 Python 3.11.11, PyTorch 2.9.1+cu130, torchvision 0.24.1+cu130, Transformers 4.57.6, tokenizers 0.22.2, safetensors 0.8.0, NumPy 1.26.4, Pillow 11.3.0, timm 1.0.30, accelerate 1.15.0, huggingface-hub 0.36.2를 사용했다. env.sh는 모델을 오프라인 모드로 놓고 개인 HF 저장소에 고정한다. GPU 명령은 원본 01_code와 followup_rel_4lang 코드도 사용한다. 개인 작업 디렉터리는 배포에 포함되지 않는다. clean_replay.py는 별도 임시 사본에 Git으로 관리되는 의존 코드와 검수 산출물만 넣어 개인 캐시 없이 CPU 검산과 입력 복원을 시험한다.

```bash
source name_audit_v2/env.sh
"$P" "$N/bridge_native.py"
for suite in panel four25 supplement112 extra_qwen3_vl_8b extra_qwen3_vl_4b; do
  "$P" "$N/portable.py" "$suite" || exit 1
done
"$P" "$N/test_translation_resume.py"
"$P" "$N/test_prefix.py"
"$P" "$N/test_portable.py"
```

`bridge_native.py`는 과거 조건, 중간 교정, 교정 후, 같은 슬롯의 대조, 번역 재생, 보기 순열의 지문을 질문·화면·순서가 같은 물리 배치로 복원한다. 원본 DB를 참조하지 않고 모든 배치를 새 실행에서 처음부터 되풀이할 수 있는 경로다. `portable.py`는 압축 입력을 work/independent에 풀어 개별 작업의 해시와 논리행, 대조 슬롯을 검사한다. `--images`를 붙이면 01_code/data/raw/mpr_gui_bench/images에 있는 화면을 확인한다. 각 모형의 원래 체크포인트가 있어야 `test_processors.py`에서 해당 처리기를 검사할 수 있다.

현재 서버처럼 과거 stage와 개인 work 원본이 남은 경우에만 다음 검사도 가능하다. 재개 시 판정을 다시 동결하지 않는다. 아래 테스트는 역할 교환과 세 개 명칭의 순환, 부분 문구, 중복된 이름, 정상 예시 보존, 중복 적용 거부, 가역성, 중단 복구와 잘못된 묶음 재사용 거부를 포함한다.

```bash
source name_audit_v2/env.sh
"$P" "$N/test_audit.py"
"$P" "$N/test_revision.py"
"$P" "$N/test_processors.py"
"$P" "$N/test_score_contract.py"
"$P" "$N/translate24.py" --check
"$P" "$N/bridge24.py" qwen3_vl_8b
"$P" "$N/panel.py" internvl35_4b --reviewed
```

## 4. 한 모델만 별도 디렉터리에서 재실행

이 절은 계산 확인을 위해 별도 추론이 필요한 경우에만 사용한다. 프롬프트에 정답이나 교정표를 추가하지 않는다. 한 번에 명령 하나만 실행한다. 출력되는 새 실행 폴더의 console.log, status.json, exit_code와 결과 폴더의 complete.json을 함께 확인한다. 모델 준비는 기본적으로 로컬 검산이다. 실제로 빠진 가중치가 있는 경우에만 아래 두 번째 명령을 쓴다. HF 설정은 해당 명령에만 적용된다.

```bash
source name_audit_v2/env.sh
"$P" "$N/panel_weights.py" qwen3_vl_8b --probe
HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 "$P" "$N/panel_weights.py" qwen3_vl_8b --fetch
```

첫 줄은 후속 5조건의 기존 묶음 4개를 시험한다. 두 번째는 한 환경에서 전체 후속 5조건 대조를 다시 만든다. 세 번째는 해당 모델의 4·6언어 공통 패널이다. 세 줄을 묶어 한꺼번에 시작하지 않는다.

```bash
bash name_audit_v2/start.sh bridge_native --model qwen3_vl_8b --run --probe
bash name_audit_v2/start.sh bridge_native --model qwen3_vl_8b --run
bash name_audit_v2/start.sh portable panel --model qwen3_vl_8b --run
```

후속 실험은 qwen3_vl_8b 또는 internvl35_4b다. 패널은 models.json에 있는 7개 모델 중 하나다. 초기 4언어 Qwen2.5-VL은 four25와 qwen25_vl_7b를 사용한다. 다른 실행에 필요한 모델명은 각 schedule.json에서 확인한다. 별도 후속 수치가 work/independent/factorial 아래에 만들어지며 패널은 work/independent/실험명 아래에 저장한다. 별도 실행의 응답을 원래 논문 표에 병합하지 않는다. 메모리 때문에 패널의 처리량을 바꿔야 한다면 `--edition p04 --limit 4 --budget 1024`와 같이 별도 판에서 처음부터 다시 실행한다. 같은 설정이면 동일 명령을 다시 실행했을 때 저장된 배치의 순서와 해시부터 검사한다. 출력이 잘렸거나 계약이 다르면 새 판에서 시작한다.

## 5. 현재 서버의 긴 실험 재개

이 절의 전제는 기존 GPU 예측 DB, 원본 아카이브, MLX CUDA 구성, 미디어, 고정 스팬과 기생성된 work 파일이다. 단순한 자료 검산은 1절로 충분하다. 실행 명령별로 잠금 파일, 새 실행 디렉터리와 PID, KST 로그를 쓰고 워커 종료 코드를 보존한다. 같은 일을 하는 프로세스가 있는지 status.py로 먼저 점검한다.

```bash
source name_audit_v2/env.sh
"$P" "$N/status.py" solver series translate24 bridge24 panel refit
bash "$N/run24.sh" full
```

`full`은 교정 전 대조와 2.3의 후속 두 모델 검사를 마친 뒤 2.4.1의 MLX, 집계, manifest, 두 후속 비교, 7모델 패널을 순서대로 실행한다. 중간에서 시작할 때는 `prep`, `bridge`, `panel 모델명`이나 `probe 모델명`으로 한정할 수 있다. 2.3의 기초 DB가 미완료라면 원래 잠금과 번역 파일을 보존한 작업 공간에서 `bash name_audit_v2/chain.sh`부터 이어 간다. 2.3에서 이미 완료된 호출은 2.4.1의 입력 서명과 맞을 때만 사용한다.

- 원 번역은 Gemma 3 12B의 MLX 4비트 리비전 86cc6a8dedbc456dd0e4af01a9d09f396f77e558이다. 첫 응답은 temperature 0, 최대 512토큰으로 남긴다. 별도 미번역 민감도만 최대 128토큰이며 원래 비교를 덮어쓰지 않는다. MLX와 mlx-lm은 각각 0.32.2다. 원래 Mac과 현재 Linux CUDA의 차이는 동일 목록으로 따로 비교한다. 예전 BF16 실험은 별도 보류 과제다.
- 후속 5조건은 동일 B200, BF16, 원래 4행 순서와 GPU 설정이 일치해야 재사용한다. 입력이 바뀐 슬롯 외에 같은 배치의 동료도 갱신한다. 고정 16개 대조 응답이 다르면 해당 혼합 경로를 중단한다. 이때 4절의 전체 실행으로 검증한다.
- 7모델 패널은 구별된 새 환경이다. 같은 모델에서 최종 지문과 실제 이미지 바이트가 같은 입력만 합치고 화면 계산을 재사용한다. p01·p02에서는 읽기 전용 화면 접두부를 공유한다. InternVL2.5-8B의 p03에는 아래 8절의 별도 실행법을 쓴다. 160개 GPU 대조의 토큰·화면·프롬프트 일치와 생성·첫 라벨별 98% 이상 일치를 확인한 후 진행한다. 기존 장비의 답은 이 패널의 결과에 채워 넣지 않는다.
- 앞선 절차가 끝난 뒤 `bash name_audit_v2/extras.sh all`로 112문항, 초기 4언어, 과거 진단용 편집기 두 개, 별도 문항 풀이를 이어간다. 필요하면 `stem`, `four`, `edit`, `qa` 중 하나만 선택한다. OOM이면 같은 입력을 같은 설정으로 반복하지 않는다. 프로세스가 종료됐는지를 먼저 확인하고 기록을 남긴 뒤 묶음을 줄인 별도 실행을 검증한다.
- 진단은 `bash name_audit_v2/diagnosis.sh all`, 통제 모형은 `bash name_audit_v2/control_glmm.sh historical paired_v1 common_v1 common_v2 v2`로 진행한다. 원자료 프레임에는 diagnosis.py, legacy_frames.py를 사용한다. 격리된 R 환경 설치 계획은 r_env.sh에서 확인한다. 과거 분석과 검수판 결과를 별도의 버전과 추정 대상별로 비교한다.

## 6. 검수판 분석 순서

아래 명령은 작업 자료가 모두 있는 유지보수자용이다. Git에 포함된 분석 결과를 다시 쓸 수 있으므로 별도 사본에서 수행한다. 실험 결과를 바꾸지 않고 표 수치를 확인할 때는 1절의 독립 검산을 사용한다.

```bash
source name_audit_v2/env.sh
set -e
run_audit_module() { "$P" "$N/$1.py" "${@:2}"; }
run_audit_module ledger24
run_audit_module role_index
run_audit_module panel_stats --freeze
run_audit_module source_bundle
run_audit_module replay_inputs
run_audit_module cases --examples
run_audit_module name_quality
run_audit_module fixed_frame --freeze
run_audit_module probe_trace --design
for m in qwen3_vl_8b internvl35_4b; do
  run_audit_module bridge_stats "$m" 23
  run_audit_module bridge_stats "$m" 24
done
for m in qwen3_vl_8b internvl35_4b qwen3_vl_4b internvl35_8b internvl25_8b uitars_15_7b minicpm_v45; do
  run_audit_module panel_stats "$m"
  run_audit_module fixed_frame "$m"
  run_audit_module probe_trace "$m"
  run_audit_module numerical_bounds --extract --model "$m"
  run_audit_module name_quality --model "$m"
  run_audit_module legacy_frames "$m"
done
run_audit_module diagnosis --summary
run_audit_module control_glmm --report
run_audit_module impact
run_audit_module catalog
run_audit_module receipts
run_audit_module stress
run_audit_module cross_device
run_audit_module decompose --design
run_audit_module decompose
run_audit_module seed_scope --write
run_audit_module release_map
run_audit_module verify_results --write
run_audit_module within_choice --write
run_audit_module execution_review --write
run_audit_module consolidate
run_audit_module compare_results
run_audit_module fit_replay --pack
run_audit_module stem_optimizer
run_audit_module paper_diagnosis --write
run_audit_module paper_panel --write
run_audit_module paper_supplement --write
```

원시 연계, 추가 진단 및 자동 편집 재채점의 별도 프로그램들은 각각 historical.py, history_stats.py, source_studies.py, auto_restore.py, autos24.py, linked24.py, baselines.py, early_studies.py, pilot_review.py, old_search.py, routing_review.py, margin_review.py, retrieval_review.py, ranking_review.py, external_review.py다. 이미 확보된 원본에만 적용한다. 실행하지 않았거나 원시 응답이 없는 범위는 coverage.csv의 상태와 누락 사유에 표시한다. 재실행 후에는 독립 검산과 원본 보존 검사를 먼저 마치고 별도 버전을 만든다. 기존 키나 매핑을 덮어쓰지 않는다.

## 7. 입력 검증에서 특히 주의할 점

- [대조 설계](trace/probe_design.csv)의 chosen_key는 해당 입력의 선정 기준을 만족하는 논리 방향, representative는 동일한 이미지와 최종 질문을 처음 등록한 방향이다. 두 개가 달라도 요청 SHA가 하나로 합쳐진다. 언어가 일치하는 16개 입력은 대각선 별칭이 존재해야 하며 이 중 12개에서 처음 등록한 방향 자체는 비대각선이다. 대표 방향 기준 144개 별도 표본은 화면 언어 6개 × 변경 전·후·무변경 × 8개다. 답을 보고 넣거나 빼지 않았다.
- `probe_trace.py`는 실제 단일 입력의 토큰·패딩 마스크·화면 픽셀과 공유 실행의 자료를 대조한다. 새 실행의 suffix_batch와 padding은 질문 부분을 풀 때의 그룹 크기와 길이를 맞춘 칸 수다. logp_top2_gap은 풀이 모델 첫 생성 토큰의 A–D 로그확률 1·2위 차이다. LaBSE 점수차와 무관하며, 어떤 문항도 이 수치로 제외하지 않았다. 과거 배치 개수와 그 안의 입력 개수는 구분한다. 예를 들어 Qwen3-VL-8B는 과거 14배치에 50개 입력이 있고 단일 대조 160배치가 뒤따른다.
- [원래 표본 고정 분석](../../SENSITIVITY_KO.md)은 입력을 함께 바꾸면서 원문에 하자가 있었다고 판정한 사례까지 원래 키로 평가한다. frozen_모델명.csv.gz에서 frame1은 구 분모·구 정답, frame23은 중간 필터·중간 정답이다. 각 분모에서 old_inputs, linux_inputs, version23_inputs, final_inputs를 비교한다. 주 분석의 v2 전체와 혼동하지 않는다.
- `within_choice.py`는 후속 5조건의 사후 보기 분석이다. 검사판에서 원문과 교정문을 다시 조립해 실제로 달라진 A–D의 집합과 정답·오답 분류를 확인하고 같은 문항 안의 대조를 재산출한다. `check_paper.py`는 계산 결과와 별도로 [5조건](FACTORIAL_KO.md) 및 [자동 정렬](AUTOMATIC_KO.md)의 표에서 수치, 부호, 구간 양끝, 셀의 분모·건수·차이 순서를 직접 읽어 산출 CSV와 대조한다.

## 8. 동작 대조에 실패한 판

[실행 기준](../../NUMERICS_KO.md)의 중단을 유지한다. 기준 미달 p01은 본 통계에서 제외하고, 원래 대조의 모든 개별 응답과 토큰·픽셀 해시는 trace/rejected_*에 남겼다. 독립 저장소에서도 아래 첫 명령으로 검증할 수 있다. 나머지는 원래 작업 공간의 실패 판과 모델이 필요하다.

```bash
python3 -B name_audit_v2/recovery.py --verify
bash name_audit_v2/recover_panel.sh dry internvl35_4b
bash name_audit_v2/recover_panel.sh panel internvl35_4b
```

p02는 언어 입력의 묶음 크기가 1이다. 새 환경에서 같은 분석판을 돌릴 때는 portable.py의 panel에 `--edition p02 --limit 1`을 붙여야 한다. p01에서 실패했던 문항만 따로 바꿔 끼우지 않는다. 원래 작업 공간의 판을 결정할 때는 `python3 -B name_audit_v2/recovery.py 모델명 --choice`를 사용한다.

InternVL2.5-8B는 p01과 p02에서 모두 대조 기준에 미달했다. p03은 모델에서 제공하는 `visual_features`로 동일 화면의 영상 특징만 재사용한다. 한 번에 한 문항이며 각 문항에서 화면 토큰을 포함한 언어 입력 전체를 처리한다. `prefix`는 이미지 태그가 끝나는 위치다. 이 판의 질문 간 공유 언어 토큰 수는 항상 0이다. 실행 단계명인 `image_prefix_validation`은 137개 화면 검사를 가리키며 p03도 같은 160개 위치에서 대조한다. 자체 검증은 대조에서 탈락한 두 판을 보존한다. 아래 명령 중 마지막 두 줄은 **서로 다른 환경**을 위한 것이며 동시에 실행하지 않는다. 원래 작업 공간은 탈락한 두 DB가 있어야 하고, 배포본의 독립 실행은 중간에 탈락한 방식 자체를 재실행할 필요가 없다.

```bash
source name_audit_v2/env.sh
CUDA_VISIBLE_DEVICES='' "$P" -B "$N/test_native_panel.py"
bash "$N/native_panel.sh" dry
"$P" -B "$N/portable.py" panel --model internvl25_8b --edition p03 --limit 1
# 탈락 기록을 갖춘 원래 실행의 DB에서 재개
bash "$N/native_panel.sh" panel
# 별도 사본에서 4절의 모델 준비를 마친 후 새 DB에 실행
bash "$N/start.sh" portable panel --model internvl25_8b --edition p03 --limit 1 --run
```

`numerical_bounds.py`는 저장된 개별 로그확률을 이용한다. 결과 CSV의 observed는 동점 처리 전 원래 점수이며 min_pp, max_pp는 각 물리 입력마다 같은 답안을 함께 쓰면서 가능한 값의 최솟값과 최댓값이다. 해석 범위는 [동작 대조의 별도 기록](../../NUMERICS_KO.md)에 있다.

## 9. 짧은 실험부터 실행할 때

[초기 및 보류 실험](SUPPLEMENT_KO.md)은 다른 실험과 문항이 겹친다. `paper_supplement.py`가 완료된 실험의 일반 생성 대조, 분모·승패, 교정 전후 차이를 다시 검사한다. 중간 보존판에는 `--available`을 사용한다.

서버 종료 시각이 정해졌다면 각 단계를 따로 실행할 수 있다. 현재 실행 중인 같은 작업을 복제하지 않는다. 순서는 stem, bf, qa4, four, legacy, qa8이다. bf와 legacy는 각각 Gemma BF16 진단과 초기 Qwen 편집이다. qa4는 bf가 필요하고 qa8은 두 편집 기록이 모두 필요하다. four는 4언어 초기 패널이며 나머지 단계와 독립적이다. 이 순서로 실행해도 원래 분할과 대조 입력은 동일하다.

- 독립 단계는 예를 들어 `bash name_audit_v2/extras.sh stem`으로 실행한다. 완료된 입력은 해시를 확인하고 사용한다. `MPR_CUTOFF`에 +09:00이 포함된 ISO 8601 시각을 설정하면 그 실행에 시간 제한을 적용한다.
- `short`는 이번 서버의 InternVL3.5-8B p01 실행 뒤에만 연결하는 인계 모드다. 패널 실행 ID와 제한 시각을 차례로 준다. 먼저 실행한 작업이 보유한 잠금으로 대기하며 그 작업의 완료 영수증이 없으면 중단한다. 시각과 경로는 과거 기록이므로 새 세션에서 그대로 사용하지 않는다.
- 일반 실행과의 대조가 실패하면 해당 실험의 p01 응답을 남기고 동일 입력 전체에 p02를 시도한다. 이때도 재검증에서 실패하면 점수를 산출하지 않는다. `supplement_gate.py`와 `recovery.py`는 검증 중에 정답률을 사용하지 않는다.
- `verify_results.py --only supplement`는 112문항, 초기 진단과 번역 예비 실험의 압축 입력 지문, 별칭, 응답 및 표를 독립 검산한다. 초기 4언어 Qwen2.5는 별도로 `--only panel --model qwen25_vl_7b`를 사용한다. 원래 기준으로 채점한 값, 정답만 다시 적용한 값, 옛 입력을 새 장비로 재생한 값, 새 입력을 평가한 값을 구분한다.

## 10. 통계 모형을 별도 화면과 모델 없이 재적합하기

`fit_replay.py`는 여덟 원문 실행에서 나온 각 79,020행의 이진 정오 및 설계 변수를 읽는다. 하나의 InternVL2.5가 두 실행으로 들어 있으므로 8개 고유 모델로 세지 않는다. 통제 실험은 4언어 원본과 해당 장비에서 다시 푼 판본을 분리한다. [모형 입력 색인](../resume/fits/index.json)에 실험별 추적용 해시와 버전을 남겼다. 완성된 배포본은 아래 첫 명령으로 CPU 입력을 검사할 수 있다. 점검 중인 판본에서는 `--available`을 붙인다.

```bash
source name_audit_v2/env.sh
"$P" -B "$N/fit_replay.py"
R_BIN="$HOME/.cache/conda/envs/mpr-audit-r44/bin/Rscript"
"$P" -B "$N/fit_replay.py" --rscript "$R_BIN" --refit qwen v2 GEE
"$P" -B "$N/fit_replay.py" --rscript "$R_BIN" --refit qwen3_vl_8b historical expa
```

두 번째와 세 번째 Python 명령은 1개 적합을 임시 디렉터리에서 실행하고 저장 자료와 비교한다. 같은 방식으로 [진단 모형 표](../tables/glmm.csv)의 model, sample 및 작업명(REL_GLMM은 REL, new_GEE는 GEE, 나머지는 RQ1 또는 RQ2)을 지정한다. [통제 모형 표](../tables/control_glmm.csv)는 archive, version, experiment를 순서대로 쓴다. 해당 DEV의 R 코드와 격리 환경이 필요하다. 진단은 추정치와 구간 양끝의 허용 차이를 0.003%p, 4언어 통제는 Wald 로그 오즈비 차이를 0.0005로 두었다. 후자는 검산할 수 있는 모든 적합 진단을 대체하지 않는다. 적합을 요청하지 않으면 R 없이 검사한다. 대규모 RQ2 작업은 오래 걸리므로 원본과 같은 자료가 있을 때는 먼저 완료 표를 확인한다.

4언어 본문·보기의 수렴 점검은 `"$P" -B "$N/stem_optimizer.py"`로 입력과 기존 모형을 대조한다. 보조 적합 자체는 `"$P" -B "$N/stem_optimizer.py" --refit --rscript "$R_BIN"`으로 10개를 순차 재실행한다. 10개 설계 자료를 모두 준비한 뒤 결과를 처음 만드는 경우에만 `--write`를 추가한다. 보조 표를 별도로 저장하고 기존 모형에는 손대지 않는다. 원래 수식의 입력과 고정·무작위 효과를 그대로 두고 임시 복사본의 최적화 방식과 수렴 제어 인자만 변경한다.
