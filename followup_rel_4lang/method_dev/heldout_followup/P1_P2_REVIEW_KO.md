# P1·P2 검토 자료

아래 자료는 2026-11-28 기준이다. 실험 설정과 본 실행 방법은 [실행 안내](RUNBOOK_KO.md)에 있다.

## P1 · Qwen3 occurrence 보정

고정 Qwen3의 보관 응답을 동일한 추출 함수에서 다시 검증했다. strict 규칙의 실패 432개 중 419개가 보정 후 통과했고, 기존 성공 원문 1개에서 span이 달라졌다. 보관 응답을 사용할 수 있는 원문 중 12개는 여전히 실패했다. Repair 지시가 달라진 원문 1개에는 새 응답이 필요하며 이 원문을 공유하는 5쌍까지 포함해 재편집 후보는 2,093쌍이다. [전체 재생 계획](../artifacts/heldout_followup_p1_verified/repair_plan.json) · [Qwen3-VL-8B 재풀이 상한](../artifacts/heldout_followup_p1_qwen8_delta/plan.json)

프랑스어→중국어 `record_14`의 보관 응답은 `Mode haut-parleur`에 0, `Enregistrement standard 1`에 1을 넣었다. 두 번째 이름 역시 원문에 한 번만 등장해 strict parser가 전체 추출을 거절했다. 같은 응답을 새 규칙으로 읽으면 두 이름 모두 `occurrence=0`이고, 원래 문자열의 두 위치가 모두 검증된다. [원시 응답과 보정된 span](../artifacts/heldout_followup_view_20261128/summary.json)

정식 P1에서는 고정 Qwen3-8B `47719a24`와 원래 RTX 4090 실행 환경으로 재편집한다. 실제 바뀐 S/H 입력을 확인한 뒤 해당 입력이 들어가는 전체 배치를 다시 푼다. 현재 B200에서 실험하면 strict와 repaired의 풀이를 같은 환경에서 비교한다. 기능점검과 기존 정확도 비교는 별도 산출물이다.

## P2 · 고정 편집기 비교

정식 편집 파일럿은 개발 24문항·720쌍이다. 6언어 합성 사례 12개는 다중 이름과 같은 이름의 반복을 검증한다. `calendar_10` 영어→중국어 한 쌍은 같은 입력·OCR로 Qwen3와 Gemma 양쪽의 추출·S·H를 짧게 확인할 수 있도록 별도 번들로 뽑았다. [편집 파일럿 720쌍](../artifacts/heldout_followup_p2/pilot.json.gz) · [합성 추출 사례](../artifacts/heldout_followup_p2/stress.json.gz) · [단일 쌍 기능점검 번들](../artifacts/heldout_followup_view_20261128/p2_one_pair.json.gz)

현재 Linux/B200 작업공간에는 고정 Qwen3-8B와 Gemma 3 12B의 해당 체크포인트가 없다. Gemma의 기존 MLX 4-bit 실행은 Apple Silicon과 보관 snapshot이 필요하다. [Qwen3 및 Gemma 실행 명령](RUNBOOK_KO.md#p2--gemma와-qwen3의-편집-전용-파일럿)

## B200에서 확인한 기능점검

캐시에 있던 `Qwen2.5-VL-3B-Instruct`를 이미지 없이 사용했다. P1의 보관 응답에서 복구한 span으로 S/H를 실행했고, P2 한 쌍은 실제 추출부터 S/H까지 실행했다. CUDA 호출은 총 8회였으며 vision forward와 출력 토큰 상한 도달은 각각 0회였다. 최대 PyTorch 예약 메모리는 7.21GiB였다. 이 결과는 경로의 기능점검이며, 정식 P1·P2 정확도는 아직 측정되지 않았다. [GPU 원시 출력과 호출 기록](../artifacts/heldout_followup_smoke_20261128/summary.json)

| 사례 | S | H |
| --- | --- | --- |
| P1 `record_14` 프랑스어→중국어 | 원문 복귀 | stem을 수정하고 보기는 원문 복귀. 두 번째 이름의 매핑 대상 `标准录音 1`은 OCR에 없었고 모델은 `全部录音·`을 골랐다. |
| P2 `calendar_10` 영어→중국어 | 원문 복귀 | S/H의 구조·fallback 경로를 확인했다. H는 형식 검증을 통과했으며 `Week`에 대해 OCR에 있던 `周` 대신 `月`을 골랐다. |

## 기능점검 재현

리포지터리 루트에서 실행한다. `--surrogate-snapshot`을 생략하면 보관 Qwen 응답의 CPU 확인과 P2 한 쌍 번들 생성만 진행된다. `--qwen-snapshot`으로 고정 Qwen3 체크포인트를 지정하면 같은 두 사례에 대해 CUDA 편집 기능을 확인할 수 있다.

```bash
export PYTHONPATH=01_code/src PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME=/home/jovyan/seungjae/.cache/huggingface
export TORCH_HOME=/home/jovyan/seungjae/.cache/torch
export PIP_CACHE_DIR=/home/jovyan/seungjae/.cache/pip
out=followup_rel_4lang/method_dev/artifacts
.venv/bin/python -m followup_rel_4lang.method_dev.heldout_followup.smoke \
  --bundle "$out/heldout_followup_p2/pilot.json.gz" \
  --out "$out/heldout_followup_smoke_new" \
  --surrogate-snapshot "$HF_HOME/hub/models--Qwen--Qwen2.5-VL-3B-Instruct/snapshots/66285546d2b821cf421d4f5eb2576359d3770cd3"
```
