# 기존 결과를 다시 계산하는 방법

작업일 2026-12-29 KST. [결론과 해석 한계](CLAIM_AUDIT_KO.md) · [원본 요청](MISSING_KO.md) · [주장별 근거](EVIDENCE_INDEX.csv) · [표본 흐름](SAMPLE_FLOW.csv)

## 커밋한 표만 확인하기

저장소 루트에서 Python 3.11로 `python -I -B evidence_review_20261229/checks/verify.py`를 실행한다. 표준 라이브러리만 사용한다. [파일별 해시](SHA256SUMS), 표 37개, 문서 링크, 근거 인덱스 781행과 표본 흐름 58행, 주요 대비와 분모를 검사한다. 원 예측부터 다시 계산하려면 아래의 별도 환경이 필요하다.

질문·보기 예시 `B1_clock.csv`와 모델 원출력 `B4_Venus_invalid.csv`, 개인 경로가 담긴 로그는 로컬에만 보관했다. `--local`은 두 표와 UGIF 생성 문항을 추가로 검사한다. 과거 재생 로그의 CSV 39개는 로컬 두 표를 포함한다. 첫 실패 기록은 아래 표에 요약했고 최초 실행 로그의 작업 경로는 DEV로 치환했다.

## 위치와 기준 버전

| 구분 | 실제 경로와 ref | 40자리 SHA |
|---|---|---|
| DEV | `mpr-gui-crosslocale` · `method-selective-alignment-dev` | `0bc7e2de05b30befca035cda4c6b4b8b3b081bfe` |
| ARC | DEV Git의 `origin/results-6lang-method-heldout-20261128` · `followup_20261115_20261128/` 아래 | `e312f66fd906d40cb456f36c24887cb3caa161d9` |
| DIST | `../mpr-reproduction` · 연결된 로컬 `paper-reproduction`, 배포 저장소 `main` | `5213236afdaf666a430a477587a420a81dac7b5e` |

세 Git 객체 모두 존재하고 이력은 shallow가 아니다. 원격의 세 ref도 [기준 SHA와 동일](checks/remote.log)했다. 추가 자료는 비추적 실행 폴더 또는 별도 라우팅 실험 캐시로 구분했다. 검토 시점의 기준 커밋을 기록한 것이다. 아래 검증은 원본 예측을 수정하지 않는다.

인덱스의 DEV·ARC·DIST 경로는 위 표 기준이다. LOCAL은 DEV 디렉터리 기준 비추적 파일이며 LOCAL/B3_vector_banks.csv는 검토 폴더의 은행 목록이다. `!` 뒤는 tar 내부 경로다. `{OR,T}`는 두 파일이다. command 열의 `checks/`는 검토 폴더 기준이다. 인덱스의 qwen과 internvl은 각각 초기 Qwen2.5-VL-7B와 InternVL2.5-8B다. 출력 경로는 근거 예측·보관 표이고 detail은 새 검산표다. 인덱스의 행 수는 실험 수가 아니다. 같은 응답에서 여러 대비와 민감도 행을 구성했다.

## 최초 검증과 실행 환경

Linux, Python 3.11.11, NumPy 1.26.4, Git 2.34.1, BLAS/OMP 1스레드. `Rscript` 미설치. [최초 실행 로그](checks/replay_summary.txt)에 순서·종료 코드·경과 시간을 남겼다. [replay.py](checks/replay.py)는 개인 경로에 Git archive로 임시 사본을 만들고 DEV에는 필요한 파일만, DIST에는 전체 기준 트리를 푼다. 기존 Git 객체는 읽기용으로 연결하고 출력은 임시 사본 안에만 쓴다.

| 작업 디렉터리 | 실제 명령 | 결과 |
|---|---|---|
| DEV 임시 사본 | `python -B followup_rel_4lang/method_dev/reports/paper/manuscript_tables.py --check` | 통과 |
| DEV 임시 사본 | `git cat-file -e 'e312f66fd906d40cb456f36c24887cb3caa161d9^{commit}'` | 통과 |
| DEV 임시 사본 | `python -B followup_rel_4lang/method_dev/reports/paper/manuscript_tables.py --check --replay` | 통과 |
| DIST 임시 사본 | `python reproduce.py` | 파일 152개와 표 검증 통과 |
| DEV, 읽기 전용 | `python -B followup_rel_4lang/method_dev/reports/phase_b/verify.py` | [두 주 비교 및 보정 재생 통과](checks/phase_b.log) |

