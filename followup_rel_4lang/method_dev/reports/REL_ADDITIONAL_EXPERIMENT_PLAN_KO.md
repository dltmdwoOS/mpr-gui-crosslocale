# REL 후속 실험 확정안

2026-12-04 · 동결된 본문 정렬의 타당성 검증

현재 방법은 Gemma 3 12B 본문 추출, PP-OCRv5 Mobile, LaBSE 1·2위 점수차 0.10, 코드 치환이다. 이 방법을 고정한 상태에서 대조군과 구성요소 제거 결과를 평가한다. 독립 benchmark의 입력과 설정도 결과를 보기 전에 잠근다. 외부 연구 baseline은 별도 캠페인으로 먼저 진행한다. [기존 최종 결과](SELECTIVE_ALIGNMENT_FINAL_REPORT_KO.md), [QGO 별도 평가](QGO_MPR_GUI_PROTOCOL_KO.md)

## 데이터와 모델

| 목적 | 입력 | 풀이 모델 |
| --- | --- | --- |
| 통제 baseline | 관찰 이력이 있는 기존 held-out 208문항·6,200개 언어 불일치 쌍 | Qwen3-VL-8B, InternVL3.5-4B |
| 구성요소 비교 | Text-dependent 개발 158문항·4,740쌍 | Qwen3-VL-8B 전체, InternVL3.5-4B 핵심 대비 |
| 독립 검증 | 새 앱·화면의 4언어 약 330문항, 완전 교차 시 불일치 3,960쌍 | 같은 대표 모델 2개 |
| 언어별·의존성별 분석 | 이미 저장된 7개 모델의 전체 REL 및 기존 held-out 예측 | 예측 재사용 |

독립 검증은 EN·ZH·TH·RU를 우선하고 문항의 약 2/3를 text-dependent로 구성한다. 원문 범위, 화면 표기, bbox, 정답, 의존성을 함께 주석한다. 기존 4언어 쌍으로 추정한 분산에서 1.5%p 차이를 80% 검정력으로 탐지하는 데 약 298~328문항이 필요한 근사치가 나왔다. 1%p 차이에는 약 670~740문항이 필요하다. 앱 내 상관과 새 도메인의 분산에 따라 다시 계산한다.

## 논문에 넣을 우선 비교

| 분야 | 조건 | 통제 |
| --- | --- | --- |
| Baseline | O, Proposed, T-stem-auto, Stem-Translate-GUI, Full-Translate-GUI, OCR-Augmented, Retrieved Hint | 같은 화면, 동일 모델·생성 계약, 기존 6,200쌍 |
| T-stem-auto 보조 | Proposed가 바꾼 위치에만 화면 없는 번역을 적용 | 같은 자동 추출과 같은 치환 위치에서 출력 문자열 효과를 확인. 번역 모델에 OCR을 주지 않는다. |
| A1 Margin | 0, 0.05, 0.10, 0.15, 0.20 | 동점 보류 유지. 구현에서 `margin=0.0`과 `None`의 동작이 다르다. |
| A2 추출 | 따옴표 규칙, Qwen3-8B, Gemma 3 12B | 입력·이름 문자열 목록·파싱·재시도·위치 검사를 통일. 인용·비인용을 분리한다. |
| A3 Matcher | LaBSE, multilingual-e5-base, BGE-M3 | 동일 inventory에서 무마진 Top-1을 진단. 풀이는 문항 단위 fold 밖에서 실제 치환율을 맞춘 기준으로 비교한다. |
| A4 OCR | PP-OCRv5 Mobile, PP-OCRv6/v5 조합 | 두 조건만 downstream 평가. EasyOCR을 포함한 세 방식은 후보 포함률과 편집 품질을 먼저 집계한다. |
| 모델 간 재검증 | 무마진 vs 0.10, 따옴표 vs Gemma, BGE-M3 vs LaBSE | InternVL3.5-4B에서 세 대비를 사전 고정한다. |
| 독립 평가 | O, T-stem-auto, Retrieved Hint, Proposed | 같은 새 문항으로 평가한다. |

T-stem-auto는 동일한 자동 추출 결과를 공유한다. 전체 본문 번역은 보기를 유지하고 전체 문항 번역은 A–D를 검증한다. Retrieved Hint에는 Proposed가 실제 적용한 대응만 들어간다. OCR-Augmented에는 보관된 전체 후보를 고정된 순서와 길이 정책으로 제공해 잘린 후보를 집계한다.

