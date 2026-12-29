# 미회수 원본과 추가 계산의 경계

2026-12-29 KST. **현재 판정 범위로 논문을 쓰는 데 필요한 신규 GPU 추론은 0건이다.** 다음은 주장의 범위를 넓히거나 보관 공백을 해결할 경우의 순서다. 새 계산으로 과거의 응답이나 주석 과정을 복원했다고 쓰지 않는다.

## 먼저 요청한 두 자료

11월 분석을 진행한 Mac 또는 그 백업의 연구 폴더 기준이다. 당시 스크립트가 가리키는 경로이며 실제 보존 여부는 확인되지 않았다.

1. `internvl35_prep/results_internvl35_20261109/full_rel/results.jsonl` 또는 gzip 사본. DEV의 `followup_rel_4lang/artifacts/new_models_expA_20261115/analysis/newmodels_20261114/run_frozen_analysis.py` 35행에 나온다. 회수 전에는 InternVL3.5-8B의 6언어 O/R/C/F 통합 점추정치만 쓰고 결합 신뢰구간과 상호작용은 보류한다.
2. `analysis_internvl35_6x6_20261112/`의 `run.sh`, `derived/`, `results/`, `logs/`. ARC의 `analysis_6x6_rest_20261122/run_textdep.sh` 2·5행에서 분석 폴더와 스크립트를 확인했다. 79,020행 입력이 따로 있다면 실행 스크립트의 입력 경로를 따른다. 6×6 GLMM 본문은 초기 두 모델로 한정한다. 이 폴더만으로 후속 7모델 전체의 재현 여부를 확정할 수 없다.

## 백업 탐색 범위

[Git 객체·이력·로컬 파일 탐색](checks/search.sh)과 [원격 비교](checks/remote.log)를 구분했다. DEV·ARC·DIST 모두 원격 기준과 일치한다. ARC는 같은 저장소의 과거 트리다. 현재 체크아웃에서 안 보이던 분석을 Git 객체에서 직접 읽었다. 개발·배포 작업 트리, 프로젝트 관련 사용자 캐시와 `../mpr-router-study`, 압축된 실행·SQLite와 Git 전체 참조를 조사했다. `.cache/mpr-heldout-audit.*`의 부분 사본도 확인했다. Google Drive의 접근 가능한 범위에서 관련 파일명 검색 결과는 0건이었다. 외장 디스크나 접근 권한이 없는 저장소는 검증 대상에 포함할 수 없다.

- ARC `README_KO.md`가 Git에서 제외한 **server_archive_20261121 (19GB)**를 명시한다. `method_6lang_fixedL_20261125/heldout_prep/PIPELINE_MAP.md`에서 `server_archive_20261121/B_vast4090b/mpr-minicpm/followup_rel_4lang/` 및 `B_vast4090b/method6_work/`가 나온다. 이 백업 계열에서 아래 파일명을 우선 찾는다. 그 안에 있을 것이라는 추정과 실제 존재는 구별한다. 11월 21일 이후 실행은 더 뒤의 백업도 필요하다.
- 개인 루트의 `Get-B200Backup.ps1`에 `02-mpr.tar.zst`, `mpr-gui-crosslocale.bundle`, `mpr.paths`가 적혀 있다. 해당 보관 파일 자체는 이 서버의 프로젝트 경로에서 확인되지 않았다. 백업을 받을 경우 우선 경로 목록을 검색하고, 필요한 실행 단위만 읽는다. bundle에는 커밋에서 빠진 비추적 파일이 없을 수 있다. 공개 저장소나 원본 디렉터리로 가져오지 않는다.

## 1. InternVL3.5-8B의 4언어 O/R/C/F

**부분 회수.** ARC `analysis_6lang_20261116/out_internvl35_8b_full6/provenance_rel_rows.csv.gz`에는 기존 23,424행의 입력 ID와 실행 지문이 있으나 개별 정오가 없다. DEV `followup_rel_4lang/rstem_ropts_inputs/reference_internvl35_20261109_OR.jsonl`은 O/R 1,896쌍, 3,792행만 제공한다. 구 4언어 GLMM의 `internvl_model.rds`는 `followup_rel_4lang/analysis/prepare_glmm.py`가 가리키는 InternVL2.5용이다. 3.5로 대체할 수 없다. ARC의 rel6new 사본 두 개는 내용 해시가 같다. [중복 경로](A12_copies.csv) 및 [후보 11개 해시 검사](checks/provenance.log) 참조.

