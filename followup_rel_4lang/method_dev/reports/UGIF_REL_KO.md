# UGIF 파생 GUI 관계 추론 평가 v1

[Google UGIF](https://github.com/google-research/google-research/tree/master/ugif)의 test 화면과 APK 번역 필드로 구성한 자동 생성 MCQ다. UGIF 공식 instruction following 점수와 직접 비교할 수 없다. 원본 test 265개 과제와 보존한 의미 문항 수를 구분한다. 결과를 보기 전에 아래 규칙을 고정한다.

## 모집단과 개입

- 영어 화면을 고정한다. FR, JA, RU, TH, ZH 질문에서 기준 항목의 이름을 영어 화면 문자열로 맞춘다. APK의 해당 언어 이름이 비어 있거나 영어와 같은 경우를 빼므로 실제 이름 차이가 있는 조건에 한정된다. 질문 언어별 모집단이 다를 수 있어 다섯 언어 공통 부분집합도 함께 집계한다.
- XML의 보이는 text와 UI 객체 문자열·상자가 동일해야 한다. 접근성 설명만 있는 요소, 비밀번호, 시스템 바, summary, 말줄임, 중복, 경계 근처의 항목 등을 거른다. 같은 앱·resource ID·class·왼쪽 좌표의 겹치지 않는 세로 목록을 쓴다. 같은 앱의 동일한 순서·이름 목록은 처음 사용한 것만 남긴다. MPR의 동결된 OCR 입력과 UGIF의 이미지 바이트 SHA-256을 비교한다. 재인코딩이나 유사 화면, 같은 앱의 재등장은 남을 수 있다.
- 5개 이상 항목에서 기준보다 위 또는 아래에 가장 가까운 보기를 묻는다. 6개 이상이면 두 기준 사이의 보기도 구성한다. 기준을 보기에서 제외하고 나머지 중 정답 하나와 다른 보기 세 개를 고른다. 정답은 상자 중심으로 재검산한다. 목록별·관계별 최대 한 문항이며 언어와 인용 여부만 바꾼다. 보기는 영어로 고정하고 언어별 순열도 동일하게 유지한다.
- 별도 번역 모델로 평가 문항을 만들지 않는다. 문장 틀과 APK 번역은 사람이 검수한 자연 질문과 다르다. XML과 실제 표시의 차이, 앱별 집중도와 보기만으로 풀리는 정도를 공개한다. 조립된 문제의 정답은 객관적이지만 모든 문항의 text dependency가 보장되지는 않는다.
- 원문 O, 동결 V1, 동일 자동 추출 후 화면 없는 Gemma 번역 T, 인용구 추출 후 같은 정렬, APK 기반 기준 치환 R, 영어 질문 Matched, 참조명을 [1] 및 [2]로 가린 Masked를 비교한다. Masked는 보기나 목록 순서만으로 가능한 추측을 점검한다. R과 Matched는 진단 조건이다. Matched는 같은 영어 문제를 해당 언어별 비교에 반복 연결한다.
- 원문과 V1의 생성 정답률 차이가 주 비교다. Qwen3-VL-8B를 우선 보고하고 InternVL3.5-4B를 별도 재현으로 본다. 화면별로 묶어 10,000회 paired bootstrap, seed 20261109, 보정 전 95% 구간을 산출한다. 미파싱은 오답이다. 부가 비교는 탐색적이다. 화면 수가 적거나 앱이 편중되면 기술 통계로만 해석한다.

## 실행

저장소 루트에서 bash 01_code/scripts/run_ugif_rel.sh 뒤에 아래 인자를 붙인다.

| 인자 | 동작 |
|---|---|
| check | 환경과 첫 과제의 데이터 생성 검사. 최초 약 16 MiB를 받아 이어받기에 사용 |
| data | 공식 압축 파일 약 4.05 GB 이어받기, 체크섬 확인, test 구성, OCR 작업 등록 |
| prepare | check와 data 후 PP-OCRv5 Mobile, Gemma 3 12B BF16, LaBSE 순서로 전체 입력 동결 |
| solve | 입력 검증 후 Qwen3-VL-8B, InternVL3.5-4B 순서로 각각 7조건 추론 및 채점 |
| score | 두 모델의 저장된 응답 재채점 |
| all | prepare와 solve 순서로 실행 |

동일 명령 재실행 시 다운로드는 바이트 단위, OCR과 Gemma는 완료 레코드 단위, solver는 순서까지 같은 최대 4개 입력 배치 단위로 재사용한다. 데이터 생성과 미완료 LaBSE 인코딩은 다시 시작할 수 있다. 개인 HF 캐시에 이미 존재한 모델은 유지하고 이 실행이 생성한 전용 모델 캐시만 공통 checkpoint 관리 코드가 단계 성공 후 정리한다. 입력·코드·환경 계약이 달라진 상태로 이어서 쓰지 않는다.

## 산출물 읽기

실행 출력은 method_dev의 artifacts/ugif_v1 아래에 생성한다. sample은 단일 과제 검사 전용이다. dataset.json의 screens, semantic_questions, rows를 별도로 보고한다. alignment.json의 found/needed는 원문 이름 추출 재현율, available/needed는 정규화된 OCR 포함률, top1/eligible은 추출 및 후보 존재 조건부 검색 성공률, correct/applied는 적용한 치환의 기준 이름 일치율, exact/rows는 R과 본문 완전 일치율이다. applied에는 비정답 참조 추출에 대한 치환도 들어간다. 분모가 0이면 해당 비율은 미정이다. 각 모델의 results.json에 정확도, 미파싱, 회복·손실, 효과 구간을 기록하며 outcomes.jsonl.gz에 행별 정답과 예측을 보관한다.
