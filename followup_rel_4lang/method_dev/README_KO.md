# 교차언어 본문 참조 정렬 · 개발 기록

> 논문 작성 시 [원고용 근거 목록](reports/paper/README_KO.md)을 우선한다. 아래는 개발 이력을 포함한다. [내부 범위 결정 기록](reports/MANUSCRIPT_SCOPE_INTERNAL_KO.md)은 원고 및 부록에서 제외한다.

최종 방법은 **Gemma 3 12B 본문 추출 + PP-OCRv5 Mobile + LaBSE Top-1(1·2위 점수차 0.10)**이다. Qwen3-VL-8B로 6차원 전체를 평가했고, REL은 7개 풀이 모델에서 평가했다. T는 Gemma 3 12B로 주석 참조 표현을 번역한 기존 대조군이다.

- [Phase B 실행 설계](reports/PHASE_B_PLAN_KO.md) · [결과와 원시 예측 검증](reports/phase_b/README_KO.md)
- [최종 보고서와 재현 정보](reports/SELECTIVE_ALIGNMENT_FINAL_REPORT_KO.md)
- [동결 방법 실행과 평가 번들 준비](stem_only/README_KO.md)
- [6×6 전체 평가](../artifacts/mpr_gui_6x6_margin010_20261201/README_KO.md) · [REL 7개 모델 및 기존 held-out 비교](../artifacts/mpr_gui_rel_margin010_20261201/README_KO.md)
- [대규모 후속 실험 확정안](reports/REL_ADDITIONAL_EXPERIMENT_PLAN_KO.md) · [외부 QGO-8B 평가](reports/QGO_MPR_GUI_PROTOCOL_KO.md)
- [순위 비교](reports/ranking_dev/README_KO.md) · [Phase C](reports/phase_c/README_KO.md) · [화면 대조와 VenusBench-GD](reports/review/RESULTS_KO.md) · [UGIF](reports/UGIF_REL_RESULTS_KO.md)
- PolyChartQA [추출](reports/POLYCHARTQA_EXTRACT_KO.md) · [매칭](reports/POLYCHARTQA_MATCH_KO.md) · [회전 진단](reports/POLYCHARTQA_V2_KO.md) · [Solver 파일럿](reports/POLYCHARTQA_SOLVER_KO.md)

아래는 최종 설정을 선택하기 전의 개발 기록이다. 6언어 held-out 후속 진단과 occurrence 보정 절차는 [개발 실행 안내](heldout_followup/RUNBOOK_KO.md)에 있다.

이전 4언어 개발에서는 **PP-OCRv5 기반 질문 참조 정렬·보기 전체 번역**을 평가했다. 전체 개발 158문항·1,895쌍의 정확도는 8B 78.26%, 4B 73.98%였다. [당시 방법 개발 보고서](reports/FINAL_DEV_REPORT_KO.md) · [RTX 4090 파일럿](reports/PPOCR_EDITOR_MATRIX_4090_PILOT_KO.md)

기존 비교 기준은 **PP-OCRv5 기반 Stem-only Selective Alignment (L-D-S)**다. [5단계 설명과 O/R/T/F·R_stem·Translate-Test·CLP 비교](reports/PPOCR_STEM_ALIGNMENT_WRAPUP_KO.md)에 동일 1,895쌍의 결과·비용을 정리했다. 외부 baseline 비교는 8B에서 완료했으며, 4B는 같은 OCR과 고정 8B LM으로 편집한 입력을 사용했다.

GPU OCR 전체158문항 완료: [정확도·총시간·언어별 결과](reports/GPU_OCR_FULL_DEV_RESULTS_KO.md), [모든 표](reports/GPU_OCR_FULL_DEV_TABLES_KO.md), [재현 안내](reports/GPU_OCR_FULL_DEV_RUNBOOK_KO.md). Main1,895쌍에서 8B는 EasyOCR CUDA74.14%·72.26분, PP-OCRv5 74.93%·67.07분이며, 4B는72.66%·70.04분, 73.09%·65.02분이다. 기존 VLM inventory 대비 PP의 총 recipe는67.6%·56.2% 줄었다. 정확도 우위는 CI가0을 포함해 확정하지 않는다. 기존 Screen과 E1 추출을 재사용했고 raw archive·SHA manifest도 보존했다.

GPU OCR Screen의 역사적 결과: [Screen 보고서](reports/GPU_OCR_SCREEN_RESULTS_KO.md), [설정](reports/GPU_OCR_SCREEN_RUNBOOK_KO.md). Main20문항·240쌍에서 8B는 EasyOCR CUDA75.42%·PP-OCRv5 75.83%, 4B는 두 방법 모두73.75%였다. 이후 Selection/Internal도 완료했으며 최신 결론은 위 전체158문항 보고서를 따른다.