이 통과는 배포 범위에 대한 것이다. 개별 행이 없는 과거 집계나 R 재적합을 보증하지 않는다. 모든 독립 재집계는 기존 결과에서 읽었다. 모델이나 API를 호출하지 않았다.

## 안전한 재검산

원본 검토 폴더를 보존하려면 아래처럼 DEV 바로 아래에 새 폴더를 만든다. 새 폴더에 검사용 코드, 로그와 CSV만 쓴다. Git 객체 3개, DEV와 형제 디렉터리의 DIST 작업 트리, 로컬 이미지/캐시/실행 원장이 그대로 있는 이 서버 기준이다. SQLite는 WAL을 검사한 뒤 read-only immutable로 연다. `python -O`를 사용하면 안 된다.

```bash
set -eu
cd "$(git rev-parse --show-toplevel)"
export TZ=Asia/Seoul OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
umask 077
audit=evidence_review_20261229
out=$(mktemp -d "$PWD/evidence_recheck_XXXXXXXX")
mkdir "$out/checks"
cp "$audit"/checks/*.py "$audit"/checks/search.sh "$out/checks/"
for step in replay controls orcf follow grids retrieval external extra provenance lineage screens flow index
do
    python -Bu "$out/checks/$step.py" > "$out/checks/$step.log" 2>&1
done
python -B followup_rel_4lang/method_dev/reports/phase_b/verify.py > "$out/checks/phase_b.log"
for f in "$audit"/*.csv
do
    cmp "$f" "$out/$(basename "$f")"
done
printf '%s\n' "$out"
```

동일한 환경에서만 바이트 비교를 사용한다. 다른 NumPy·Python·BLAS 빌드에서는 키·정답 정수·결정과 부동소수점 차이를 따로 비교한다. `B3_vector_banks.csv`가 참조하는 CPU 복원 은행은 DIST에 포함되지 않는다. 로컬 자원이 없는 경우 `replay.py`부터 실행하고, 해당 부분을 누락으로 처리한다. [search.sh](checks/search.sh)는 프로젝트의 로컬 ref·이력·파일명 검사 전용이다. 원격 검색은 자동화하지 않았다.

## 코드별 입력 사슬과 단위

