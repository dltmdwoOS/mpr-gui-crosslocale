# 화면의 이름을 맞추면 위치 문제를 더 잘 풀까?

**같은 영어 화면을 보며 일본어 질문에 답하는 두 사례**다. 질문에서 출발점이 되는 이름과 실제로 답해야 하는 항목을 구분해서 보자.

| 예시 | 질문에서 찾는 이름 | 화면에서 할 일 | 정답 | 보기 언어 |
|---|---|---|---|---|
| UGIF에서 만든 관계 문제 | バッテリー → Battery | 보기 중 가장 가까운 위 항목 찾기 | **D · Notifications** | 영어 |
| MPR-GUI REL | アラーム → Alarm | 하단 탭에서 오른쪽으로 한 칸 이동 | **A · ストップウォッチ** | 일본어 |

## 모델이 받는 순서

**① 시스템 지시문 → ② 원본 화면 한 장 → ③ 질문과 보기, 답안 형식 지시 → ④ 모델이 문자 하나 생성**

아래는 Qwen3-VL-8B 기준이다. 두 문제에 쓰는 시스템 메시지는 같다. 각 예시의 사용자 메시지는 그림 뒤의 텍스트 전체를 한 번에 전달한다. 코드 블록 안의 빈 줄과 마지막 지시문도 실제 입력에 포함된다. 한국어 풀이, 정답, 좌표, OCR 목록은 풀이 프롬프트에서 제외된다.

```text
You are a GUI reasoning assistant. Inspect the GUI image and answer the multiple-choice question. Respond with exactly one label: A, B, C, or D.
```

## 1. UGIF에서 만든 문제 · Android 설정

**질문 뜻**　보기 중 배터리 위에 있는 항목으로서 가장 가까운 것은 무엇인가?

<a href="images/ugif.png"><img src="images/ugif.png" width="360" alt="영어 Android 설정 목록. Notifications 바로 아래에 Battery가 있다."></a>

[원본 화면 열기](images/ugif.png) · 1,080 × 2,280 px · Android Settings

### 원문 O로 풀 때

```text
“バッテリー” より上にある選択肢のうち、最も近いものはどれですか？ A: Network & internet B: Apps C: Connected devices D: Notifications

Respond with exactly one label: A, B, C, or D.
```

### 앱의 영어 명칭을 넣은 기준 조건 R_stem으로 풀 때

```text
“Battery” より上にある選択肢のうち、最も近いものはどれですか？ A: Network & internet B: Apps C: Connected devices D: Notifications

Respond with exactly one label: A, B, C, or D.
```

**정답은 D다.** 목록의 큰 제목만 따라가면 Battery 바로 위에 Notifications가 있다. 그 사이에 보이는 작은 글씨는 알림 항목의 설명이다. 질문의 ‘위’는 화면 전체에서 임의의 문자를 찾는다는 뜻이 아니라, 제시된 보기 중에서 고르는 관계다.

```text
위쪽      A   Network & internet       y =  835
          C   Connected devices        y = 1050
          B   Apps                     y = 1265
          D   Notifications            y = 1480   ← 가장 가까운 위쪽 보기
              Battery                  y = 1695   ← 기준점
아래쪽        Storage                             (보기 밖)
```

y는 원본 화면의 위에서 아래로 증가하는 텍스트 상자 중심 좌표다. Battery보다 작은 값 중 가장 큰 값은 1480이다. **정답을 결정하는 간격은 215 px**이다. 네 보기와 Battery 모두 실제 PP-OCRv5 인식 목록에 있었다. 이 사실만으로 자동 매칭 성공을 판단할 수는 없다.

### 이 한 문제로 비교하는 일곱 가지 입력

화면과 보기 순서는 모두 같다. 표의 표현은 해당 조건을 만드는 방법을 설명한다.

| 조건 | 질문 본문에서 바뀌는 부분 | 확인할 내용 |
|---|---|---|
| O | “バッテリー” 유지 | 원문 성능 |
| V1 | Gemma가 추출한 이름을 OCR 목록과 LaBSE로 비교한다. 보류하면 원문 유지 | 자동 정렬의 실효성 |
| T | V1과 같은 추출 결과를 Gemma가 화면 없이 영어로 번역 | 일반 번역 대비 효과 |
| Quoted | 따옴표 안의 이름을 규칙으로 뽑고 V1과 같은 방식으로 매칭 | 추출기 필요성 |
| R_stem | 앱 번역 자료로 “Battery”를 직접 삽입 | 기준 이름을 정확히 주면 얻는 효과 |
| Matched | Which option is closest above “Battery”? | 질문 전체가 영어인 경우 |
| Masked | “バッテリー”를 “[1]”로 가림 | 기준 이름 없이도 보기를 추측할 수 있는지 |

동일한 문항에 따옴표를 뺀 버전도 있다. 이때 Quoted는 추출할 문자열이 없어 원문을 유지한다. 두 버전은 서로 독립된 문제가 아니다.

### 실제 실행 결과

이 문항에서 V1, T, Quoted가 모두 “Battery”로 바꿔 R_stem과 같은 입력이 됐다. 정답은 D다.

| 모델 | O | V1 | T | Quoted | R_stem | Matched | Masked |
|---|---|---|---|---|---|---|---|
| Qwen3-VL-8B | D | D | D | D | D | D | C |
| InternVL3.5-4B | C | C | C | C | C | D | A |