OCR 8B·4B 전체 완료: [최종 결과와 효율](reports/OCR_FINAL_RESULTS_KO.md). 각main158문항·1,895pair에서8B는VLM inventory74.09%→OCR73.83%, 4B는72.72%→72.45%로 모두정답5개 감소였다. OCR−VLM의CI는각각[-1.32,+0.74]pp와[-1.42,+0.90]pp여서 우월성·동등성·비열등성을 주장하지 않는다. 전체 호출 시간은8B207.26→179.91분(13.2%감소), 4B148.43→177.70분(19.7%증가)이다. CPU OCR114.68분을 두solver가 공유하며, GPU 호출 구간 시간은크게 줄었지만 항상총시간까지 줄어들지는 않았다. [8B 상세](reports/OCR_INVENTORY_FULL_DEV_RESULTS_KO.md), [4B 상세](reports/OCR_QWEN3_VL_4B_RESULTS_KO.md).

OCR 실행·재현: [8B→4B 연속 실행](reports/OCR_8B_4B_CHAIN_PROTOCOL_KO.md), [Selection/Internal 고정 확장](reports/OCR_INVENTORY_FULL_DEV_PROTOCOL_KO.md). Screen의OCR·E1/M0 설정을 유지했고4B는8B와 동일한 전처리 MCQ를 사용했다. 완료 상태에서 `bash followup_rel_4lang/method_dev/scripts/run_ocr_8b_then_4b.sh`는 추론을 반복하지 않고 보고서를 갱신한다. [완료 원시 archive](artifacts/ocr_completed_8b_4b.tar.gz), [manifest·checksum·복원 범위](artifacts/ocr_completed_archive_manifest.json)를 제공한다. 모델 weights·이미지와 private labels는 별도다.

초기 외부 대조와 CPU OCR 결과는 별도 보고서에 남아 있다. 영어 전체 번역 후 풀이는 71.13%, 영어 이해 후 단계별 풀이는 65.96%였다. 단계별 풀이의 미파싱 396쌍 중 338쌍이 출력 상한에 도달했고, 54쌍은 마지막 답의 표기 차이로 거절됐다. 표기만 허용한 68.60%는 사후 진단이다. [외부 대조와 CPU OCR 중간 집계](reports/CURRENT_EXPERIMENT_SUMMARY_KO.md) · [전처리·풀이 비용 비교](reports/TT_PERFORMANCE_EFFICIENCY_KO.md)

OCR inventory Screen 완료: [결과](reports/OCR_INVENTORY_SCREEN_RESULTS_KO.md), [프로토콜·실행 명령](reports/OCR_INVENTORY_SCREEN_PROTOCOL_KO.md). 기존 E1 추출 출력·M0 matcher·최종 Qwen3-VL-8B 설정을 유지하고 inventory만 EasyOCR 1.7.2로 교체했다. OCR은 CPU 3스레드이며 bbox/confidence는 기록용으로만 보존했다. 기존 batch 구성을 유지한288행 중 main240행을 주 분석했다. `bash followup_rel_4lang/method_dev/scripts/run_ocr_inventory.sh --run`은 완료 단계를 다시 추론하지 않고 보고서만 재생성한다.

외부 baseline 추가: [Translate-Test·CLP GUI 이식 프로토콜](reports/EXTERNAL_BASELINES_PROTOCOL_KO.md). 공식 code/paper와 pinned commit을 확인했고 기존 고정 Qwen3-8B LM 및 Qwen3-VL-8B로 이식했다. Translate-Test는 전체 English 번역, CLP는 두 단계 대화를 유지한 이해+단계별 GUI 풀이이며 원 논문의 API 모델·task·decoding과 달라 adaptation으로 표기한다. CPU mock·표적 테스트10개·실제3쌍 GPU 기능 검증을 통과했다. 전체158문항 순차 실행과 종료 후 보고서 생성은 `bash followup_rel_4lang/method_dev/scripts/run_external_baselines_full.sh`다. 기존 실험 결과는 수정하지 않는다.

Qwen3-VL-4B 전체158문항 완료: [전체 개발 결과](reports/QWEN3_VL_4B_TRANSFER_RESULTS_KO.md). 주 분석1,895쌍에서 O1,308정답(69.02%)→E1/M0 1,378정답(72.72%), +3.69pp(CI[+1.32,+6.23])다. Internal1,416쌍은67.44%→71.68%, +4.24pp(CI[+1.48,+7.06])였다. 고정 Qwen3-8B LM·E1/M0를 유지하고 inventory·최종 풀이만4B로 수행했다. 반복 관찰한 development set의 탐색 결과다. 전체 invocation wall187.70분(다운로드·재사용 E1 추출 제외), main 단독 recipe 계산 구간4.699초/pair이며 시간 분모를 보고서에 구분했다. [고정 프로토콜](reports/QWEN3_VL_4B_TRANSFER_PROTOCOL_KO.md), 전체 완료 원시 archive·설정·비용·checksum을 보존했다.