- [공통 로더](checks/lib.py)는 기준 커밋에서 ls-tree와 cat-file로 blob을 읽고 Git LFS 포인터를 거부한다. ARC 키에서 공통 접두어를 뺐다. `git show "$ARC:followup_20261115_20261128/analysis_rstem6_20261118/analyze_rstem6.py"`처럼 확인할 수 있다. 로컬 파일은 명시적인 Path로 읽는다. 해제 SHA-256과 Git blob ID는 다르다.
- [controls.py](checks/controls.py)와 [provenance.py](checks/provenance.py)는 DEV `followup_rel_4lang/artifacts/new_models_expA_20261115/translation/work/`의 1차 T와 ARC `expA_translation_6lang_20261115/work/`, `model_expansion_20261116/vast4090b_frja/addon/followup_rel_6lang/b2_frja/expA6_all6_inputs/`의 비교 사본을 읽는다. Gemma 3 12B MLX 4-bit `86cc6a8dedbc456dd0e4af01a9d09f396f77e558`, mlx_lm 0.32.2, greedy 512다. retry와 BF16 파일은 배제했다. 6개 solver는 5,688+8,532행, InternVL2.5-8B만 14,220행 단일 파일이다. old 계약의 dataset과 T, new/full의 OR·T, A2 입력 해시와 저장 fingerprint, 렌더링 질문, 이미지 SHA, 정답 키를 연결했다. A2 입력 `rstem6_conditions.jsonl.gz` 해제 SHA-256은 `940ed67e5a54a2fc03ab1c5060d1e41a960416aabbb88640c83ac78d0b103351`이다. [모델별 원본 파일과 해시](A12_lineage.csv) · [재검산](checks/controls2.log)
- [orcf.py](checks/orcf.py)는 ARC `followup_rel_6lang/data/rel_all_366/conditions_6lang.jsonl.gz`(해제 SHA-256 `63101abfa53782b78d3f2d3c5b2d23264288e650822734fc75027d1159f731ed`), reference_mappings, DEV의 4언어 입력과 [실행별 results](A1_ORCF_lineage.csv)를 사용했다. ARC `analysis_6lang_20261116/out_<모델>_full6/results.json`의 원본 해시와 DIST `data/controls/orcf/`의 개별 정오도 대조한다. [실행 로그](checks/orcf3.log)
- [follow.py](checks/follow.py)는 DEV의 통합 라벨, 상자 원장과 DIST `data/followup/`에서 키를 통일한다. `cross_locale::…::q=en::gui=th`와 `…::en::th`를 같은 방향쌍으로 처리한다. DIST는 Phase B 전체 열 중 일부만 배포하므로 arm **이름**으로 정렬해 예측 튜플을 비교한다. 표준 MCQ는 배치 4, BF16, greedy, 최대 2토큰이며 O 및 재사용한 4행 배치까지 포함한다. 위치는 최대 64토큰이다. 최종 프롬프트 원문은 DIST `data/followup/summary.json → grounding_contract.prompt_template`, 실제 입력은 `ground.json.gz → texts`, MCQ는 `development_inputs.json.gz → questions`에 있다. 파일럿은 섞지 않았다. [로그](checks/follow2.log) · [추가 화면 검사](checks/screens.py)
- [grids.py](checks/grids.py)와 [extra.py](checks/extra.py)는 [실제 예측 경로](A3_B3_runs.csv)와 DIST·ARC 입력을 대조한다. `rows`는 하드웨어/코드별 행 수다. 같은 파일이 두 줄이면 generation/first_token은 파일 전체 정답 수라 한 번만 사용한다. [키·라벨 비교](checks/grids2.log) · [추가 비교](checks/extra2.log) · [중복·비용](checks/lineage.log)
- [retrieval.py](checks/retrieval.py)는 DIST `src/alignment/worker.py`의 후보 정리 및 결정 함수를 호출하고 [은행 7개](B3_vector_banks.csv)와 로컬 `mpr_gui_6x6_margin010_v1/journal.sqlite`로 확인한다. [출력 재생 로그](checks/retrieval.log)
- [external.py](checks/external.py)는 UGIF 두 사본과 geometry/로컬 items, VenusBench-GD 원문 응답, 과거 TT/CLP 및 L, P1 증분 응답을 읽는다. 11월 OT 파일은 M_S=O, M_H=T이고 L 파일은 M_S=L-D-S, M_H=L-D-H다. [실행 로그](checks/external3.log) · [과거 모델별 경로](B4_history.csv)
- [flow.py](checks/flow.py)와 [index.py](checks/index.py)는 위 파일을 합친다. [검증기](checks/verify.py)는 최종 검토 폴더에서 `python -B evidence_review_20261229/checks/verify.py`로 별도 실행한다. 누락된 4언어 원본 회수 시에만 `python -B evidence_review_20261229/checks/recover.py "$RECOVERED_FILE"`을 사용한다.

## 재표집 계약

모든 정확도 차이는 같은 키에서 답안 정오를 뺀다. 미파싱은 오답이다. O/R/C/F는 방향쌍 가중, 문항 군집, seed 42, 10,000회, 정렬한 부트스트랩 표본의 250번째·9,750번째 값과 양측 작은 꼬리 +1, 보관된 네 비교 Holm을 유지했다. O/T/R은 문항 내 평균 후 문항 균등, seed 20261113, 10,000회, 작은 꼬리에 1을 더하고 10,001로 나눠 양측화한 p와 모델별 두 비교 Holm이다. A2는 seed 20261109, 10,000회, 12자리 반올림 뒤 양측 작은 꼬리 비율, S·P·I에만 Holm이다. 과거 0은 historical 열에만 보존했다. 0회 꼬리는 해상도 밖이라는 뜻이며 원래 양측 비율의 최소 양수 단위는 0.0002다. 보정 p의 수치적 상한으로 해석하지 않는다.

신규 구간은 기본 seed 20261109, 10,000회, 2.5·97.5 백분위이며 다중 보정 전 탐색이다. B1은 두 과제를 동시에 문항별 재표집한다. B2와 B3는 방향쌍 가중, 문항 군집이다. Phase B 원래 두 주 비교만 문항 부호 반전 100,000회와 Holm을 사용한다. B3 기존 공통 표본은 다항 가중, 신규 표는 정수 인덱스를 사용해 두 구간을 모두 보존했다. UGIF와 Venus는 화면 SHA 군집이며 UGIF package 군집은 보조다. 정수 일치와 반올림 차이를 구별했다.

## R 적합이 필요할 경우