추가 실행은 결과표와 구분한다. 영어 전체 번역과 직접 VLM 편집은 부록 후보이며, 번역 후 문자열 matching과 OCR 후보를 고르는 LM은 matcher 대체 실험과 중복 실행하지 않는다. 본문·보기 factorial에서는 본문 편집을 고정하고 보기 추출·편집을 독립 생성한다. 검증 규칙 제거는 실제 처리가 바뀌는 사례만 보며 위치 모호성에는 대체 정책을 명시한다. Gemma 3 4B, XT-VQA, ScreenSpot은 각각 경량화와 범위 확장이 별도 질문이 될 때 평가한다.

## 지표와 확인한 재사용 규모

생성 A–D 정확도와 정답↔오답 전환을 저장한다. 차이는 쌍 단위로 구하고 `parallel_id` 단위 10,000회 paired bootstrap을 사용한다. Alignment는 실제 치환율과 치환 정확도, 추출 누락, 검증 실패를 구분한다. 병렬 참조와 화면 검수 결과를 각각 보존한다. 언어별 분석은 질문·GUI를 구분하고, 30방향의 개별 검정에는 다중비교를 고려한다.

- 기존 전체 REL에서 dependent−independent 효과 차이는 Qwen3-VL-8B **+1.93%p [0.50, 3.41]**, InternVL3.5-4B **+1.55%p [0.31, 2.79]**였다. Qwen3-VL-8B의 불일치 쌍 효과는 Thai GUI **+6.67%p**, 나머지 **+0.04%p**였다. InternVL3.5-4B에서는 각각 **−0.27%p**, **+2.17%p**였다. 기존 208문항은 전체 REL과 일부 겹친다.
- 본문 추출·OCR 캐시가 개발 4,740쌍과 기존 held-out 6,200쌍 모두에 연결된다. 저장된 임베딩으로 개발 4,650쌍의 margin 0.10 입력을 정확히 재현했다. 네 대체 margin에서 새로 생기는 서로 다른 입력은 **1,900개**였고, 나머지 90쌍에 필요한 임베딩은 고유 문자열 24개였다. 실제 GPU 배치 수는 입력을 잠근 뒤 센다.
- 화면 검수는 약 480개 참조 표현을 층화하고, 추출이 비어 있는 문항도 별도 표본으로 넣는다. 풀이 정오를 가린 상태에서 검수하고 모집단 비율에는 표본 가중치를 적용한다. Gold Span·Inventory·Match 대체와 wrong-referent control은 같은 검수 표본에서 후속 평가한다.
- 기본 MPR-GUI 계획 규모는 중복 제거 전 **153,160행**이다. Held-out 7조건·2모델 86,800행, Qwen3-VL-8B 대체 ablation 42,660행, InternVL3.5-4B 핵심 ablation 14,220행, 개발셋 Proposed·2모델 9,480행이다. 동일 위치 B1 보조 조건과 독립 데이터는 별도다.

## 순차 실행과 저장공간

1. 기존 입력·화면·추출 및 OCR 캐시를 검증한다. 기존 이미지 번들을 한 벌 공유한다.
2. Gemma에서 필요한 번역 조건을 모두 만들고 출력 검증 후 이번에 받은 가중치를 정리한다. Qwen3-8B로 추출 대조군을 만들고 같은 절차를 수행한다. 임베딩은 부족한 문자열만 모델별로 계산한다. 개인 HF Hub에서 동시에 필요한 전처리 모델 한 개만 다운로드한다.
3. 전처리를 끝낸 뒤 조건별 질문·화면 해시·보기·정답·배치 슬롯을 잠근다. 동일한 실행 계약에서 **네 슬롯 전부**의 입력이 일치하는 배치만 재사용한다. 한 슬롯이라도 다르면 같은 네 슬롯을 해당 조건으로 평가한다. 가장 긴 OCR 프롬프트를 batch 4에서 먼저 확인한다.
4. Qwen3-VL-8B를 내려받아 배정된 조건을 모두 처리한다. 성공 행 수·실패·집계를 확인한 뒤 이번에 받은 가중치를 정리한다. 그 뒤 InternVL3.5-4B를 같은 절차로 실행한다. 실패하면 중단 지점부터 같은 계약으로 재개한다. 기존 연구용 Qwen2.5-VL 캐시는 보호한다.
5. 대표 100~200개에서 적재 및 생성 시간, 전처리와 풀이 지연, 캐시 재사용, peak VRAM을 기록한다. 독립 데이터까지 한 다운로드 주기에 포함할 경우 사람 검수도 첫 solver 실행 전에 끝낸다. 데이터 구축이 별도로 진행되면 독립 평가를 별도 캠페인으로 운영한다.