선택한 E1/M0 전체 개발 집합 완료: [158문항 결과](reports/E1_STEM_FULL_DEV_RESULTS_KO.md). 수정 extractor와 기존 matcher를 고정했고 Screen은 재사용, 남은1,656쌍을 실행했다. 전체 주 분석1,895쌍에서 기존1402정답(73.98%)→새1404정답(74.09%), 차이+0.11pp의CI[−0.47,+0.69]pp로 정확도 개선은 확인되지 않았다. Source extraction F1은87.23%→91.95%로 올랐다. 실제 추가 wall23.36분, 풀이1,422행 재사용·234행 신규 계산이며 새 inventory 생성은0회다. 새 main MCQ1,896쌍은 `artifacts/e1_stem_full_dev_v1/inputs_E1_M0_main1896.jsonl`과 checksum manifest로 제공한다. [전체1,944행 예측 표](reports/E1_STEM_FULL_DEV_CASES_KO.md). 전체366문항 확장은 수행하지 않았다. `bash followup_rel_4lang/method_dev/scripts/run_e1_stem_full_dev.sh --run`은 완료 결과를 재사용한다.

2×2 실행 완료: [추출 수정·후보 ID matcher 결과](reports/STEM_REFINEMENT_2X2_RESULTS_KO.md). Screen240쌍에서 E0_M0 175정답, E1_M0 178정답(74.17%), E0_M1 171정답, E1_M1 177정답이다. 추출 수정만 적용한 조건은3쌍 회복·0쌍 회귀였지만 한 건은 이름이 같고 따옴표만 달라 의미 대응 개선으로 단정하지 않는다. 추출F1은80.50%→83.75%였고, R_stem185개와의 차이는10→7개로 줄었다. 전체 wall25.06분, 신규3조건864풀이 중648행 재사용·216행 신규 계산이다. [전체288쌍과 회복·회귀 원문](reports/STEM_REFINEMENT_2X2_CASES_KO.md)을 보존했다. 기존 inventory·baseline·실험 코드는 변경하지 않았다. 이후E1_M0를 선택해 전체 개발 cohort 실행을 완료했으며 결과는 위 최신 보고서에 있다.

실행 전 준비 기록: [Stem extractor × matcher 2×2 프로토콜](reports/STEM_REFINEMENT_2X2_PROTOCOL_KO.md). Screen main240쌍에서 E0/E1(기존/이름 추출 강화)과 M0/M1(기존/후보 ID matcher)을 조합한다. 기존 inventory와 E0_M0 예측을 재사용하며 baseline288쌍 raw replay가 원래 결과와 일치한다. E1 출력은 두 matcher가 공유하고 동일 LM 호출·완전한 풀이 배치도 재사용한다. CPU mock·표적 테스트17개와 입력/메모리 사전 검증을 통과했다. `bash followup_rel_4lang/method_dev/scripts/run_stem_refinement_2x2.sh --run`은 완료 결과를 재사용한다.

밤샘 실행 완료: [잔여138문항·두 고정 방법 결과](reports/OVERNIGHT_TWO_RESULTS_KO.md). 조건별1,656쌍 실행·주 분석1,655쌍이며 전체 wall4시간17분이다. Internal1,416쌍에서 기존 O70.41%, 이미지 직접 rewrite71.75%, Stem-only74.08%였다. Stem-only−O는+3.67pp(CI[+1.20,+6.07]), 두 자동 방법 차이+2.33pp의 CI는0을 조금 포함한다. 범위를 맞춘 R_stem78.60%와는4.52pp 격차가 남는다. 전체 계산 구간은 직접87.38분·Stem-only163.56분이며 reference를 재추론하지 않았다. [전체1,656쌍 예측 표](reports/OVERNIGHT_TWO_CASES_KO.md)와 단계별 실패·비용·checksum을 보존했다. 기존에 관찰한 development set의 탐색 결과다. `.venv/bin/python followup_rel_4lang/method_dev/scripts/report_overnight_two.py`로 GPU 없이 보고서를 재생성한다.

최신 완료: [직접 rewrite 실패 분석과 원문 복사 강화 실험](reports/SOURCE_COPY_REWRITE_RESULTS_KO.md). 프롬프트를 한 차례 수정한 main240쌍은170정답(70.83%)으로 이전171개보다1개 줄었지만, 문맥 경고는174→13쌍으로 감소했다. 실제 수정164쌍·원문 유지76쌍이며 숫자 변화8쌍·보기 중복2쌍이 남았다. 정확도 개선이나 최종 method 완성을 주장하지 않는다. [기존 오답69쌍 분석](reports/VISUAL_REWRITE_FAILURES_KO.md), [원문/생성문](reports/VISUAL_REWRITE_FAILURE_CASES_KO.md), [새 전체288쌍 결과](reports/SOURCE_COPY_REWRITE_CASES_KO.md)를 보존했다. 전체 wall18.25분, 기존 전체 배치와 일치한27쌍의 풀이를 재사용했다. `bash followup_rel_4lang/method_dev/scripts/run_source_copy_rewrite.sh --run`은 완료 결과를 재사용한다. 당시 남은138문항의 새 조건+기존 Stem-only를 계산량 약5.60시간, 여유 포함6.44–7.00시간으로 추정했다. 실제 완료 결과는 위 밤샘 보고서에 있다.