요청할 원본은 11월 9일경 `vast4090b`의 4언어 `full/results.jsonl`, `full_rel/results.jsonl` 또는 `rel_full/results.jsonl` 및 gzip 사본, 같은 디렉터리의 계약·예측·로그다. 폴더 이름보다 아래 값으로 판정한다.

| 확인 필드 | 값 |
|---|---|
| 분석이 기록한 압축 해제 후 원본 SHA-256 | `e4d2715b024e6ec7c2b18e44f78f43f2bb5178218a04b720230676bc176d03dd` |
| experiment_fingerprint | `02a7b013bf869e422c43bd44579b513a600b8aafe68f0b973c2d4b9a015bc77a` |
| 입력 conditions_4lang SHA-256 | `e5aa6cd0c426cc648322c8c7702b1b6985fddb09ad895d70a85d86c6a3de38ce` |
| DEV 보존 계약 | `followup_rel_4lang/rstem_ropts_inputs/run_contract_internvl35_rel_20261109.json` |

회수하면 [검증기](checks/recover.py)에 개인 루트 안의 파일 경로를 한 개 전달한다. 실제 원본이 없어 성공 경로는 미실행이다. 불일치하면 결합을 중단한다. 같은 레코드라도 재직렬화되어 해시가 다르면 별도 출처 증명이 필요하다. 일치하면 23,424개 키, 3,576개 묶음과 5,346개 비중복 묶음, 저장된 추정치와 CI를 점검하고 탐색 상호작용을 계산한다. 원본 없이 결합 구간을 쓰지 않는다.

새 실험으로 공백에 해당하는 입력을 채우려면 3,576×4=14,304 조건 행을 계획한다. 네 조건과 방향을 모두 갖춘 별도 단일 실행이 필요하면 8,922×4=35,688행이다. 재사용 전 상한이다. 과거 로그 재현을 보장하지 않으므로 현재는 집계 점추정만 권장한다.

## 2. 전체 6×6과 자동 REL 원문

- **Qwen3-VL-8B** DEV `followup_rel_4lang/artifacts/qwen3_single4090_20261107/`에 `full_6x6.jsonl.gz`, `full_6x6.jsonl.contract.json.gz`, 계획·요약과 `logs/full_6x6.log.gz`가 있다. JSONL 해제 SHA-256은 `751ea2114d18654d39bcb3ae24409d89ed7a558aa9a0905c79a26f31d9cefc94`다. 79,020행을 기존 GLMM 테이블 빌더로 메모리에서 검증했다. 추론 0건. 분석 원물이 없으면 [CPU 재적합 절차](REPLAY.md)를 이용할 수 있다.
- **InternVL3.5-8B** ARC의 rel6new, 11월 OT, rstem6의 O를 연결해 REL 11,676개를 확보했다. 경로는 [세 원천](A3_B3_runs.csv)의 O subset이다. 기존 4언어 참조 사본과 구·신 O/T/R도 추가 키가 0이었다. `reference_internvl35_20261109_OR.jsonl`만으로는 채울 수 없다. `6x6_internvl35_8b/full_6x6.jsonl[.gz]`, `full_6x6.jsonl.contract.json[.gz]`, `logs/full_6x6.log[.gz]`, `internvl35_8b_glmm.csv.gz`와 런 매니페스트를 요청한다. 모델 리비전 `9bb6a56ad9cc69db95e2d4eeb15a52bbcac4ef79`과 2,195×36개의 키·정답을 확인해야 한다. 미발견 실행의 파일 해시는 알 수 없다.
- **목표에 따른 대안** — [누락 ID](B3_O_missing.csv) 중 불일치 전체를 채우는 최소 O는 33개, REL 전체는 1,500개다. 이 중 1,467개는 언어 일치, 33개는 불일치다. IV35의 단일 실행 GLMM에는 79,020개의 O가 필요하다. 서로 다른 과거 실행의 REL을 이어 붙인 경우 키 차집합은 65,844+1,500=67,344개다. 런과 과제가 엮이므로 이를 동질적인 한 실행으로 취급하지 않는다. 기존 공통 10,947쌍 결과로 충분하면 추가 계산하지 않는다.
- **두 모델의 GLMM** — ARC `analysis_6x6_rest_20261122/{derived,results,logs,logs/par}`와 `analysis_uitars_6x6_20261116`, DEV `01_code/results/analysis`, DIST `data/diagnosis`와 Git 이력을 확인했다. 두 8B 모델 폴더의 `rq1_adjusted_concordance_bonus_generation_correct.csv`, `rq2_concordance_bonus_by_dimension_generation_correct.csv`, `rel_textdep_probability_did_generation_correct.csv`, 같은 폴더의 진단·session·RDS·실행 로그가 필요하다. 초기 2개 모델의 해당 RDS도 별도 요청 대상이다. 초기 결과표와 후속 5개 분석을 구분하면 현재 범위에서 R 재실행은 불필요하다.

