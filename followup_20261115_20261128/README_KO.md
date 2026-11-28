# 후속 실험 결과 묶음 (2026-11-15 ~ 11-28)

11/15 `results-new-models-expA-20261115` 브랜치 이후에 돌린 실험의 코드, 예측, 분석, 보고서 전부.

## 빠진 것

- 이미지(jpg, png, webp)와 이미지 묶음(.tar);
- 모델·편집기 캐시;
- 서버에서 받은 압축 패키지(.tar.gz, .zip). 같은 내용이 풀린 폴더(`x/`, `unpacked/`)로 함께 들어 있다;
- 서버 원본 백업(`server_archive_20261121`, 19GB).

## 압축된 파일

- 2MB가 넘는 jsonl, csv, log, json, html은 `gzip -9`로 압축해 `.gz`가 붙어 있다. 풀 때는 `gunzip -k 파일.gz`, 파이썬에서는 `gzip.open(파일, "rt")`.
- 분석 스크립트는 압축 전 파일 이름을 기준으로 쓰여 있다. 다시 돌리려면 해당 파일을 먼저 푼다.
- 스크립트 안의 절대 경로는 원래 작업 컴퓨터 기준이다.

## 폴더 안내 (날짜순)

| 폴더 | 내용 |
|---|---|
| `expA_translation_6lang_20261115/` | 실험 A의 T 조건(Gemma 3 12B 번역) 입력을 6개 언어(en, zh, th, ru, fr, ja)로 확장 |
| `followup_rel_6lang/` | REL O/R/C/F 입력과 실행 코드의 6개 언어 확장. `data/`에 문항·쌍 정의 |
| `model_expansion_20261116~19/` | 서버에 올린 실행 묶음(설정, 실행 스크립트, 로그) |
| `model_results_20261116~18/` | 서버에서 받은 모델별 원 결과(REL, 실험 A, 6×6, R_stem). `unpacked/` 안에 예측 파일 |
| `analysis_6lang_20261116/` | 실험 A 6개 언어 분석(`out_<모델>_full6/`) |
| `analysis_uitars_6x6_20261116/`, `results_6x6_uitars_20261116/` | UI-TARS 6×6 결과와 분석 |
| `analysis_rstem6_20261118/` | R_stem / R_opts 6개 언어 분석(7개 모델) |
| `method_6lang_20261119/` | 풀이 모델 자신이 질문을 고친 방법 실행(11/19). `repo/`는 방법 저장소 사본(@533633c) |
| `analysis_method6_20261120/` | 위 실행의 비교 분석 |
| `analysis_6x6_rest_20261122/` | 나머지 모델 6×6 분석 |
| `method_6lang_fixedL_20261125/` | 고정 편집기(Qwen3-8B @47719a24) 실행(L-D-S, L-D-H)과 held-out 확인 실험. 아래 참고 |
| `analysis_methodL_20261125/` | 고정 편집기 본 실행 158문항 분석. `summary_7models.csv`가 요약 |
| `expA_translation_heldout_20261125/` | held-out 208문항의 T 조건 번역 입력 |
| `analysis_heldout_20261127/` | held-out 분석(`analyze_heldout.py`, `out_<모델>/summary.json`) |
| `output/` | 보고서 PDF·HTML, 발표 자료 |

## held-out 확인 실험 (11/26 ~ 11/28)

- 분석 계획: `method_6lang_fixedL_20261125/heldout_prep/ANALYSIS_PLAN_HELDOUT_20261126.md`. 결과를 보기 전에 고정했다. 부록은 같은 폴더의 `..._ADDENDUM_20261126.md`.
- 데이터: 208문항, 6,200쌍, 7개 모델. 조건은 O, T, L-D-S, L-D-H.
- 정답: `heldout_prep/heldout_labels_PRIVATE.jsonl`.
- 모델별 예측: `results/heldout/<모델>/x/followup_rel_6lang/results/heldout_<모델>/{OT,L}/full/predictions.jsonl.gz`.
  - OT 폴더: M_S = O, M_H = T.
  - L 폴더: M_S = L-D-S, M_H = L-D-H.
- 편집 결과: `results/heldout/edit_x/edit_L/rewrite_L-D-{S,H}.jsonl.gz`.
- 결과 요약: `output/heldout_results_20261127/heldout_최종결과_20261128.pdf`.
  - L-D-H가 T보다 높은 모델 0/7.
  - L-D-H가 O보다 낮은 모델 4/7.
  - 본 실행 158문항에서 본 이득(6/7 모델에서 L-D-H > T)은 재현되지 않았다.
- 알려진 문제: held-out에서 편집기의 이름 추출이 35% 실패했다. 원인은 이름이 2개 이상인 질문의 `occurrence` 칸 해석이다. 수정 규칙과 시험 결과는 `repair_occ_20261126/`에 있고, 수정판은 아직 실행하지 않았다.