새 이미지 직접 조건 완료: [완성형 selective rewrite](reports/VISUAL_SELECTIVE_REWRITE_KO.md). Screenshot과 원본 MCQ를 Qwen3-VL에 주고 stem·A–D 전체를 반환하게 했다. Inventory·별도 extractor·edit/occurrence 출력은 없다. Main240쌍은171정답(71.25%)·구조 실패0이며, source annotation 밖 문맥 경고가 형식 정규화 후에도174쌍에 남아 referent-only 방법으로 검증됐다고 볼 수 없다. Main 처리 합12.74분, 전체288쌍 실제 wall19.34분이다. [전체 예측](reports/VISUAL_SELECTIVE_REWRITE_CASES_KO.md)과 원문 prompt·문맥 audit을 보존했다. `bash followup_rel_4lang/method_dev/scripts/run_visual_selective_rewrite.sh --run`은 완료 결과를 재사용한다.

[Inventory·LM·VLM 합산 시간과 정확도](reports/END_TO_END_COST_KO.md)는 당시 개발 240쌍의 기록을 재구성한 것이다. Stem 분리 36.97분, Stem 통합 39.82분, Hybrid GUI 47.33분, Stem+Options 통합 50.49분이다. 공통 inventory 29.56분을 포함한다. 모델 적재·일부 실행 준비 시간은 집계에서 제외했고 VLM 배치 시간은 문항 수로 안분했다. 실행 환경별 누적 시간과 재사용 비용을 기록했다.

추가 완료: [Stem+Options referents 통합](reports/SINGLE_PASS_ALL_GUI_KO.md). Stem뿐 아니라 A–D의 referents도 같은 LM 기본 호출1회에서 추출·정렬한다. Main240쌍에서179정답(74.58%)으로 Stem 전용 통합173개보다6개, Hybrid178개보다1개 높지만 CI가 넓다. Main LM 시간은17.87분이며 직전12개 범위 위반 중8개에 편집이 적용됐어도 그 subset의 정답 수는3개로 같았다. `bash followup_rel_4lang/method_dev/scripts/run_single_pass_all.sh --run`으로 완료 결과를 재사용하거나 중단 지점부터 재개한다. [전체288쌍 결과 표](reports/SINGLE_PASS_ALL_CASES_KO.md)와 prompt·비용·실패 추적을 보존했다.

추가 완료: [Stem 추출·정렬 통합](reports/SINGLE_PASS_STEM_GUI_KO.md). 기존 Stem-only GUI의 별도 추출/정렬 호출을 고정 Qwen3-8B 기본 호출1회로 합쳤다. 원본 MCQ와 완료 inventory를 함께 제공하고 코드가 검증된 stem edit만 적용한다. Options는 원본이며 기존 inventory·baseline 예측은 재사용한다. Main240쌍에서173정답(72.08%)으로 기존 분리 방식175정답(72.92%)과 큰 차이가 없고, LM 변환 시간은4.35분→7.14분으로 늘었다. `bash followup_rel_4lang/method_dev/scripts/run_single_pass_stem.sh --run`으로 완료 결과를 재사용하거나 중단 지점부터 재개한다. 전체 config·원문 프롬프트·실패 원인은 링크의 보고서에 기록했다.

후속 진단: [Stem-only vs R_stem·실패 단계·잔여 ETA](reports/STEM_ONLY_DIAGNOSTIC_KO.md). 같은 Screen240쌍의 R_stem77.08%와 Stem-only72.92%를 맞췄다. 차이−4.17pp의 CI는0을 포함한다. R_stem 정답·Stem-only 오답20쌍 중18쌍은 R 표현이 이미 inventory에 있었고, 기존 병렬 mapping 오류도 확인했다. 남은138개 개발 문항은 두 후보+O 약6.3시간, 전체 grid+Stem-only 약13.6시간의 실측 기반 추정이며 실행하지 않았다.

추가 완료: [Stem-only GUI control](reports/STEM_ONLY_GUI_KO.md). 완료된 Hybrid stem + 원본 options를 조합해 새 추출·번역 없이 downstream만 비교한다. `bash followup_rel_4lang/method_dev/scripts/run_stem_only_gui.sh`는 CPU 준비만, `--run`을 붙이면 새 조건만 GPU 평가한다. Option-only는 추가하지 않았다. Stem-only main240쌍은175정답(72.92%)이며 동일 범위 R80.83%·F80.00%와 함께 위 결과 보고서에 반영했다.