## 현재 실행 · Thinking Proposed와 B3/B4

입력 검증과 전처리를 모두 끝낸 뒤 아래 순서로 실행한다. Thinking의 원문 비교에는 완료된 QGO 파일럿의 동일 Thinking 예측을 사용한다.

| 단계 | 고정 평가 범위 | 새 GPU 추론 |
| --- | --- | ---: |
| Thinking Proposed | 기존 24문항·710쌍, 16 dependent·8 independent | 564행 |
| Instruct O | 전체 held-out 208문항·6,200쌍 | 6,200행 |
| Instruct Proposed | 같은 6,200쌍 | 4,800행 |
| B4 Retrieved Hint | 같은 6,200쌍 | 4,800행 |
| B3 OCR-Augmented | 같은 6,200쌍 | 6,200행 |

Thinking은 원래 체크포인트와 batch 4·4,096토큰·같은 채팅 지시를 사용한다. 최종 답안 정확도가 주 지표이며, 꺾쇠 형식 준수, 생성 길이, 토큰 상한 도달 건수도 집계한다.

Instruct의 네 조건은 동일한 고정 Qwen3-VL-8B-Instruct revision, BF16, SDPA, 2MP 상한, batch 4, seed 42, greedy 최대 2토큰, A–D 출력 지시로 평가한다. Generated-label accuracy가 주 지표이고 첫 토큰 점수를 보조로 저장한다. Proposed와 B4는 동일한 3,933쌍과 같은 화면 문자열을 사용한다. Proposed는 본문에서 실제 이름을 바꾸며, B4는 원래 질문 앞에 그 대응 목록을 붙인다. B3는 같은 PP-OCRv5 Mobile의 보관 후보를 정규화 키로 중복 제거한 뒤 정렬해 제공한다. 실제 후보는 모두 전달하며 이 범위의 최댓값은 화면당 98개다. 네 조건 모두 스크린샷, 보기 문자열과 순서, 정답, 배치 슬롯을 고정한다.

한 배치의 네 슬롯 모두 원문과 완전히 일치하면 원문 예측을 재사용한다. 다른 슬롯이 하나라도 있으면 네 슬롯을 함께 다시 평가한다. Thinking의 58개 배치 유지용 동반 행은 채점 분모에 포함하지 않는다. Instruct의 네 조건은 모두 6,200쌍을 채점한다. 결과는 원문 대비 및 Proposed–B4 차이, 문항 단위 paired 95% 구간, 회복·하락 건수와 언어·text dependency별 점수를 포함한다.

실행과 재개는 레포지토리 루트에서 같은 명령을 사용한다.

```bash
nohup bash 01_code/scripts/run_rel_thinking_and_baselines.sh --run </dev/null >/dev/null 2>&1 &
```

`--plan`으로 CPU 전처리와 입력 검증만 수행할 수 있다. `--mock`은 별도 출력 아래 전체 배치·재사용·집계 경로를 점검한다. `--stop`은 실행 중인 해당 런처에 종료 신호를 보내며, 같은 `--run` 명령은 SQLite에서 이미 커밋한 배치를 건너뛴다. 시간 제한은 두지 않는다. Instruct에서는 가장 긴 OCR 텍스트 배치를 실제 모델로 먼저 평가해 설정을 확인한다.

기본 출력은 `followup_rel_4lang/method_dev/artifacts/rel_thinking_b3_b4_v1`이다. 진행 로그는 `run.log`, 완료 결과는 단계별 및 최상위 `summary.json`에 기록한다. Instruct의 `completed_conditions.json`에는 완료한 조건까지만 집계한다. 각 모델은 표준 개인 HF Hub 캐시로 내려받는다. 모델별 결과를 완성한 뒤 이번 실험에서 새로 만든 해당 모델의 가중치만 소유권을 확인해 정리한다. 중단된 조건의 가중치와 예측은 다음 실행에서 재사용한다.

## 남은 MPR-GUI 평가의 두 단계 실행

이미 구축된 MPR-GUI 데이터에서 남은 B1·B2, A1~A6과 두 풀이 모델의 예정된 비교를 실행한다. 독립 GUI-REL은 새 화면과 검수 주석이 완성된 뒤 별도로 실행한다. Direct VLM Rewrite, 영어 전체 번역, 번역 후 문자열 비교, OCR 후보를 고르는 LM, 외부 방법 재현과 독립 사람 검수는 이 실행 범위 밖의 선택 비교다.

