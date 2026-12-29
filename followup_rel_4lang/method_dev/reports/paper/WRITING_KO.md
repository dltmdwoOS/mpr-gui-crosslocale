# 논문의 중심 주장과 영문 초안

[근거와 포함 범위](README_KO.md) · [모델별 수치와 95% 구간](TABLES.md)

**다국어 GUI에서 어떤 표현을 바꾸면 어떤 판단이 달라지는가?** 화면의 글자를 읽어야 하는 상대 위치 문항에서 언어 일치의 이점이 컸다. 질문 속 요소 명칭을 화면 언어의 병렬 문항 표현으로 바꾸면 일반 번역보다 일관되게 높은 정답률을 보였다. 자동 정렬로도 기준 요소를 더 자주 찾았지만, 이미 맞혔던 문제와 여전히 틀리는 문제가 남아 객관식 정답률의 개선 폭은 작았다.

## 본문 흐름

| 연구 질문 | 제시할 증거 | 해석의 한계 |
|---|---|---|
| **RQ1. When does a mismatch between question and interface languages matter?** | 6개 능력에서 출발해 REL의 화면 글자 의존성으로 좁힌다. 초기 두 모델에서 언어 일치 이득의 집단 차이는 +12.13, +12.57%p였다. | 문항 속성의 관찰적 비교다. 이 차이를 자동 편집으로 회복할 수 있는 양으로 해석하면 안 된다. |
| **RQ2. How much does the wording of interface references matter relative to the surrounding context?** | O/R/C/F에서 명칭과 문맥을 분리한다. 이어 별도의 O/T/R에서 동일한 지정 표현에 병렬 문항 표현 또는 독립 번역을 넣어 비교한다. | 병렬 문항의 표현은 실제 화면과 다를 수 있다. C의 하락도 보고하고 문맥과 혼합 언어의 영향을 열어 둔다. |
| **RQ3. When does automatic alignment help locate an element and answer the question?** | 동결 V1의 위치 적중과 객관식 결과를 연결한 다음 7모델 REL, 동일 조건 대조군, UGIF 파생 REL, 전체 6차원 순으로 적용 범위를 제시한다. | 단일 모델의 위치 진단, 두 모델의 후속 비교, 7모델의 REL 평균이 각각 뒷받침하는 주장을 구분한다. |

## 결과 절에서 설명할 두 장면

**위치를 새로 맞힌 254쌍을 따라가면** 객관식은 149쌍에서 이미 맞았다. 그중 8쌍은 편집 뒤 틀렸고, 원래 틀린 105쌍 중 44쌍은 맞혔다. 나머지 61쌍은 위치를 맞히고도 오답이었다. 이 하위집합에서 순증은 36건이고 전체 1,896쌍에서는 57건이다. 위치 과제는 짧은 기준 요소 설명을, 객관식은 본문과 보기를 사용했다. 모델이 내부적으로 어떤 순서로 추론했는지, 무엇이 정답 변화를 일으켰는지는 이 결과로 결정할 수 없다. [연결된 예측 검산](../phase_b/details.json)

**같은 위치를 편집해도 표현에 따라 결과가 달랐다.** 후속 6,200쌍에서 V1이 허용한 위치에 일반 번역을 넣은 조건에 비해 V1은 두 모델에서 각각 +0.97%p였다. 원문 대비 변화는 +0.37, +0.85%p로 두 구간 모두 0을 포함했다. 다른 화면에서 OCR 후보를 가져오면 정답률과 편집량이 함께 떨어졌다. 이 세 비교를 나란히 두어 잘못된 후보의 손실, 번역 대비 이득, 원문 대비 실용성을 구분한다. 표현을 덧붙이는 Inline도 함께 보고한다. [후속 비교](../phase_b/README_KO.md) · [화면 대조 수치](../review/rescore.json)

## 영문 초안

### Title

When Interface Languages Differ from User Questions: The Role of Element Names in Multilingual GUI Reasoning

### Abstract

A user may ask about an interface element in a language different from the one on the screen. We examine when this mismatch affects visual question answering and how much the wording of element names matters. We cross six question languages with six interface languages for 2,195 GUI items. In relative location questions, two models showed an adjusted language concordance advantage about 12 percentage points larger for items that required reading screen text than for those that did not. In a controlled comparison across seven models, substituting names from parallel questions in the interface language outperformed translating the same annotated expressions by 8.38 to 16.19 percentage points. We then tested whether matching selected names in the question stem to text recognized on the screen could help without annotations. On 1,896 linked pairs, this intervention improved grounding by 11.50 percentage points and multiple-choice accuracy by 3.01 points for Qwen3-VL-8B. Across seven models, mean relative location accuracy rose by 1.31 points. Applying the intervention across all six capabilities reduced overall accuracy by 0.15 points for Qwen3-VL-8B. These findings identify a specific benefit of reference alignment and limits to its use across tasks.

### Discussion and conclusion

The choice of a localized expression mattered even when the translated spans were fixed. Parallel questions supplied useful wording, although their expressions may differ from the labels visible on the screen. When names had to be identified and matched automatically, the effect on relative location accuracy varied across evaluation settings. On the linked subset excluding Thai in either role, grounding improved by 3.69 percentage points, while the estimated change in multiple-choice accuracy was −0.21 points (95% CI, −1.79 to 1.37). Both models improved on a derived Android task with English screens, but the intervals for their gains over the original input on previously examined MPR-GUI follow-up items included zero. Evaluations of multilingual GUI systems should measure element localization and final answers separately and report where changing the question can hurt performance.

## 집필 시 확인할 경계

- 초기 [GLMM](../../../../01_code/results/analysis/REL_TEXT_DEPENDENCY_GLMM_REPORT_KO.md)의 Qwen은 Qwen2.5-VL-7B다. 자동 정렬과 연결된 위치 진단의 Qwen3-VL-8B와 구분한다. 302/64는 [팀 최종 판정](../../../../annotation/rel_text_dependency/outputs/rel_annotations_integrated_366.csv)이다. [지침](../../../../annotation/rel_text_dependency/GUIDELINE_PILOT_V1_KO.md)의 가림 기준은 대상과 기준 요소 모두에 적용된다. [도구 설명](../../../../annotation/rel_text_dependency/README_KO.md)과 [보기 표시 코드](../../../../annotation/rel_text_dependency/static/app.js)는 정답 표시를 지원한다. 따라서 수집 당시 설정을 확인하기 전에는 정답을 가렸다고 쓰지 않는다. 합의본만으로 독립 주석자 간 일치도를 추정할 수 없다.
- O/T/R의 T는 본문과 보기의 지정 명칭 번역이다. V1은 자동으로 찾은 본문 명칭만 바꾸고 보기는 유지한다. 병렬 표현을 넣은 R과 V1의 효과를 나눠 회복률을 만들지 않는다.
- 7모델 REL 평균은 일치 방향까지 포함한 모델별 가용 쌍 기준이다. 불일치 공통 표본과 후속 208문항은 별도 표본이다. 후속 문항은 개발 중 이미 관찰했다. UGIF 결과는 영어 화면과 보기를 사용한 파생 객관식 과제로 한정한다.
- 전체 6차원 비교는 Qwen3-VL-8B 한 모델에서만 수행했다. 생성 답을 기준으로 REL은 124건 늘고 나머지 다섯 능력은 합계 241건 줄었다. 언어별 민감도, 모델 간 장비·배치 차이와 누락된 원문 예측은 표 주석에 남긴다.