현재 결과: [TWO_STAGE_RESULTS_KO.md](reports/TWO_STAGE_RESULTS_KO.md). Screen 288쌍×9조건(O 포함)의 VLM 추론2,592행이 완료됐다. Main240쌍에서 O67.50%, 자동 Hybrid GUI74.17%, Oracle GUI75.00%이며 O 대비95% CI는 모두0을 포함하거나 경계가0이다. Selection·Internal은 아직 미실행이다. 추론 없이 `.venv/bin/python followup_rel_4lang/method_dev/scripts/update_two_stage_results.py`로 완료 조건만 갱신한다.

최신 추가 control: [Query 선택적 정렬 + Options 전체 번역](reports/HYBRID_CONTROL_KO.md). `TS_QSEL_OFULL_GUI_AUTO` / `TS_QSEL_OFULL_TXT_AUTO`를 추가했다. Query extractor는 stem만 입력받으며 options는 같은 Full recipe의 A–D를 사용한다. 현재 runner 기본값은 별도 `configs/two_stage_v2_hybrid.json`과 `artifacts/two_stage_v2_hybrid/`다. Screen 성능과 남은 오류는 위 결과 보고서에 있으며, parser 통과가 의미 정확도를 보장한다는 뜻은 아니다.

> **공통 프롬프트 기준은 [Two-stage 재정비 프로토콜](reports/TWO_STAGE_V2_PROTOCOL_KO.md), 현재 추가 control과 실행 기준은 [Hybrid control](reports/HYBRID_CONTROL_KO.md)이다.** 사용자 결정에 따라 이전 inventory 기반 방법의 결과는 유효한 방법 평가에서 제외하고 이력으로 보존한다. [처리 상태](configs/PROTOCOL_STATUS.json). 아래의 기존 탐색·Oracle 명령은 과거 실행 기록이며 새 방법 실행에는 사용하지 않는다.

새 준비 명령: `bash followup_rel_4lang/method_dev/scripts/run_two_stage_v2.sh` (CPU 준비만). 실제 실행 시 `--stage all --cohort screen`을 명시한다. 초기·repair·의미 repair 및 문제 풀이까지 모든 프롬프트와 inference config은 위 프로토콜 보고서에 있다.

**2026-11-15 사용자 수정 반영:** 현재 inventory는 평가 VLM 자체를 사용한다. Qwen3용 새 설정은
`configs/gcsa_qwen3_fixed_lm_v1.json`이며 참조 추출·번역은 고정 text-only Qwen3-8B다.
Qwen3-8B 다운로드·SHA 검증은 완료됐다. [실제 프롬프트 원문·한국어 해석·GO/NO-GO 검토](reports/PROMPTS_AND_GO_NO_GO_KO.md). 이전 v0 설정은 보존하며 현재 모델 준비 명령은 문서 마지막에 있다. [Smoke 재점검](reports/SMOKE_REAUDIT_KO.md)을 우선 참고한다.

기준: `results-new-models-expA-20261115`, `e4aff7ace7248f1dd4e5a5dac0d4f679b33c6b5a`. 작업 브랜치 `method-selective-alignment-dev`. 기존 frozen 데이터·분석 규칙·원시 예측은 수정하지 않는다. [초기 데이터 검증](reports/STEP1_REPORT_KO.md) · [방법 개발 최종 보고서](reports/FINAL_DEV_REPORT_KO.md)

[확대 파일럿·후보 탐색 설계 및 실행 명령](reports/SEARCH_DESIGN_KO.md): 기존 split을 보존한 32-item screen과 20-item selection, 추출 7조건·구조 9조건을 준비했다. 실제 진행 결과는 위 누적 실측 보고서에서 확인한다.

전체 순차 실행은 `bash followup_rel_4lang/method_dev/scripts/run_search_pipeline.sh` 한 줄이다. [OOM 검토·자동 선택·재개 설명](reports/PIPELINE_OOM_AUDIT_KO.md). 현재45GB MIG용이며 free40GiB를 요구한다.

누적 실측 결과: [SEARCH_RESULTS_KO.md](reports/SEARCH_RESULTS_KO.md). 완료 조건만 집계하며 `.venv/bin/python followup_rel_4lang/method_dev/scripts/update_search_results_report.py`로 같은 보고서를 갱신한다. 아래 상태 설명은 초기 harness/smoke의 역사적 기록이다.

완료된 후속 진단: [Oracle 결과·실패 분석](reports/ORACLE_RESULTS_KO.md), [실행안](reports/ORACLE_SPAN_EXACT_KO.md). Source span만 교정한 실제 GPU 1,944쌍이 완료됐다. Internal에서 Automatic 69.56% → Oracle 71.54%(+1.98pp), O 대비 +1.13pp의 CI는 0을 포함한다. 추론 없이 `.venv/bin/python followup_rel_4lang/method_dev/scripts/analyze_oracle_exact.py`로 상세 보고서를 재생성한다. 기존 frozen 실행기와 예측은 보존한다.