```bash
nohup bash 01_code/scripts/run_rel_additional.sh preprocess </dev/null >/dev/null 2>&1 &
nohup bash 01_code/scripts/run_rel_additional.sh inference </dev/null >/dev/null 2>&1 &
```

첫 명령은 풀이 VLM을 사용하지 않는다. 기존 Gemma 본문 추출과 OCR을 검증한 후 Gemma 번역과 보기 추출, Qwen3-8B 텍스트 추출, 누락 임베딩 순서로 처리한다. 입력 작업은 자동 참조 번역 5,565건, 전체 본문 번역 6,200건, 본문·보기 번역 6,200건, 독립 보기 추출 948건, Qwen3 본문 추출 945건이다. B1 동일 위치 대조에는 T-stem-auto와 동일한 번역을 재사용한다. Gemma 번역은 출발·도착 언어와 전체 요청을 캐시 키에 포함한다. 유효하지 않은 구조는 한 번 다시 요청하며, 최종 실패는 원문 유지 또는 해당 추출 없음으로 기록한다. 새로 중복된 보기를 만드는 편집도 원문 보기로 되돌린다.

전처리는 개발셋에서 저장된 0.10 본문 전체가 동일하게 재현되는지 확인한다. A1의 0은 점수 동점을 보류한다. A3는 문항 ID로 나눈 5개 fold에서 훈련 fold의 **편집된 문항 쌍 수**를 LaBSE와 가깝게 하는 margin을 고르고, 남은 fold에만 적용한다. A5는 동결 본문과 별도로 보기 이름을 추출하며, O·Proposed·보기 전용·본문+보기의 상호작용을 집계한다. A6는 화면에 이미 있는 이름에 대한 보류 해제, 숫자·식별자 보존 해제, 위치가 모호할 때 첫 정확 일치 위치 사용을 각각 비교한다. 나머지 검증과 겹침 보류는 유지한다.

`ready.json`은 모든 조건의 6,200쌍 또는 4,740쌍 파일과 SHA-256이 확정된 뒤에만 작성한다. 두 번째 명령은 전처리 잠금을 기다린 뒤 `ready.json`을 검증한다. 전처리가 오류로 끝났으면 체크포인트를 받기 전에 종료한다. Qwen3-VL-8B-Instruct는 held-out 8조건과 개발 16조건, InternVL3.5-4B는 같은 held-out 8조건과 개발 5조건을 처리한다. Qwen3의 완료된 O·Proposed·B3·B4는 실행 환경과 네 슬롯을 검증한 배치만 재사용한다. InternVL은 동일 순서로 원문과 Proposed를 새로 평가한다. 각 모델의 배치 SQLite와 집계를 보존하고, 이번 실행에서 새로 받은 체크포인트만 완료 뒤 정리한다. 저장 후 중단되면 같은 단계 명령으로 재개한다.

기본 출력은 `followup_rel_4lang/method_dev/artifacts/rel_additional_v1`이다. `preprocess.log`와 `inference.log`는 단계별 진행률, `eta.json`은 확정된 입력의 모델별 신규 추론 건수와 예상 시간, `summary.json`은 풀이 집계, `archived_analysis.json`은 기존 7개 모델의 의존성 interaction과 언어별 결과를 담는다.

### 중단된 Gemma 전처리 재개

최초 실행은 Gemma 18,913건 중 10,680건을 저장한 상태에서 중단됐다. 응답 전체를 감싼 Markdown 코드 블록을 제거한 뒤 기존 스키마와 위치 검사를 적용하면 9,090건을 추가로 복구할 수 있다. 재개는 원본 실행 기록을 보존하고 새 출력의 SQLite에 유효한 10,324건만 옮긴 뒤, 구조가 여전히 유효하지 않은 356건과 아직 생성하지 않은 8,233건을 처리한다.

```bash
MPR_REL_ADDITIONAL_OUT="$PWD/followup_rel_4lang/method_dev/artifacts/rel_additional_v1_recovered" nohup bash 01_code/scripts/run_rel_additional.sh preprocess --recover-from "$PWD/followup_rel_4lang/method_dev/artifacts/rel_additional_v1" </dev/null >/dev/null 2>&1 &
MPR_REL_ADDITIONAL_OUT="$PWD/followup_rel_4lang/method_dev/artifacts/rel_additional_v1_recovered" nohup bash 01_code/scripts/run_rel_additional.sh inference </dev/null >/dev/null 2>&1 &
```

재개 작업과 메인 추론은 모두 `rel_additional_v1_recovered`에 기록한다. 원래 출력은 초기 진단과 원시 응답의 출처로 유지된다.
