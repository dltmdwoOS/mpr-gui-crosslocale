# 외부 baseline · QGO-8B on MPR-GUI

2026-12-04 · [대규모 후속 실험 계획](REL_ADDITIONAL_EXPERIMENT_PLAN_KO.md)과 별도

기존 REL held-out의 **208문항·6,200개 언어 불일치 쌍**에서 원문 질문·보기와 같은 스크린샷으로 두 모델을 비교한다. OCR 후학습의 효과는 QGO와 부모 Thinking 간 차이로 평가한다. 기존 Instruct 점수나 PM4Bench grounding 점수는 별도 실행의 참고 수치다.

| 모델 | 공개 체크포인트 |
| --- | --- |
| QGO-8B · 논문 step 200 | `DatasetMan/QGO-8B@a885f4ebad142374298dc44d8136f8032958b838` |
| 부모 Thinking | `Qwen/Qwen3-VL-8B-Thinking@92f3c4b4feadd3a016ef468d103bb5f58b2a2c6b` |

부모 모델은 현재 공개된 revision을 고정한다. 두 파일에 들어 있는 공식 채팅 템플릿의 내용은 SHA-256까지 일치한다. 저자들이 사용한 공식 기본 채팅 템플릿과 greedy decoding을 따른다. PM4Bench 객관식 MDUR의 화면·문항 분리와 마지막 줄 `<A>` 형식을 REL에 적용한다. 화면 하나와 수정되지 않은 원문 본문·보기만 user turn에 넣는다. 지시문은 전체 방향에서 동일한 영어이며, 정답은 채점 단계에서 사용한다. [저자 체크포인트](https://huggingface.co/DatasetMan/QGO-8B), [논문의 추론 설정](https://arxiv.org/html/2503.18484v3#A8), [저자 프롬프트 명세](https://github.com/opendatalab/PM4Bench/blob/ec441ed819727a4048e7acffb2034f35ddc350e5/docs/PROMPTS.md)

두 모델에 BF16·SDPA, 체크포인트 기본 이미지 처리, batch 4, 최대 **4,096 생성 토큰**을 적용한다. 토큰 상한은 이번 REL 적용에서 정한 실행 설정이다.

Thinking의 주 지표는 최종 답안 정확도다. QGO와 Thinking의 차이도 두 모델의 원시 응답 마지막 줄을 같은 규칙으로 채점해 계산한다.

- **최종 답안 정확도**는 꺾쇠 안 공백, `(D) <D>`처럼 일치하는 중복 표기, `<С>`처럼 육안으로 같은 키릴 문자 А·В·С를 쓴 답안, `D` 또는 `Answer: D`처럼 마지막 줄에 라벨을 명시한 답안을 인정한다. 이전 중간 집계의 Secondary 규칙이다.
- **꺾쇠 형식 점수**는 `<D>`와 `< D >`처럼 마지막 줄 전체가 꺾쇠로 둘러싼 라벨일 때만 인정한다. 지시 준수에 관한 보조 지표다.

두 점수 모두 답을 읽을 수 없는 응답을 오답으로 포함한다. 실행 중인 파일럿의 자동 생성 요약은 초기 파서의 집계를 담으므로, 보고용 점수는 SQLite의 원시 응답에서 산출한다. 중간 결과는 두 모델이 모두 완료한 채점 대상 쌍만 비교한다. 전체·언어별·text-dependency별 정확도와 모델 간 오답↔정답 건수를 보고하고, paired 차이의 95% 구간은 문항 단위 bootstrap으로 계산한다. 답안 형식과 토큰 상한 도달 건수도 집계한다.

## 우선 실행 · 사전 선정 24문항

전체 실행의 처리 시간을 확인한 뒤, 앞선 번역 평가에서 이미 선정했던 [고정 문항 목록](../configs/qgo_rel_pilot_items.json)을 이번 파일럿에 사용한다. QGO 정답률을 기준으로 새로 선정한 표본이 아니다. 30개 언어 방향을 포함하며 dependent 470쌍과 independent 240쌍, 총 **710쌍**을 채점한다. 원래 batch 4의 네 자리를 보존하므로 각 모델에서 58개 동반 행을 포함한 **768행**을 실제로 푼다. 전체 실행에서 먼저 저장된 40쌍 중 파일럿에 필요한 배치는 없었다.

완료된 초기 40건의 생성 길이에서 배치별 최장 길이를 더하면 batch 4는 4,025스텝, 같은 순서를 batch 2로 쪼개면 6,862스텝이다. batch 2가 더 빠르려면 스텝당 시간이 약 41% 이상 짧아져야 한다. 현재 측정은 실제 배치 속도 비교가 아니므로 기존 batch 4를 유지한다. 생성 예산, 프롬프트, 이미지 설정 역시 전체 실행의 계약을 따른다.

```bash
bash 01_code/scripts/run_qgo_external_baseline.sh --pilot-plan
nohup bash 01_code/scripts/run_qgo_external_baseline.sh --pilot >/dev/null 2>&1 &
```

기본 출력은 `followup_rel_4lang/method_dev/artifacts/qgo_mpr_gui_pilot24_v1`이다. 전체 실행 때 받은 QGO 체크포인트를 재사용한다. 파일럿의 QGO 평가를 완료한 후 그 실행을 위해 받은 가중치를 정리하고, Thinking을 내려받아 같은 768행을 처리한다. 중단 이전의 전체 평가 결과는 원래 디렉토리에 남는다. paired 집계에는 고정 710쌍만 들어간다.

### Thinking 원문 재채점과 Proposed 입력

아래 명령은 완료된 배치의 SQLite를 읽어 다시 채점하고 동결 Proposed 본문으로 파일럿 입력을 만든다. `--prepare-proposed`를 빼면 재채점만 한다.

```bash
artifacts=followup_rel_4lang/method_dev/artifacts
PYTHONPATH=01_code/src OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3 .venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.qgo_rescore "$artifacts/qgo_mpr_gui_pilot24_v1" --prepare-proposed "$artifacts/qgo_mpr_gui_pilot24_thinking_proposed_v1"
```

Thinking의 같은 체크포인트, 프롬프트 지시문, 스크린샷, 보기, batch 4와 4,096토큰 상한을 사용하고, 채점 대상에서 본문만 교체한다. 기존 24문항 710쌍의 전체 점수를 주 비교로 두고, text dependency와 본문이 바뀐 쌍의 회복·하락을 별도 집계한다. Proposed 본문이 달라지는 397쌍은 141개 원래 배치에 들어 있다. 해당 배치의 564행을 원래 위치대로 실행하면 된다. 입력 전체가 동일한 51개 배치에서 채점 대상 180쌍은 완료된 원문 예측을 재사용할 수 있다. 함께 실행되는 원문 유지 행은 배치 입력 변경의 영향을 확인하는 데 사용한다.

## 실행

기본 번들은 기존 6×6 전송 스크린샷 번들이다. 다른 경로는 `MPR_QGO_BUNDLE`로 지정한다. 출력은 `MPR_QGO_OUT`으로 지정한다. 전체 실행의 토큰 예산을 `MPR_QGO_MAX_NEW_TOKENS`로 바꿀 때는 새 출력 디렉토리를 사용한다.

```bash
bash 01_code/scripts/run_qgo_external_baseline.sh --plan
bash 01_code/scripts/run_qgo_external_baseline.sh --mock
nohup bash 01_code/scripts/run_qgo_external_baseline.sh --run >/dev/null 2>&1 &
```

`--plan`은 Git에 고정된 REL 입력과 이미지 해시를 검증한다. `--mock`은 두 가짜 모델로 32쌍의 실행 및 집계 경로를 확인한다. `--smoke`는 QGO만 다운로드해 30방향을 포함한 첫 32쌍을 평가하고, 같은 경로에서 본 실행으로 이어갈 수 있게 저장한다.

`--run`은 **QGO 6,200쌍 → 완료 검증과 이번 실행에서 만든 QGO 가중치 정리 → Thinking 6,200쌍 → 검증과 정리** 순서다. 기존 캐시는 소유권을 따로 기록해 보호한다. 모델별 가중치는 각각 약 16.33 GiB다. 다운로드 전 누락 파일 크기와 디스크 여유를 확인한다. 중간에 끊기면 동일한 환경·입력 계약에서 완료 배치부터 이어간다.

기본 출력은 `followup_rel_4lang/method_dev/artifacts/qgo_mpr_gui_v1`의 `run.log`, `summary.json`과 모델별 `predictions.sqlite`, `summary.json`이다. SQLite에는 완료 배치별 압축된 원시 응답과 파싱 결과가 있다. 두 모델의 본 평가가 끝나면 paired 결과가 작성된다.