[Inventory 사용 방식·문항 전체 exact match 점검](reports/INVENTORY_USAGE_AND_EXACT_MATCH_KO.md): 최근 inventory 입력 조건은 GUI_FULL·GUI_MATCH_LM이며 Oracle GUI_EXACT는 독립 번역 후 필터링이다. 과거 전체 번역 prompt와의 차이를 실제 호출에서 확인했다. Internal의 모든 referent match는 68/1,416쌍(4.80%)이다.

## 현재 상태

Gate 0/1은 실제 데이터·hash·T/R 재구성과 CPU mock 검사를 통과했다. Gate 2의 CPU 구성요소와 실제 화면 기능 검사는 실행했지만, 대체 모델의 referent extraction이 빈 목록을 내 **실제 selective editing 성공 게이트는 미통과**다. Calibration, 2×2 내부 평가, RFA 성능 평가는 실행하지 않았다. 이 상태를 method의 성능 검증 완료로 해석하면 안 된다.

| 입력 범위 | 문항 | 불일치 pair | 사전 제외 후 |
| --- | ---: | ---: | ---: |
| 전체 development main | 158 | 1,896 | 1,895 |
| Calibration | 40 | 480 | 479 |
| Internal evaluation | 118 | 1,416 | 1,416 |
| 별도 pilot | 12 | 48 (기존 순환 4방향) | 주 분석 제외 |

분할 seed `20261115`; 동일 이미지 SHA 또는 `rel::` 뒤 state key가 같으면 union하여 같은 partition에 둔다. 지각적으로 유사한 이미지까지 검출한 것은 아니다. 새 method 결과를 보고 evaluation partition을 수정하지 않았다. 전체 158문항은 역사적으로 이미 관찰된 development cohort다.

## 실행 경계

- `scripts/audit.py`: privileged 데이터 어댑터. 원본 O/R·annotated span·T·정답을 읽어 검증하고 **allowlist method 입력**과 평가 전용 파일을 분리한다.
- `01_code/src/mpr_crosslocale/methods/selective_alignment/`: method-only 모듈. 데이터셋·reference mapping·정답·GT bbox를 읽는 경로가 없다. schema 외 입력 키가 오면 거절한다.
- `scripts/run_pipeline.py`: allowlist 입력만 소비한다. `TXT_SEL`과 `GUI_SEL`은 캐시된 동일 extraction/번역 결과를 공유한다. Screenshot inventory는 모든 query 처리보다 먼저 screenshot-only payload로 추출·hash 캐시한다.
- `scripts/oracle_diagnostic.py`: `oracle_span_selective` 전용. automatic 결과에 합치지 않는다.
- `scripts/infer.py`, `evaluation.py`, `quality.py`: 변환 완료 후 평가 경계에서만 정답·진단 annotation·과거 예측을 읽는다.

`GUI_SEL=auto_selective`는 screenshot inventory 안에 **실제로 반환된 원시 문자열**만 채택한다. NFKC·공백·casefold로 dedup/sort하되 raw spelling은 보존한다. 초기 matcher는 번역 후 normalized exact만 허용하며 불확실한 참조는 유지한다. `retrieval=labse`와 로컬 `labse_snapshot`을 지정하면 embedding retrieval이 가능하지만 이번 작업에서는 해당 모델을 적재·튜닝하지 않았다. score는 확률이 아니다. `TXT_SEL=text_only_selective`은 같은 자동 span에 screen-blind 번역만 적용한다.

## CPU 검증과 복원

저장소 최상위에서 CUDA 가상환경 또는 기존 프로젝트 venv를 활성화한다. CPU 검사에는 새 모델을 다운로드하지 않는다.

```bash
export OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=3
export XDG_CACHE_HOME=/home/jovyan/seungjae/.cache
export HF_HOME="$XDG_CACHE_HOME/huggingface"
export TORCH_HOME="$XDG_CACHE_HOME/torch"
export PIP_CACHE_DIR="$XDG_CACHE_HOME/pip"
export PYTHONPATH=01_code/src:.
python followup_rel_4lang/data_bundle.py unpack
# 새 clone에서는 이미지가 필요할 때만:
python followup_rel_4lang/data_bundle.py fetch-images --workers 2
python -m pytest -q followup_rel_4lang/method_dev/tests

# 기존 artifact를 덮어쓰지 않으므로 별도 새 디렉터리 지정:
python followup_rel_4lang/method_dev/scripts/audit.py \
  --output-dir followup_rel_4lang/method_dev/artifacts/audit_recheck
python followup_rel_4lang/method_dev/scripts/run_pipeline.py \
  --inputs followup_rel_4lang/method_dev/artifacts/audit_recheck/method_inputs.jsonl \
  --split-file followup_rel_4lang/method_dev/artifacts/audit_recheck/split.json \
  --config followup_rel_4lang/method_dev/configs/gcsa_v0.json \
  --partition pilot --mock \
  --output-dir followup_rel_4lang/method_dev/artifacts/mock_recheck
```