Qwen은 이미 맞히던 문제다. InternVL은 정확한 이름을 넣어도 C를 골랐고, 영어 질문에서만 맞혔다. 이 한 사례로 문맥 언어가 오답의 원인이었다고 확정할 수는 없다. [전체 결과](../UGIF_REL_RESULTS_KO.md)

## 2. MPR-GUI REL · 시계 앱

**질문 뜻**　화면 하단의 알람 탭 바로 오른쪽에 있는 요소는 무엇인가?

[![영어 시계 앱. 하단에 World Clock, Alarm, Stopwatch, Timer 탭이 차례로 있다.](images/mpr.png)](images/mpr.png)

[원본 화면 열기](images/mpr.png) · 2,746 × 1,908 px · 화면 위 제목과 하단 탭에 모두 Alarm이 보인다.

### 원문 O로 풀 때

```text
画面下部の「アラーム」タブの右に直接配置されている要素はどれですか？ A: ストップウォッチ B: 世界時計 C: タイマー D: 編集

Respond with exactly one label: A, B, C, or D.
```

### 실제 자동 정렬 V1으로 풀 때

```text
画面下部の「Alarm」タブの右に直接配置されている要素はどれですか？ A: ストップウォッチ B: 世界時計 C: タイマー D: 編集

Respond with exactly one label: A, B, C, or D.
```

```text
하단 탭    World Clock   │   Alarm   │   Stopwatch   │   Timer
보기           B             기준점 ───→     A             C
```

**정답은 A다.** ‘화면 하단의 탭’이라는 일본어 문맥이 위쪽 제목과 아래쪽 Alarm을 구분한다. 오른쪽에 있는 Stopwatch는 일본어 보기의 ストップウォッチ에 해당한다. D의 編集은 왼쪽 위 Edit다.

이 사례에서는 자동 정렬이 본문의 アラーム만 Alarm으로 바꿨다. **Qwen3-VL-8B는 O와 V1에서 모두 정답**이었다. 이름을 맞췄어도 기존에 맞히던 문제라 정답률 변화는 0이다.

<details>
<summary>Qwen3-VL-8B의 저장된 V1 전체 프롬프트 보기 · 채팅 템플릿 포함</summary>

```text
<|im_start|>system
You are a GUI reasoning assistant. Inspect the GUI image and answer the multiple-choice question. Respond with exactly one label: A, B, C, or D.<|im_end|>
<|im_start|>user
<|vision_start|><|image_pad|><|vision_end|>画面下部の「Alarm」タブの右に直接配置されている要素はどれですか？ A: ストップウォッチ B: 世界時計 C: タイマー D: 編集

Respond with exactly one label: A, B, C, or D.<|im_end|>
<|im_start|>assistant
```

이미지 자리 표시자는 위의 영문 시계 화면 한 장을 뜻한다. 원시 생성 문자열은 `A`였다. 모델 내부의 이미지 크기 조정·토큰화 전 원본을 문서에 실었다.
</details>

## 3. 벤치마크 형식과 이번 실험의 차이

| 검증 항목 | 확인한 사실 |
|---|---|
| [UGIF 원 과제](https://github.com/google-research/google-research/tree/master/ugif) | Android 조작 지시와 행동 시퀀스다. 이 화면에서 원래 기록된 행동은 **Network & internet 탭하기**다. 위 질문과 정답 D는 이번 연구가 기존 UI 좌표와 번역 자료에서 만든 것이다. UGIF 공식 행동 수행 점수로 보고하면 안 된다. |
| [MPR-GUI-Bench 원 자료](https://huggingface.co/datasets/chenruihan/MPR-GUI-Bench) | 일본어 원본의 질문·A–D 보기와 O가 일치하고, 일본어와 영어 원본 정답은 모두 A다. 원래 일본어 문항의 화면을 동일 문항의 영어 화면으로 교체했다. V1은 본문 한 곳만 바꿨다. |
| 공통 평가 방식 | 이 레포의 `english_fixed`와 `mpr_label_only_v1`을 적용한다. 시스템과 사용자 메시지 모두 단일 라벨을 요구한다. 이 문구는 연구용 공통 설정이다. MPR V1은 저장된 렌더링과 문자 단위로 대조했다. |
| 해석 범위 | UGIF는 영어 보기와 세로 목록을 쓴다. MPR 예시는 일본어 보기를 영어 탭에 대응시키는 과정도 필요하다. 두 예시의 난도가 같다고 가정하지 않는다. |

UGIF test 265개 과제의 1,647개 화면 기록 중 104개 화면에서 274개 관계 문제를 만들었다. 5개 질문 언어와 인용 여부를 적용한 총 2,664행 중 1,818행(68.2%)이 Android Settings다. 다섯 언어가 모두 있는 문제는 247개다. 표본 수를 해석할 때는 같은 화면과 질문이 반복된다는 점을 고려해야 한다.

### 검증용 식별자

| 항목 | 값 |
|---|---|
| UGIF test 과제 / 화면 인덱스 | `10436` / `1` (0부터 시작) |
| UGIF 파생 행 | `a08d566ad8003456e37f485b-above-1-ja` |
| MPR 교차 평가 행 | `cross_locale::rel::2/clock_10.png::q=ja::gui=en` |
| MPR V1 실행 | `cross-locale-e0469d4ec851` |

[UGIF 실험 계획](../UGIF_REL_KO.md) · [문항 생성과 정답 검산](../../heldout_followup/ugif/data.py) · [조건 구성과 모델 입력](../../heldout_followup/ugif/run.py) · [라벨 지시문](../../../../01_code/src/mpr_crosslocale/inference/prompts.py)
