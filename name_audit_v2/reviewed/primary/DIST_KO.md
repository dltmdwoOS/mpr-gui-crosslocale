# 집필 및 재현 패키지 이관표

기준은 개발판 1380398, 분석 보관본 e312f66, 배포판 5213236이다. 이 표는 집필자가 나중에 반영할 때 필요한 대조 위치를 적는다. 원고, 배포판, 원격 브랜치는 수정하지 않았다. 줄 번호는 위 커밋 기준이다.

## 배포본 자체의 검산

[dist_trace.csv](dist_trace.csv)의 34행은 파일과 모델 조합이다. 하나의 입력을 여러 조건에서 사용하는 곳이 있어 행 숫자를 더한 값은 표본 수가 될 수 없다. 검산은 Git 객체에서 읽는 [release_map.py](../../release_map.py)로 했다.

- 7개 모델의 의존형 O/R/C/F는 예측이 남은 네 조건의 각 정오를, O/T/R은 방향과 조건별 정오를 대조했다. O/R/C/F의 InternVL3.5-8B는 FR 또는 JA가 있는 5,346개만 원시 대조할 수 있다. 구 배포판에서 합산한 3,576개는 집계치다.
- 자동 정렬 REL의 두 조건은 미파싱과 정오를 모두 대조했다. 빠진 원문을 추정해 채우지 않았다. 비교된 두 모델의 개발·후속에는 배포용 부분집합만 남았다. 배포본의 조건 이름 순서로 사영한 뒤, 같은 입력을 가리키는 번호를 남은 조건 중 최초의 순번으로 다시 매기면 답, 최초 토큰, 길이와 요청 동등성, 신규 추론 표지가 일치했다. 예를 들어 Qwen3-VL-8B 개발 20조건 중 배포한 11조건에는 보기만 바꾼 대조가 없다.
- 원본 정오에 이미 같은 명칭 대응 오류가 들어갈 수 있다. 배포판과 원본 간 대조는 복사 과정에서 생긴 차이를 찾는다. 원문·화면 검토에 따른 교정은 별도 검증이다. 진단 두 CSV의 무결성·키 검증, 단계별 위치 평가의 당시 원시 출력과 상자, UGIF의 화면 해시와 일곱 응답 비교도 분리했다.

## 집필용 자료에 반영할 위치

개발판의 기준 폴더는 `followup_rel_4lang/method_dev/reports`다. 구 원고 수치가 그대로 남아 있는 경로는 아래처럼 취급한다.

| 경로 및 줄 | 교정판에서 인용할 근거 | 본문·주석에서 구분할 것 |
|---|---|---|
| paper/TABLES.md 7, paper/README_KO.md 30 | [진단](../tables/glmm.csv) | 원자료 6×6의 일치 이득과 원문 제외·재채점 후 민감도. 두 초기 모델과 후속 실행을 구분한다. REL의 302/64는 동결된 기존 합의 분류다. 새로 독립적인 두 사람의 일치율을 측정한 기록은 없다. |
| paper/TABLES.md 16, rel_bridge/HISTORICAL_KO.md 5·21 | [실행별 비교](results_delta.csv), [공통 키 변화](sample_decomposition.csv) | 언어 수, 의존성, 개발·후속, 중복 보기 규칙, 쌍·문항 가중치를 표별로 공개한다. O/T/R은 지정된 구간의 출처 비교다. R에 넣은 대응 QA의 명칭이 실제 화면과 다를 수 있다. |
| rel_bridge/TAKEAWAYS_KO.md, rel_bridge/README_KO.md 73 | [비교별 분모](coverage.csv), [결과](results_delta.csv) | 후속 5조건은 같은 장비의 4행 배치 결과를 우선한다. 과거 O/T와 다른 실행의 R을 붙였던 확인 결과, 새 7모델 패널, 같은 슬롯에 재배정한 구입력을 각각 표시한다. 보기 차이에 정답이 포함되는지에 따른 분리는 사후적이다. |
| paper/TABLES.md 42·69·92, SELECTIVE_ALIGNMENT_FINAL_REPORT_KO.md 72·86 | [자동 REL](../tables/auto.csv.gz), [편집 대조](../tables/controls_auto.csv.gz) | V1은 수동 명칭을 입력에 쓰지 않는다. 구 실행의 독립 응답을 보존한다. 같은 답안을 재활용하는 라우터, 초기 LM 보기 번역, 동결된 V1을 합치지 않는다. |
| paper/TABLES.md 58, phase_b/README_KO.md | [위치와 객관식](../tables/linked.csv.gz), [공동 전환](../tables/joint_transitions.csv) | 짧은 기준 요소 표현과 전체 객관식은 다른 자극이다. 기준 요소 상자와 실제 정답 대상의 상자를 구별한다. 초기 O/R/C/F와 Phase B의 R은 같은 기호여도 실행이 다르다. |
| paper/TABLES.md 103·112, SELECTIVE_ALIGNMENT_FINAL_REPORT_KO.md 58 | [외부 관계](../tables/ugif.csv.gz), [외부 위치](../tables/venus.csv.gz), [전체 적용](../tables/capability.csv.gz) | 별도 GUI의 템플릿 문항, 공간 좌표 출력, 전체 차원의 분석 단위는 다르다. 비REL의 자동 적용 결과와 부정적 외부 결과도 남긴다. |
| paper/WRITING_KO.md 27·31, MANUSCRIPT_SCOPE_INTERNAL_KO.md 18·24 | [핵심 보고](REPORT_KO.md) | 초록·결론의 대표 수치를 같은 판으로 맞춘다. 자동 적용의 조건부 효과, 기존 표본 재사용, 명칭 대응 미결 및 화면 판정의 불확실성을 함께 적는다. |