`audit_recheck/split.json`이 추적된 `artifacts/dataset_audit/split.json`과 동일해야 한다. audit의 680개 이미지 검증이 빠졌으면 `missing_images`에 표시되므로 이미지 확보 후 재검사한다. 저장된 bundle의 HF revision은 `c1edb808d424a2fa7bc4a2e601d39b431b04acd5`다.

## 실제 모델 준비

현재는 평가 VLM인 **Qwen3-VL-8B**가 inventory를 만들고 **text-only Qwen3-8B**가 참조 추출·번역을 맡는다. 두 모델은 로컬 pinned snapshot이 준비됐다. 문서 마지막의 `materialize_config.py`로 `gcsa_qwen3_fixed_lm_v1.json`을 실행용 config로 변환한다. 아래 실행 예시의 `config_primary.json`에는 이 생성 config를 지정한다. Revision·모델·generation을 바꾸면 새 version으로 기록한다.

현재 및 후속 모델의 고정 revision (Qwen2.5-VL/InternVL3.5는 이후 단계):

- `Qwen/Qwen2.5-VL-7B-Instruct`, `cc594898137f460bfe9f0759e9844b3ce807cfb5`.
- `Qwen/Qwen3-8B`, `47719a242beab8f9aecc40ce3928b034dd5dd559`.
- downstream `Qwen/Qwen3-VL-8B-Instruct`, `0c351dd01ed87e9c1b53cbc748cba10e6187ff3b`.
- downstream `OpenGVLab/InternVL3_5-8B`, `9bb6a56ad9cc69db95e2d4eeb15a52bbcac4ef79`.

기존 프로젝트 `.[models]` 환경을 사용한다. Transformers 4.57.6, BF16·SDPA, translator `enable_thinking=false`를 계약에 기록한다. 모델 적재는 순차 수행하며 두 모델을 동시에 GPU에 두지 않는다. 각 source field span은 Python character offsets와 UTF-8 byte offsets 모두 남긴다. 자유로운 최종 selective 재작성은 허용하지 않는다.

```bash
# method_dev/artifacts/config_primary.json에 고정 snapshot 경로를 먼저 설정한다.
python followup_rel_4lang/method_dev/scripts/run_pipeline.py \
  --inputs followup_rel_4lang/method_dev/artifacts/audit_recheck/method_inputs.jsonl \
  --split-file followup_rel_4lang/method_dev/artifacts/audit_recheck/split.json \
  --config followup_rel_4lang/method_dev/artifacts/config_primary.json \
  --partition pilot --limit 1 \
  --output-dir followup_rel_4lang/method_dev/artifacts/primary_smoke
```

이 실제 smoke에서 extraction/유효 편집이 작동하는지 확인하고, calibration 40문항을 대상으로 같은 CLI의 `--partition calibration`과 `--limit` 생략을 사용한다. Threshold/prompt/fallback 수정은 calibration 결과만 보며 version을 모두 보존한다. 필요하면 `quality.py`로 annotation span F1과 screenshot matching 검수표를 만든다. **평행 문구 일치를 실제 GUI matching 정답으로 채점하지 않는다.**

```bash
python followup_rel_4lang/method_dev/scripts/quality.py \
  --rewritten followup_rel_4lang/method_dev/artifacts/calibration_v0/rewritten.jsonl \
  --oracle-spans followup_rel_4lang/method_dev/artifacts/audit_recheck/oracle_spans_DIAGNOSTIC_ONLY.jsonl \
  --output-dir followup_rel_4lang/method_dev/artifacts/calibration_quality_v0
python followup_rel_4lang/method_dev/scripts/freeze_calibration.py \
  --config followup_rel_4lang/method_dev/artifacts/config_primary.json \
  --calibration-run followup_rel_4lang/method_dev/artifacts/calibration_v0 \
  --split followup_rel_4lang/method_dev/artifacts/audit_recheck/split.json \
  --output followup_rel_4lang/method_dev/artifacts/frozen_config.json
```

그 뒤 frozen config와 `--partition internal_evaluation`으로 1,416쌍을 실행한다. 현재 runner는 fresh 디렉터리를 요구하며 부분 결과를 자동 재개/덮어쓰기하지 않는다. 변환·모델 실패는 원문 fallback을 기록하며 pair를 삭제하지 않는다. 실행 자체가 중단되면 완료된 평가라고 간주하지 않는다. 원시 출력과 backend call별 시간·입출력 token 수를 함께 보존한다.

## Downstream와 paired 분석

두 모델에 대해 같은 `rewritten.jsonl`을 평가한다. `--baseline-contract`는 아래 ExpA 계약을 각각 사용한다.

```text
followup_rel_4lang/artifacts/new_models_expA_20261115/analysis/expA_8b_20261114/qwen3/expA_qwen3/full/run_contract.json
followup_rel_4lang/artifacts/new_models_expA_20261115/analysis/expA_8b_20261114/internvl35/expA_internvl35/full/run_contract.json
```