비용은 4090, InternVL3.5-8B, 배치 1, rel6new의 재사용을 제외한 runtime_ms 26,057개 평균 **0.754초/건**을 단순 적용했다. [계산 로그](checks/lineage.log) 기준 33건 약 25초, 1,500건 약 19분, 14,304행 약 3시간, 35,688행 약 7.5시간, 79,020행 약 16.6시간이다. 선택지별 대안이고 합산하지 않는다. 장치·해상도·과제별 차이, 준비와 적재 시간은 제외했다. 비용 단가가 없어 금액은 추정하지 않았다.

## 3. 합의 전 라벨과 실화면 검수

DEV `annotation/rel_text_dependency/outputs/`에는 통합 CSV만 남았다. DIST도 같은 판정의 사본이다. `rel-annotation-ui`를 포함한 접근 가능한 Git 이력과 작업 디렉터리에서 **독립 판정 2벌과 재판정 이력**을 회수하지 못했다. 각 주석자의 해당 시점 `rel_text_dependency.sqlite3` 및 당시 WAL 존재 시 일관된 백업, `rel_pilot_annotator_*.csv`, `agreement_summary.json`, `disagreements.csv`, 지침 버전과 합의 규칙이 다음 탐색 대상이다. 개인 메모는 필요 없다. 매니페스트 SHA-256 `fa8f6ea6393dd5ecb60740a83bff2e50bd18934771e673d744d98e798b5af4f1`과 문항 키로 맞춘 뒤 합의 전 독립 공통분만 비교한다. 추론이나 자동 재분류로 과거 주석자 간 일치율을 대신할 수 없다.

실화면 동일 위젯 주장을 위해서는 [4,284개 중복 제거 ID](A1_widget_review_ids.csv)별 정확한 이미지 SHA, 언어, 필드, 참조 ID와 실제 화면 요소의 대응 감사 자료가 필요하다. 기존 매핑 감사와 상자 감사로 전 범위를 입증할 수 없다. 별도 검수가 없으면 병렬 표현 및 OCR 문자열 포함률로 한정한다. 총체적 전수 일치 주장에는 4,284개 모두가 필요하다. 신규 사람 판정이나 모델 주석은 생성하지 않았다.

## 4. 검색 재생 공백

[벡터 은행](B3_vector_banks.csv) 마지막 파일은 `../mpr-router-study/routing_loop/runs/20261229_171711_174428_full_trace_inputs/missing.npz`다. SHA-256 `0f8f2cf443fc9fad4db4d0ffe690258f3f5b20ba8316baef958a5f521f706e01`, 기존 CPU 계산 1,266문자열 중 필요한 34개를 활용했다. 당시 원 캐시와 비트 동일성은 확인 불가다. [점수 누락 쌍](B3_recovered.csv)별로 결정까지 검증했으므로 방법 실행을 다시 할 필요가 없다. 이 보완은 독립 DIST 배포본에는 들어 있지 않다.