## DIST를 별도 판으로 내보낼 때

1. 기존 `SHA256SUMS`, `configs/source_lock.json`, `data/`, `results/`와 테스트는 원판 재현 경로로 보존한다. 교정판에는 입력별 키·실행 계약·정답·필터·증거와 새 해시를 별도 이름으로 둔다. 총수만 바꾸면 비교가 어긋난다. `docs/PROTOCOL.md` 3·11·18·29와 `docs/RERUN.md` 5·32·62, `docs/START_KO.md`, `DATA.md`, `README.md`에 선택 경로와 재실행 범위를 표기한다.
2. `analysis/checks.py` 38·45·77·110, `analysis/glmm/rel_text_dependency_glmm.R` 54–59·107–118의 완전교차 검사는 원판에서만 유효하다. 보정 분석은 유지한 키의 방향 수와 문항별 가중을 검증한다. `data/diagnosis/annotations.csv`의 합의 라벨을 변경하지 않는다. `results/glmm`은 초기 두 모형만 보관한 판임을 구분한다.
3. `analysis/checks.py` 68–104와 `analysis/evidence.py` 14–38의 8,922·4,736·158 하드코딩, 레거시 합산을 교정판에 복사하지 않는다. `data/controls`에 O/R/C/F 의존·비의존, O/T/R, 본문·보기, 후속 교차를 서로 다른 표로 내보낸다. MLX와 체크포인트, 이름 순서, 첫 시도와 재시도를 기록한다. `configs/translation_prompts.json`만으로 이름 목록의 동일성을 보증할 수 없다.
4. `analysis/evidence.py` 61–111의 13,176·11,676·10,947·6,200, `analysis/followup.py` 62·108과 `tools/ground.py` 64의 4,740·6,200·1,896을 버전별 키 집합과 비교한다. 원본·교정판·양쪽 교집합을 재현하게 한다. 보존된 `data/rel/paired.csv.gz`의 정오만으로 키가 바뀐 행을 재채점할 수 없다. 실제 예측 문자를 같이 내보내야 한다. `data/followup`은 빠진 두 번째 위치 모델과 보기 편집 조건을 추가할 때 조건명·별칭을 다시 검증한다.
5. `analysis/tables.py` 47–65의 표시용 고정 분모와 위치 적중률 계산을 확인한 후 `results/evidence.json`, `results/tables.md`, `results/by_dimension.csv`, `results/original_provenance.json` 및 체크섬을 같은 판으로 함께 생성한다. `tests/test_score.py`와 `tests/test_alignment.py`가 확인하지 않는 역할 역전, 부분 이름, 보기 순열, 동일 입력 분기, 재개와 캐시 오염을 검수판의 회귀 테스트로 보충한다. UGIF 검사는 기존 2,664개와 104개 화면 단위를 유지한다.
6. [확정판 검산](REPLAY.md)에서 배포할 입력·원시 예측·분석 범위를 재선택하고, 재배포 허용 범위를 확인한 뒤 새 패키지로 분리한다. 원본 이미지, 인증키, 사용자 경로, 모델 파일은 수록하지 않는다. 여기서는 원격 배포를 하지 않았다.
