# 명칭 검수 2.4.1 중간 결과

다국어 REL의 명칭을 등장 순서대로 연결하면서 대상과 기준이 뒤바뀌거나, 이름의 일부가 잘리거나, 인용부호 없는 이름이 빠진 사례를 확인했다. 53문항에서 명칭 213개를 고쳤다. 후속 5조건을 두 모델에서 재실행하고, 자동 정렬의 7모델 REL과 위치 식별을 재채점했다. 별도 통제 실험은 7모델 중 3모델까지 계산했다. 병렬 표현의 이득은 남지만 본문과 보기 양쪽에서 발생한다. 자동 정렬이 같은 위치의 번역을 일관되게 앞선다는 해석은 약해졌다.

**2026-12-31T11:24:02+09:00까지의 중간 기록이다.** 입력과 판정은 고정했다. 아직 완료하지 않은 모델의 결과는 합산하지 않았다. [실행 상태](workers.csv), [실험별 범위](coverage.csv), [부분 비교](compare.html)와 [근거 파일 목록](result_tables.csv)을 함께 본다.

- [검수 판정](DECISIONS_KO.md)에서 366문항과 6언어의 명칭·보기·정답 검사를 설명한다. 의미역 37개, 경계 62개, 누락 114개를 수정했다. 기존 312방향 밖에서도 R이 722방향 바뀌었다. 독립적인 사람 검수는 없었다. 보류 결과와 화면 원문이 불확실한 사례는 별도 표시했다.
- [진단 모형](DIAGNOSIS_KO.md)에서 초기 Qwen2.5-VL-7B와 InternVL2.5-8B의 의존형·비의존형 언어 일치 이득 차이는 각각 +13.37과 +13.01%p다. 후속 MiniCPM-V 4.5에서는 +2.80%p로 구간이 0을 포함한다. [통제 비교](CONTROL_RESULTS_KO.md)에 같은 장비의 교정 전후 추정치를 따로 실었다.
- [후속 5조건](FACTORIAL_KO.md)은 132문항 3,545방향이다. 본문과 보기 모두 병렬 이름을 쓴 조건에서 양쪽 모두 번역한 조건을 뺀 차이는 Qwen3-VL-8B +6.52%p, InternVL3.5-4B +6.01%p다. 이미 관찰한 후속 표본이다.
- [자동 정렬](AUTOMATIC_KO.md)의 전체 REL에서 모델별 사용 가능 쌍 기준 평균 차이는 원문 대비 +1.311에서 +1.337%p로 바뀌었다. 후속 표본에서 원문 대비 두 모델의 95% 구간은 0을 포함했다. 같은 위치 번역 대비 Qwen3-VL-8B의 차이도 +0.674%p, 95% 구간 [−0.075, 1.430]이었다.
- 7모델 통제 실험은 교정 전후 같은 화면과 동일한 질문을 공유해 모델당 55,372개 입력을 처리한다. Qwen3-VL-8B, Qwen3-VL-4B, InternVL3.5-4B가 끝났다. InternVL3.5-4B 첫 묶음 실행은 검증 기준 미달로 배제하고 단일 질문으로 다시 실행했다. InternVL3.5-8B가 진행 중이다. InternVL2.5-8B, UI-TARS-1.5-7B, MiniCPM-V 4.5가 남았다.
- 초기 4언어 대조, 별도 본문 실험, 초기 번역·편집과 풀이 재실행, 혼합모형 적합, 전체 검산이 남았다. 문헌용 최종값은 이 시점에 확정하지 않는다. [재실행 방법](REPLAY.md)의 전체 완료 검사와 배포 해시는 모든 작업이 끝난 뒤 적용한다.

현재 커밋에서 사용할 검사는 저장소 루트의 Python 환경에서 아래와 같다. 실행 중 데이터베이스 없이 보존한 자료만 검사한다.

```bash
python name_audit_v2/package_check.py --checkpoint
python name_audit_v2/verify_results.py --available
python name_audit_v2/check_paper.py
python name_audit_v2/paper_panel.py --available
python name_audit_v2/paper_diagnosis.py --available
python name_audit_v2/fit_replay.py --available
```