`scripts/infer.py --help`의 경로 인자로 rewrite·평가 label·원본 allowlist·위 계약을 전달한다. 우선 `--limit-pairs 1`로 O anchor 및 생성 파서·label score 경로를 확인한다. 전체는 limit을 생략한다. Qwen3 배치 3, InternVL3.5 배치 1, 기존 system·decoding을 사용한다. **새 큐는 condition-major**이고 과거 ExpA의 O/T/R pair-major와 batch 동반 입력이 다르므로 O anchor agreement를 반드시 기록한다. 이 버전은 O만 재실행하며 R anchor 재실행의 일반적 동등성은 검증되지 않았다. 모델 실패로 중단된 부분 파일은 완성 결과로 분석하지 않는다.

```bash
python followup_rel_4lang/method_dev/scripts/evaluation.py \
  --predictions followup_rel_4lang/method_dev/artifacts/predictions_qwen3/predictions.jsonl \
  --baseline followup_rel_4lang/artifacts/new_models_expA_20261115/analysis/expA_8b_20261114/qwen3/expA_qwen3/full/predictions.jsonl \
  --labels followup_rel_4lang/method_dev/artifacts/audit_recheck/evaluation_labels_PRIVATE.jsonl \
  --split followup_rel_4lang/method_dev/artifacts/audit_recheck/split.json \
  --partition internal_evaluation \
  --output followup_rel_4lang/method_dev/artifacts/analysis_qwen3.json
```

Historical T/R은 별도 reference로 가져오고 새 O와 historical O의 label agreement를 기록한다. 조건 누락/중복은 오류로 중단한다. 생성 파싱 실패·모델 실패는 오답으로 포함한다. 10,000회 semantic-item cluster bootstrap, 95% CI, 사전 3개 primary contrast의 bootstrap-centered 양측 p에 Holm 보정을 계산한다. p는 bootstrap 근사 탐색치이며 독립 확증 검정이 아니다. Language-pair·worst-pair와 recovery/regression 수를 낸다. 전체 1,895쌍과 internal-evaluation 1,416쌍을 혼동하지 않는다. Calibration을 합친 전체 development 분석은 별도 sensitivity로 표기한다.

## Pivot 확장

`context_router.py`와 `scripts/route.py`는 aligned와 abstained referents를 모두 placeholder로 보호하고 EN 또는 calibration에서 고정한 model pivot으로 context만 번역한다. `pivot_policy_PENDING.json`은 **미확정**이며 자동 통과하지 않는다. 먼저 Step 3 게이트를 통과하고 calibration에서 정책을 고정해야 한다. 모델별 최적 pivot을 현재 기록에서 추정하지 않는다. Placeholder·field·숫자 검사는 자동화했지만 방향·부정·인접 의미의 cross-language 동등성은 독립 검토가 필요하다. RFA 성능 분석과 추가 대비는 아직 실행·검증되지 않았다.

## 자료 보존

작은 audit·분할·smoke 요약과 압축된 실제 smoke 원시 자료는 Git에 둔다. 그 외 method-only 입력, oracle 진단, 정답 label, 장시간 결과는 로컬 `artifacts/` 아래 분리한다. `scripts/audit.py`가 같은 lock에서 복원한다. `artifacts/smoke_archive.tar.gz`와 `.sha256`은 실제 한 화면 smoke·downstream·당시 소스 스냅샷을 포함하며 이미지는 포함하지 않는다. 어떤 결과도 mock 정확도를 실측처럼 보고하지 않는다.


## Qwen3 고정 LM 준비 명령

개인 캐시 환경변수를 위와 같이 설정하고 실행한다. `--download`를 생략하면 파일·용량·기존 캐시만 확인한다.

```bash
python followup_rel_4lang/method_dev/scripts/prepare_fixed_lm.py \
  --hf-home "$HF_HOME" --download \
  --manifest followup_rel_4lang/method_dev/artifacts/qwen3_8b_download_manifest.json
python followup_rel_4lang/method_dev/scripts/materialize_config.py \
  --template followup_rel_4lang/method_dev/configs/gcsa_qwen3_fixed_lm_v1.json \
  --hf-home "$HF_HOME" \
  --output followup_rel_4lang/method_dev/artifacts/fixed_lm_config.json
# 다운로드 manifest의 verified=true를 확인한 뒤 기존 추출 지시로 한 호출만 검사:
python followup_rel_4lang/method_dev/scripts/recheck_smoke.py \
  --config followup_rel_4lang/method_dev/artifacts/fixed_lm_config.json --stages extract \
  --output followup_rel_4lang/method_dev/artifacts/fixed_lm_extraction_probe.json
```

생성 config가 이미 있으면 새 경로를 사용한다. Snapshot의 모든 weight shard가 있어야 실제 pipeline preflight를 통과한다. 재점검용 `--extractor-prompt quoted_control`은 literal-copy 진단이며 primary extractor 조건이 아니다.