이번에는 Qwen3-VL-8B의 GLMM 빌더 입력 검증까지만 했다. 패키지 설치나 모형 재적합은 하지 않았다. R, lme4, emmeans, broom.mixed, digest, dplyr, MASS, readr, tibble, tidyr 및 해당 세션의 의존성이 갖춰져 있을 때만 아래 절차를 고려한다. [Qwen CSV 스트림 재확인](checks/table.log)에서도 2,195문항 79,020행, 66,057개 정답이 일치했다. 원문 입력 79,020행으로 2+5개, 같은 표의 REL 13,176행으로 3개 모형이다. 기존 완료 로그의 모델당 RQ1 약 4~8분, RQ2 74~161분, REL 약 1분은 당시 장비의 합산 적합 시간이며 현 서버 ETA는 아니다. 새 결과는 별도 적합으로 보관한다.

```bash
set -eu
cd "$(git rev-parse --show-toplevel)"
export TZ=Asia/Seoul OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
umask 077
run=$(mktemp -d "$PWD/qwen3_grid_cpu_XXXXXXXX")
r=../mpr-reproduction/analysis/glmm
a=annotation/rel_text_dependency
python -B evidence_review_20261229/checks/extra.py --table > "$run/qwen3.csv"
Rscript "$r/rq1_glmm.R" "$run/qwen3.csv" "$run/rq1_generation" generation_correct 1
Rscript "$r/rq2_glmm.R" "$run/qwen3.csv" "$run/rq2_generation_fast" generation_correct fast 1
Rscript "$r/rel_text_dependency_glmm.R" "$run/qwen3.csv" "$a/outputs/rel_annotations_integrated_366.csv" "$run/rel_text_dependency" generation_correct 1 "$a/data/pilot_manifest.json"
```

입력 생성은 `extra.py --table`의 표준 출력으로 보낼 수 있다. [진단·세션 경로](A3_fits.csv) 및 [기존 실행 로그 목록](A3_logs.csv)에서 중단 7개, 완료 표시가 없는 1개와 완료 15개를 구분했다. InternVL 두 계열 등은 `logs/par/`에 완료 기록이 있다. [검증 로그](checks/provenance.log)에서 전체 수를 확인할 수 있다.

## 검사 코드 개발 중의 실패

네 개 첫 명령은 모두 성공했다. 다음 기록은 후속 독립 검사 도중 발견한 입출력 형식 차이다. 실패를 실험 자체의 실패로 세지 않는다.

| 첫 로그 (로컬) | 원인과 수정 | 성공 |
|---|---|---|
| `controls.log` | OCR 키를 이미지 SHA 단독으로 조회했다. 이미지 SHA와 GUI 언어의 JSON 배열 해시로 수정했다. | [재검사](checks/controls2.log) |
| `follow.log` | 배포본과 개발본의 전체 열을 비교했다. 배포된 조건 이름별 튜플을 대조했다. | [재검사](checks/follow2.log) |
| `grids.log` | rel6new의 예측 캐시에는 pair_id가 없다. results로 조인하고 OT 조건을 해석했다. | [재검사](checks/grids2.log) |
| `external.log` | 4언어 TT/CLP와 6언어 키 범위가 달랐다. 원래 4언어와 중복 제외를 복원했다. 이후 UGIF 목록과 의미 문항 수도 분리했다. | [분모 수정](checks/external2.log) · [최종](checks/external3.log) |
| `extra.log` | 두 가지 pair_id 표기를 그대로 차집합 처리했다. 방향 표기를 통일하고 7개 차집합을 B2 제외 명단과 대조했다. | [재검사](checks/extra2.log) |
| `verify.log` | 여러 줄인 CSV 필드에서 최초 검사기가 줄바꿈을 제거했다. 줄바꿈을 보존해 읽은 결과 760개 응답 SHA-256이 전부 일치했다. 원본과 내보낸 CSV 내용은 바꾸지 않았다. [읽기 방식에 따른 차이](checks/newline.log)는 이 표의 455행으로 한정됐다. | [재검사](checks/verify2.log) |

[원본 회수 해시 검사](checks/recovery_guard.log)는 무관한 파일의 결합을 거부했다. 실제 누락본이 없으므로 정상 결합의 성공을 보고하지 않는다. [임시 경로 재생 검사](checks/roundtrip.py)는 각 단계 종료 코드와 CSV별 차이를 [재생 로그](checks/roundtrip.log)에 기록했다. [최종 검사](checks/deliverables.log)는 문서 링크, 인덱스, 주 비교, 분모, 미파싱 원문 해시를 확인한다.
