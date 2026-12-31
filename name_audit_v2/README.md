# 다국어 GUI 명칭 검수와 재실험

**먼저 [결과 보고서](reviewed/primary/REPORT_KO.md)와 [검산 방법](reviewed/primary/REPLAY.md)을 읽는다.** 명칭의 뜻이 바뀌거나 일부가 잘린 실험 입력, 원문과 화면의 차이, 정답과 위치 상자 문제, 자동 편집 실패를 구분한다. 검수판 번호는 2.4.1이다. 자동 방법 이름 V1은 모든 버전에서 같은 정책이다.

## 어떤 파일을 읽을까

[검수 판단·분모 해설](reviewed/primary/DECISIONS_KO.md)은 원문과 명칭의 변화, 번역 재생과 근거 수준을 설명한다.

| 질문 | 파일 |
|---|---|
| 처음 제보된 312방향 이외에 발견한 오류는 무엇인가 | [후보 목록과 나머지 문항의 판정 및 성능 변화](reviewed/primary/CANDIDATES_KO.md) |
| 모델마다 실제로 몇 번 풀었는가 | [조건별 입력·중복·호출 대조](reviewed/primary/EXECUTION_KO.md) |
| 언어 일치 이득과 화면 글자 의존성 효과가 유지되는가 | [진단 모형과 민감도](reviewed/primary/DIAGNOSIS_KO.md) |
| 명칭 수정, 정답 교정, 분석 대상 변화의 기여가 어떻게 다른가 | [동일 장비 비교](reviewed/primary/CONTROL_RESULTS_KO.md) |
| 본문과 보기 중 어디에 쓰인 표현의 출처가 중요한가 | [후속 5조건](reviewed/primary/FACTORIAL_KO.md) |
| 자동 편집과 기준 요소 위치 식별은 어떻게 바뀌었나 | [자동 정렬과 적용 범위](reviewed/primary/AUTOMATIC_KO.md) |
| 초기 4언어·별도 112문항·번역 예비 실험은 어디서 확인할까 | [보조 실험의 독립 표](reviewed/primary/SUPPLEMENT_KO.md) |
| 원문, R, T, C의 실제 차이는 무엇인가 | [정상 사례와 오류 사례](reviewed/primary/CASES_KO.md), [사례 출력](cases.py) |
| 모든 실험에서 확인한 범위와 빠진 것은 무엇인가 | [실행·조건별 실재와 누락](reviewed/primary/coverage.csv) |
| 검수 판단은 어디에 있는가 | [13,176개 이론 방향](reviewed/primary/audit.jsonl), [문항별 여섯 언어와 각 필드](reviewed/primary/items24.jsonl), [원문과 화면](reviewed/source_checks.csv) |
| 어떤 순서로 이름이 나타나는가 | [문장과 의미역](reviewed/primary/role_frames.csv.gz), [명칭별 이전·이후 위치와 A1 주소](reviewed/primary/role_index.csv.gz) |
| 보류와 교정은 어떻게 구분했는가 | [추가 확인 목록](reviewed/primary/review_pending.csv), [인용 표현 21개](reviewed/primary/QUOTES_KO.md), [명칭 패치](reviewed/primary/patches.jsonl), [보기 순열의 별도 민감도](reviewed/choice_identity.csv) |
| 어떤 변경이 어떤 호출에 닿았는가 | [변경별 영향](reviewed/primary/impact.csv), [입력·묶음 추적](reviewed/primary/trace/), [실행 계획](reviewed/primary/rerun_plan.json), [실행 기록](reviewed/primary/execution.csv) |
| 구 원고와 배포본의 어떤 파일에 반영할까 | [집필 및 이관표](reviewed/primary/DIST_KO.md), [배포본 대조](reviewed/primary/dist_trace.csv) |
| 주요 차이를 한 화면에서 확인하려면 | [검수 전후 대조](reviewed/primary/compare.html) · 파일을 내려받아 로컬 브라우저에서 연다. |
| 수치가 왜 달라졌는가 | [비교 결과](reviewed/primary/results_delta.csv), [표본과 같은 문항 내 변화 분리](reviewed/primary/sample_decomposition.csv), [상세 표](reviewed/tables/) |
| 독립 검산에 쓰인 기록은 무엇인가 | [입력과 응답 증거](reviewed/predictions/), [추론용 입력 묶음](reviewed/resume/), [처음 검산한 32개 표](v1_checks.csv), [확장 재집계 39개 표](reviewed/primary/archive_replay.csv) |

확정판 파일은 **reviewed/primary**에 모았다. 이 디렉터리의 상위에 있는 동명 파일은 검수 진행 중 기록이다. 루트는 2.3, reviewed는 2.4의 패치를 보존한다. 중간 판의 결과를 확정판과 합산하지 않는다. 원래 실험을 가리키는 v1과 교정판 v2, 자동 본문 정렬 V1을 따로 읽는다.

## 재검증 단위

- 같은 키는 같은 원 질문 문항과 질문 언어, 화면 언어를 뜻한다. 키에 구분 기호가 이미 들어 있으므로 오른쪽에서 두 번 분리한다. 매핑 번호는 0부터 시작하고 패치 번호와 CSV 레코드 번호는 1부터 센다. CSV 헤더가 첫 레코드다.
- [동결 시점 기록](LOG_KO.md), [판정 규칙](PROTOCOL_KO.md), [화면 재검토](CROSSCHECK_KO.md), [구간과 생략 판정](REVISION_KO.md), [추가 후보 검사](RESIDUAL_KO.md), [원래 배치 대조](CONTROL_KO.md), [별도 GPU 패널](PANEL_KO.md), [보류 민감도](SENSITIVITY_KO.md)를 날짜 순으로 확인한다. 수치와 입력 개수는 해당 단계의 값이다.
- 원본 질문과 화면은 별도 검증했고 분모와 채점용 키만 따로 관리한다. 수동 참조명 정보는 통제 실험에만 입력했다. 자동 정렬의 매칭, 점수차, OCR, 추출기는 변경하지 않았다.
- 화면을 검수한 주체는 Codex다. 새 사람이 참여한 합의 검수로 인용할 수 없다. 병렬 질문의 명칭은 실제 화면 레이블의 대리값이다. 식별 가능한 기호와 구간에 대한 검증에도 동일 위젯 여부를 보장하기 어려운 경우가 남는다.
- DEV, ARC, DIST 기준은 [검산 방법](reviewed/primary/REPLAY.md)에 있다. 원본 이미지, 모델, 연구자 환경의 로컬 데이터베이스, 개인 캐시와 로그는 배포에 포함하지 않는다. work는 이 연구자의 재개 공간이며 Git에서 제외한다.
