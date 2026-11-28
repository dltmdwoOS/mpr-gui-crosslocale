"""CUAI 다국어 GUI 연구 실험 전체 해설 HTML 생성 -> Chrome headless로 PDF.
수치 출처: paper_plan_20261112/논문정리_20261122/논문용_실험결과_전체정리_20261122.md (6개 언어·7모델),
          paper_plan_20261112/논문정리_20261122/사실표_이전실험_20261122.md (여름·4개 언어·메소드 개발),
          paper_plan_20261112/전체정리_20261118/실험_전체정리_20261118.md (진행 시기).
예시: examples.html (결과 파일에서 그대로 옮긴 문항·응답, 출처는 각 예시 아래).
사용법: python3 -I make_explainer.py
"""
import html
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "CUAI_다국어GUI_실험전체해설.html"
E = html.escape


def sbars(title, rows, lo, hi, note="", unit="%p"):
    """rows: (label, [(series, value, extra_text, cls), ...]); signed bars around 0."""
    z = (0 - lo) / (hi - lo) * 100
    out = [f'<div class="chart"><div class="ctitle">{title}</div>']
    for label, series in rows:
        out.append(f'<div class="crow"><div class="clabel">{label}</div><div class="cbars">')
        for key, v, extra, cls in series:
            p = (v - lo) / (hi - lo) * 100
            left, width = (min(z, p), abs(p - z))
            sign = "+" if v > 0 else ""
            out.append(
                f'<div class="bar-line"><span class="sk">{key}</span><div class="track">'
                f'<div class="zero" style="left:{z:.2f}%"></div>'
                f'<div class="bar {cls}" style="left:{left:.2f}%;width:{width:.2f}%"></div></div>'
                f'<span class="val">{sign}{v:.1f}{unit} <small>{extra}</small></span></div>')
        out.append('</div></div>')
    if note:
        out.append(f'<div class="cnote">{note}</div>')
    out.append('</div>')
    return "\n".join(out)


M7 = ["Qwen3-VL-8B", "Qwen3-VL-4B", "InternVL2.5-8B", "InternVL3.5-8B", "InternVL3.5-4B", "UI-TARS-1.5-7B", "MiniCPM-V 4.5"]

parts = []
A = parts.append

# ------------------------------------------------------------------ cover
A("""
<section class="cover">
  <div class="kicker">CUAI 9기 MM2팀 · 다국어 GUI 이해 연구 · 실험 전체 해설</div>
  <h1>질문과 화면의 언어가 다르면<br>AI는 헷갈릴까?</h1>
  <p class="sub">앱 화면을 보고 답하는 AI에게 화면과 다른 언어로 물었을 때 무슨 일이 생기는지, 여름 실험부터 해결 방법까지 모든 실험을 예시와 함께 정리했습니다.</p>
  <table class="meta">
    <tr><th>모델</th><td>주 모델 5개: Qwen3-VL-8B, InternVL2.5-8B, InternVL3.5-8B, UI-TARS-1.5-7B, MiniCPM-V 4.5<br>보충 2개: Qwen3-VL-4B, InternVL3.5-4B<br>여름 실험: Qwen2.5-VL-7B, InternVL2.5-8B</td></tr>
    <tr><th>데이터</th><td>MPR-GUI-Bench의 앱 화면 스크린샷과 객관식 문제(보기 A–D). 같은 화면이 여러 언어로 현지화되어 있습니다.</td></tr>
    <tr><th>언어</th><td>영어(en), 중국어(zh), 태국어(th), 러시아어(ru), 프랑스어(fr), 일본어(ja)</td></tr>
    <tr><th>실험 기간</th><td>2026년 여름 ~ 2026-11-22 (결과 파일 날짜 기준)</td></tr>
    <tr><th>팀</th><td>배기현 · 이승재</td></tr>
    <tr><th>작성</th><td>2026-11-24. 수치는 분석 결과 정리본(2026-11-22)과 이전 실험 사실표에서 옮겼고, 모델을 새로 돌리지는 않았습니다.</td></tr>
  </table>
  <div class="howto">
    <b>이 문서를 읽는 법</b><br>
    1장 요약만 읽어도 연구 전체가 보이도록 썼습니다. 2장과 3장에서 문제 상황과 실험 장치를, 4장에서 연구가 진행된 순서를 설명합니다. 5장은 최종 결과(6개 언어, 7개 모델)를 질문별로, 6장은 해결 방법을 다룹니다. 7장에는 실제 문항과 모델 답을 예시로 실었고, 8장에서는 이 결과로 말할 수 있는 것과 없는 것을 나눴습니다.
  </div>
</section>
""")

# ------------------------------------------------------------------ 1 summary
A("""
<section>
<h2><span class="num">1</span>한 쪽 요약</h2>
<p class="lead">중국어로 된 알람 앱 화면을 AI에게 보여 주고 영어로 “<b>Ringtone</b> 아래에 뭐가 있어?”라고 물었다고 해 봅시다. 화면에는 Ringtone이라는 글자가 없고 중국어 <b>铃声</b>(벨소리)만 적혀 있습니다. 사람이라면 둘이 같은 것이라는 걸 알고 铃声을 찾아 그 아래를 보겠지만, AI도 그렇게 할까요?</p>
<p>이 연구는 화면을 보고 답하는 AI(시각언어모델)에게 <b>질문 언어와 화면 언어를 바꿔 가며</b> 같은 문제를 풀게 해서, 언어가 다르면 얼마나 틀리는지, 왜 틀리는지, 그리고 어떻게 줄일 수 있는지를 실험했습니다.</p>

<div class="finding"><div class="fn">발견 1</div><div>
<b>언어가 다르면 덜 맞히지만, 손해는 “화면 글자로 위치를 찾는 문제”에 몰려 있었다.</b><br>
전체 문제에서 언어가 같을 때와 다를 때의 정답률 차이는 1.4~4.0%p로 작았습니다. 그런데 “○○ 아래에 무엇이 있나” 같은 위치 관계(REL) 문제만 보면 4.2~10.8%p로 2.6~4.2배 커졌습니다. 위치 문제 중에서도 화면 글자를 읽어야 기준을 찾을 수 있는 문제에서만 차이가 났고, 글자 없이 풀 수 있는 문제에서는 차이의 근거가 없었습니다(일곱 모델 중 여섯).
</div></div>

<div class="finding"><div class="fn">발견 2</div><div>
<b>원인은 문장의 언어가 아니라 질문 속 “이름”이 화면 글자와 다르다는 점이었다.</b><br>
문장은 그대로 두고 Ringtone만 화면에 적힌 铃声으로 바꾸면 일곱 모델 모두 4.7~12.0%p 올랐습니다. 반대로 이름은 두고 문장만 화면 언어로 바꾸면 1.5~4.1%p 떨어졌습니다.
</div></div>

<div class="finding"><div class="fn">발견 3</div><div>
<b>번역기로 바꾸는 것만으로는 메워지지 않았고, 화면에 실제로 적힌 글자가 필요했다.</b><br>
질문 속 이름과 보기를 기계 번역하면 모델마다 결과가 엇갈렸습니다(오른 모델 1, 떨어진 모델 2, 근거 없음 4). 번역 대신 화면에 적힌 글자를 넣으면 번역보다 일곱 모델 모두 8.4~16.2%p 더 맞혔고, 이 연구에서 가장 일관된 결과입니다.
</div></div>

<div class="finding"><div class="fn">발견 4</div><div>
<b>AI가 화면 글자를 보고 질문을 스스로 고치게 하자 Qwen3에서는 올랐지만, 모든 모델에 통하지는 않았다.</b> <span class="tag">예비</span><br>
OCR로 화면 글자 목록을 만들고 모델 자신이 질문 속 이름을 그 목록의 글자로 바꾸게 했습니다. Qwen3-VL-8B는 +5.4%p(태국어 화면 +27.7%p) 올랐지만 InternVL3.5-8B(−2.2%p)와 UI-TARS(−5.8%p)는 떨어졌습니다.
</div></div>

<div class="caution"><b>주의할 점.</b> 객관식 문제와 정지된 스크린샷으로 잰 결과이고, 실제로 앱을 조작하는 과제는 아닙니다. 질문 속 이름과 화면 글자의 대응은 사람이 검수하지 않고 기계적 점검만 했습니다. 모델마다 실행 장비와 배치가 달라서 모델끼리 정답률을 비교하지는 않습니다. 발견 4는 분석 계획 없이 낸 예비 결과이고 4개 모델만 돌렸습니다.</div>
</section>
""")

# ------------------------------------------------------------------ 2 why
A("""
<section>
<h2><span class="num">2</span>무엇을 알고 싶었나</h2>
<h3>질문과 화면의 언어가 어긋나는 상황</h3>
<p>요즘 AI는 스크린샷을 보고 “설정 버튼은 어디 있어?”, “이 메뉴 아래에 뭐가 있어?” 같은 질문에 답하고, 나아가 직접 앱을 조작하기도 합니다. 그런데 사용자가 쓰는 언어와 앱 화면의 언어가 항상 같지는 않습니다. 해외 앱을 쓰거나, 휴대폰 언어 설정과 앱 언어가 다르거나, 여러 나라 사용자가 같은 AI를 쓰는 경우가 그렇습니다.</p>
<div class="figrow">
  <figure><img src="clock_en_5.jpg"><figcaption>영어 화면</figcaption></figure>
  <figure><img src="clock_zh_5.jpg"><figcaption>중국어 화면</figcaption></figure>
  <figure><img src="clock_th_5.jpg"><figcaption>태국어 화면</figcaption></figure>
  <div class="figtext">
    <p>실험에 쓴 실제 화면입니다. 같은 알람 설정 화면이 언어별로 현지화되어 있습니다.</p>
    <p>영어 화면에서 “Ringtone 아래에 무엇이 있나요?”라고 물으면 AI는 화면에서 Ringtone이라는 글자를 찾으면 됩니다. 하지만 같은 영어 질문을 중국어 화면에 던지면, AI는 <b>Ringtone = 铃声</b>이라는 걸 먼저 알아내야 하고, 태국어 화면이라면 태국어 글자를 읽어 내야 합니다.</p>
    <p class="small">출처: MPR-GUI-Bench (CC-BY-NC-4.0), rel::3/clock_5.jpg</p>
  </div>
</div>

<h3>다섯 가지 연구 질문</h3>
<table class="t">
<tr><th style="width:52px">질문</th><th>내용</th><th style="width:150px">답한 실험</th></tr>
<tr><td>RQ1</td><td>질문 언어와 화면 언어가 다르면 정답률이 얼마나 떨어지고, 그 손해는 어떤 문제에 몰리는가?</td><td>6×6 실험, REL 글자 의존성 분석</td></tr>
<tr><td>RQ2</td><td>손해는 질문 <b>문장</b>의 언어에서 오는가, 질문 속 <b>이름</b>이 화면 글자와 달라서 오는가?</td><td>REL O/R/C/F 실험</td></tr>
<tr><td>RQ3</td><td>질문을 기계 번역하면 메울 수 있는가?</td><td>실험 A (O/T/R)</td></tr>
<tr><td>RQ4</td><td>질문 본문 속 이름과 보기 A–D 중 어디를 화면 글자로 맞추는 게 더 중요한가?</td><td>R_stem/R_opts 실험</td></tr>
<tr><td>RQ5</td><td>AI가 화면 글자를 읽고 질문을 스스로 고치면 손해를 줄일 수 있는가?</td><td>메소드 실험</td></tr>
</table>

<h3>왜 이것이 문제인가</h3>
<p>다국어 AI 평가는 보통 “영어 질문 + 영어 화면”이나 “중국어 질문 + 중국어 화면”처럼 언어를 맞춰서 합니다. 그래서 둘이 어긋날 때 성능이 얼마나 떨어지는지, 그리고 떨어진다면 번역 같은 간단한 처리로 해결되는지 아니면 다른 것이 필요한지는 잘 알려져 있지 않습니다. 이 연구는 같은 화면과 같은 정답을 그대로 두고 질문만 바꿔서, <b>무엇을 바꿨을 때 정답률이 달라지는지</b>를 하나씩 떼어 보는 방식으로 이 질문에 답합니다.</p>
</section>
""")

# ------------------------------------------------------------------ 3 setup
A("""
<section>
<h2><span class="num">3</span>실험 장치</h2>
<h3>3.1 데이터: 같은 화면, 여러 언어</h3>
<p>MPR-GUI-Bench는 같은 앱 화면을 여러 언어로 현지화한 스크린샷과, 화면에 대한 객관식 문제(보기 A–D)를 함께 제공합니다. 문제도 언어마다 같은 뜻으로 번역되어 있어서 “영어 질문 + 중국어 화면”처럼 질문과 화면을 자유롭게 짝지을 수 있습니다. 이 연구는 그중 6개 언어를 썼습니다.</p>
<p>문제는 여섯 가지 유형으로 나뉩니다. 이 연구의 중심은 <b>REL(위치 관계)</b> 유형입니다.</p>
{TYPES}
<p>REL 366문항은 다시 둘로 나눴습니다. 화면 글자를 읽어야 기준 요소를 찾을 수 있는 문항(<b>의존</b>, 302문항)과 아이콘·모양만으로도 찾을 수 있는 문항(<b>독립</b>, 64문항)입니다. “Ringtone 아래”처럼 글자로 된 메뉴 이름이 기준이면 의존 문항입니다. 이 구분은 여름 실험 때 사람이 직접 라벨을 붙였습니다.</p>

<h3>3.2 모델</h3>
<table class="t compact">
<tr><th>모델</th><th>역할</th><th>특징</th><th>실행 환경</th></tr>
<tr><td>Qwen3-VL-8B-Instruct</td><td>주</td><td>범용 시각언어모델</td><td>RTX 4090</td></tr>
<tr><td>InternVL2.5-8B</td><td>주</td><td>여름 실험에서도 쓴 모델(6×6은 4090에서 다시 실행)</td><td>RTX 4090, 배치 1</td></tr>
<tr><td>InternVL3.5-8B</td><td>주</td><td>InternVL 최신판</td><td>RTX 4090, 배치 1</td></tr>
<tr><td>UI-TARS-1.5-7B</td><td>주</td><td>GUI 조작에 특화해 학습한 모델</td><td>RTX 4090, 배치 1</td></tr>
<tr><td>MiniCPM-V 4.5</td><td>주</td><td>범용 시각언어모델</td><td>RTX 4090, 배치 1</td></tr>
<tr><td>Qwen3-VL-4B-Instruct</td><td>보충</td><td>같은 계열 작은 모델</td><td>RTX 4090, 배치 1</td></tr>
<tr><td>InternVL3.5-4B</td><td>보충</td><td>같은 계열 작은 모델</td><td>RTX 4090, 배치 1</td></tr>
<tr><td>Qwen2.5-VL-7B</td><td>여름만</td><td>여름 실험의 주 모델</td><td>확인 필요</td></tr>
</table>
<p>모든 모델은 같은 영어 시스템 지시를 받고, 무작위성 없이(greedy) 보기 글자 하나(A–D)만 답하게 했습니다. 모델마다 장비·배치가 조금씩 달라서, 모델끼리 정답률을 비교하지 않고 <b>같은 모델 안에서 조건끼리</b>만 비교합니다.</p>

<h3>3.3 문제 한 번은 이렇게 풀린다</h3>
{ONECALL}

<h3>3.4 질문을 바꾸는 방법 (조건)</h3>
<p>화면과 정답은 그대로 두고 질문만 바꿉니다. “영어 질문 + 중국어 화면”을 예로 들면 조건은 아래와 같습니다. 예시 문장은 이해를 돕기 위해 줄여 쓴 것이고, 실제 문항은 7장에 있습니다.</p>
<table class="t">
<tr><th style="width:62px">조건</th><th>무엇을 바꾸나</th><th>예시 (영어 질문 → 중국어 화면)</th></tr>
<tr class="grp"><td colspan="3">기본</td></tr>
<tr><td><b>O</b></td><td>원래 질문 (질문 언어 그대로)</td><td>What is below <b>Ringtone</b>?</td></tr>
<tr class="grp"><td colspan="3">REL O/R/C/F 실험: 문장과 이름을 따로 바꾸기</td></tr>
<tr><td><b>R</b></td><td>문장은 그대로, <b>이름만 화면에 적힌 글자로</b></td><td>What is below <b>铃声</b>?</td></tr>
<tr><td><b>C</b></td><td><b>문장만 화면 언어로</b>, 이름은 원래대로</td><td><b>Ringtone</b> 下面是什么?</td></tr>
<tr><td><b>F</b></td><td>문장과 이름 모두 화면 언어로 (화면 언어 원문)</td><td><b>铃声</b> 下面是什么?</td></tr>
<tr class="grp"><td colspan="3">실험 A: 번역과 비교</td></tr>
<tr><td><b>T</b></td><td>문장은 그대로, 질문 속 이름과 보기 A–D를 화면을 보지 않는 번역 모델(Gemma 3 12B)로 화면 언어로 번역</td><td>What is below <b>铃声</b>? 보기 B는 화면의 只响一次 대신 번역어 一次</td></tr>
<tr><td><b>R</b></td><td>질문 속 이름과 보기 A–D를 화면에 적힌 글자로</td><td>What is below <b>铃声</b>? 보기도 화면 글자</td></tr>
<tr class="grp"><td colspan="3">R_stem/R_opts 실험: 본문과 보기를 따로</td></tr>
<tr><td><b>R_stem</b></td><td>질문 본문의 이름만 화면 글자로, 보기는 원래대로</td><td>What is below <b>铃声</b>? 보기는 영어</td></tr>
<tr><td><b>R_opts</b></td><td>보기 A–D만 화면 글자로, 본문은 원래대로</td><td>What is below Ringtone? 보기는 화면 글자</td></tr>
<tr class="grp"><td colspan="3">메소드: 정답 없이 AI가 직접 고치기</td></tr>
<tr><td><b>M_S</b></td><td>OCR 화면 글자 목록을 보고, 평가 모델 자신이 본문 이름을 목록의 글자로 바꿈</td><td>What is below <b>铃声</b>? (모델이 고른 글자)</td></tr>
<tr><td><b>M_H</b></td><td>M_S + 보기 A–D를 화면 언어로 번역</td><td>본문 이름 교체 + 보기 번역</td></tr>
</table>
<p>R·R_stem·R_opts에 넣는 “화면에 적힌 글자”는 같은 문제의 화면 언어판에서 가져온 표현입니다. 즉, 실제 사용할 때는 알 수 없는 <b>정답 정보</b>를 쓴 조건이라 “이름을 맞추면 얼마나 오르는가”를 재는 실험용 조건입니다. 메소드(M_S, M_H)만 정답 정보 없이 동작합니다.</p>

<h3>3.5 무엇을 재는가</h3>
<table class="t compact">
<tr><th>지표</th><th>계산</th><th>뜻</th></tr>
<tr><td>정답률</td><td>맞힌 문제 ÷ 전체 문제</td><td>조건마다 계산</td></tr>
<tr><td>일치 이점 (단순)</td><td>언어가 같은 6칸 정답률 − 다른 30칸 정답률</td><td>언어가 다를 때 잃는 정답률</td></tr>
<tr><td>일치 이점 (보정)</td><td>문항 난이도를 통계 모형(GLMM)으로 고려한 같은 값</td><td>문항 구성 차이를 걸러낸 값</td></tr>
<tr><td>조건 차이</td><td>예: R−O = R 정답률 − O 정답률</td><td>그 부분을 바꿨을 때 오른(+) 또는 떨어진(−) 정답률</td></tr>
</table>
<p>%p(퍼센트포인트)는 두 정답률의 단순한 차이입니다. 예를 들어 72.7%에서 84.5%로 오르면 +11.8%p입니다.</p>

<h3>3.6 숫자를 읽는 법</h3>
<div class="box">
<p><b>대괄호 [ ]는 95% 신뢰구간입니다.</b> 문항을 무작위로 다시 뽑아 차이를 10,000번 다시 계산하는 방식(문항 단위 bootstrap)으로 구했습니다. 구간이 0을 포함하지 않으면 차이의 방향이 비교적 안정적이라고 읽습니다. 구간이 0을 포함하면 “차이가 없다”가 아니라 “<b>차이가 있다는 근거가 부족하다</b>”로 읽습니다.</p>
<p><b>분석 규칙은 결과를 보기 전에 고정했습니다.</b> 어떤 비교를 주 분석으로 할지, 어떻게 보정할지를 미리 문서로 정해 두고 그대로 돌렸습니다. 여러 비교를 함께 할 때는 Holm 방식으로 p값을 보정했습니다. 메소드 6개 언어 결과만 이 계획 없이 낸 기술 통계라 <span class="tag">예비</span>로 표시합니다.</p>
<p><b>태국어는 따로 표시합니다.</b> 일부 모델이 태국어 화면 글자를 잘 읽지 못하는 것으로 보여서, 모든 분석에서 태국어를 뺀 결과도 함께 냈습니다. 이 문서의 “태국어 화면 성적”은 같은 조건에서 <b>태국어 화면 정답률 ÷ 영어 화면 정답률</b>로 계산한 간접 지표이고, 0.7 미만을 “낮음”으로 봅니다. 0.7은 결과를 본 뒤 정한 기준입니다.</p>
</div>
</section>
""")

# ------------------------------------------------------------------ 4 timeline
A("""
<section>
<h2><span class="num">4</span>연구가 진행된 순서</h2>
<p>실험은 처음부터 지금 모양으로 계획된 것이 아닙니다. 여름 실험에서 손해가 위치 문제에 몰린다는 걸 발견했고, 그 원인을 좁혀 가는 실험을 하나씩 더했습니다. 원인이 보이자 해결 방법을 만들었고, 마지막에 언어와 모델을 늘려 전부 다시 확인했습니다.</p>
<div class="flow">
  <div class="fstep">① 여름<br>6×6<br><small>2모델</small></div><div class="farr">→</div>
  <div class="fstep">② REL<br>O/R/C/F<br><small>4개 언어</small></div><div class="farr">→</div>
  <div class="fstep">③ 최신 모델<br>재실험</div><div class="farr">→</div>
  <div class="fstep">④ 본문/보기<br>분리</div><div class="farr">→</div>
  <div class="fstep">⑤ 실험 A<br>번역 비교</div><div class="farr">→</div>
  <div class="fstep key">⑥ 6개 언어<br>7모델 확장</div><div class="farr">→</div>
  <div class="fstep">⑦ 메소드<br>개발</div><div class="farr">→</div>
  <div class="fstep key">⑧ 메소드<br>6개 언어</div>
</div>
<table class="t compact">
<tr><th>단계</th><th>시기</th><th>모델</th><th>언어</th><th>무엇을 했나</th><th>상태</th></tr>
<tr><td>① 여름 6×6</td><td>2026 여름</td><td>Qwen2.5-VL-7B, InternVL2.5-8B</td><td>6</td><td>질문 6 × 화면 6 조합, 2,195문항</td><td>문제 발견</td></tr>
<tr><td>② REL O/R/C/F</td><td>9~10월</td><td>같은 두 모델</td><td>4 (en zh th ru)</td><td>문장과 이름을 따로 바꾸기</td><td>원인 진단</td></tr>
<tr><td>③ 재실험</td><td>11/07~12</td><td>Qwen3-VL-8B, InternVL3.5-8B</td><td>6 / 4</td><td>①②를 최신 모델로 반복</td><td>재현 확인</td></tr>
<tr><td>④ R_stem/R_opts</td><td>11/09~10</td><td>Qwen3-VL-8B, InternVL3.5-8B</td><td>4</td><td>본문 이름과 보기를 따로 바꾸기</td><td>원인 세분</td></tr>
<tr><td>⑤ 실험 A</td><td>11/12~14</td><td>Qwen3-VL-8B 등</td><td>4</td><td>번역 질문과 화면 이름 질문 비교</td><td>대안 점검</td></tr>
<tr><td>⑥ 확장</td><td>11/15~22</td><td>7모델</td><td>6</td><td>②~⑤와 6×6을 6개 언어·7모델로 다시</td><td><b>최종 결과</b></td></tr>
<tr><td>⑦ 메소드 개발</td><td>11/15~17</td><td>Qwen3-VL-8B, 4B</td><td>4</td><td>정답 없이 질문을 고치는 방법 고르기</td><td>방법 결정</td></tr>
<tr><td>⑧ 메소드 6개 언어</td><td>11/19~20</td><td>4모델</td><td>6</td><td>고른 방법을 모델별로 적용</td><td><b>예비 결과</b></td></tr>
</table>
<p class="small">위치 지정(grounding, 화면에서 좌표를 찍는 과제) 실험도 4개 언어로 돌렸지만(11/09~10), 11/15에 연구 범위에서 뺐습니다. 참고값은 부록에 있습니다.</p>

<h3 class="step"><span class="sn">①</span>여름 실험: 언어가 다르면 얼마나 틀리나</h3>
<p><b>왜 했나.</b> 질문과 화면의 언어가 다를 때 정답률이 떨어지는지부터 확인해야 했습니다. 6개 언어를 질문 쪽과 화면 쪽에 모두 두고 36가지 조합을 전부 풀게 했습니다(모델당 2,195문항 × 36 = 79,020번).</p>
""" + sbars("여름 실험 · 문제 유형별 일치 이점 (보정, %p) · 클수록 언어가 다를 때 손해가 큼", [
    ("WF", [("Qwen2.5", 1.66, "", "c1"), ("InternVL2.5", 2.12, "", "c2")]),
    ("WI", [("Qwen2.5", 1.17, "", "c1"), ("InternVL2.5", 0.97, "", "c2")]),
    ("AU", [("Qwen2.5", 0.79, "", "c1"), ("InternVL2.5", 0.96, "", "c2")]),
    ("AP", [("Qwen2.5", 2.94, "", "c1"), ("InternVL2.5", 2.41, "", "c2")]),
    ("AEL", [("Qwen2.5", 3.18, "", "c1"), ("InternVL2.5", 3.97, "", "c2")]),
    ("REL (위치 관계)", [("Qwen2.5", 7.82, "", "c1"), ("InternVL2.5", 9.21, "", "c2")]),
], -1, 12, "GLMM 보정 일치 보너스. 출처: 여름 동결 저장소 rq2_concordance_bonus_by_dimension.") + """
<p><b>결과.</b> 전체로는 언어가 같을 때 3.4%p 더 맞혔습니다(두 모델 모두 +3.38, +3.39). 유형별로 나누니 REL에서 손해가 가장 컸습니다. REL을 다시 의존/독립으로 나누자 차이가 분명해졌습니다. 의존 문항에서는 일치 이점이 Qwen2.5 +11.7%p, InternVL2.5 +12.3%p였지만 독립 문항에서는 −0.4%p, −0.3%p로 근거가 없었습니다.</p>
<div class="takeaway">한 줄 결론: 언어가 달라서 생기는 손해는 화면 글자로 기준을 찾아야 하는 위치 문제에 몰려 있다. 그렇다면 무엇이 문제일까?</div>

<h3 class="step"><span class="sn">②</span>REL O/R/C/F: 문장 때문인가, 이름 때문인가</h3>
<p><b>왜 했나.</b> 영어 질문을 중국어 화면에 던지면 두 가지가 동시에 어긋납니다. 질문 <b>문장</b>이 화면과 다른 언어이고, 질문 속 <b>이름</b>(Ringtone)도 화면 글자(铃声)와 다릅니다. 둘 중 무엇이 원인인지 가르려고 둘을 하나씩 바꾼 네 조건(O, R, C, F)을 만들었습니다. 계산 부담 때문에 4개 언어(en, zh, th, ru)의 서로 다른 12방향으로 했습니다.</p>
""" + sbars("4개 언어 · 의존 문항 · 원래 질문 대비 변화 (%p)", [
    ("R−O 이름만 화면 글자로", [("Qwen2.5", 11.10, "[8.7, 13.5]", "c1"), ("InternVL2.5", 10.68, "[8.6, 12.7]", "c2")]),
    ("C−O 문장만 화면 언어로", [("Qwen2.5", -2.66, "[−4.4, −1.0]", "c1"), ("InternVL2.5", -0.06, "[−1.5, 1.4]", "c2")]),
    ("F−R 이름 맞춘 뒤 문장까지", [("Qwen2.5", 1.54, "[0.0, 3.1]", "c1"), ("InternVL2.5", 0.64, "[−1.3, 2.5]", "c2")]),
], -5, 15, "301문항, 3,576 quartet(같은 문항·같은 언어쌍의 네 조건 묶음). 문항 bootstrap 10,000회.") + """
<p><b>결과.</b> 이름만 화면 글자로 바꾸면 두 모델 모두 10%p 넘게 올랐습니다. 문장만 바꾸면 오르지 않았고(Qwen2.5는 오히려 떨어짐), 이름을 맞춘 뒤 문장까지 바꿔도 거의 달라지지 않았습니다.</p>
<div class="takeaway">한 줄 결론: 손해의 원인은 문장이 아니라 질문 속 이름과 화면 글자의 불일치다.</div>

<h3 class="step"><span class="sn">③</span>최신 모델로 다시: Qwen3-VL-8B, InternVL3.5-8B</h3>
<p><b>왜 했나.</b> 여름 모델은 이미 한 세대 전 모델이라, 최신 모델에서도 같은 일이 생기는지 확인해야 했습니다. ①의 6×6과 ②의 O/R/C/F를 그대로 반복했습니다.</p>
<table class="t compact">
<tr><th>지표</th><th>Qwen2.5-VL-7B</th><th>InternVL2.5-8B</th><th>Qwen3-VL-8B</th><th>InternVL3.5-8B</th></tr>
<tr><td>전체 정답률</td><td>78.4%</td><td>71.8%</td><td>83.6%</td><td>80.1%</td></tr>
<tr><td>일치 이점 (보정)</td><td>+3.03</td><td>+3.43</td><td>+1.71</td><td>+1.38</td></tr>
<tr><td>REL 의존 문항 일치 이점</td><td>+11.74</td><td>+12.31</td><td>+7.43</td><td>+6.87</td></tr>
<tr><td>REL 독립 문항 일치 이점</td><td>−0.39</td><td>−0.25</td><td>+0.11</td><td>−1.22</td></tr>
<tr><td>R−O (4개 언어, 의존 문항)</td><td>+11.10</td><td>+10.68</td><td>+10.63</td><td>+5.48</td></tr>
</table>
<p><b>결과.</b> 최신 모델은 전체 정답률이 높고 일치 이점도 절반 정도로 작아졌지만, 손해가 의존 문항에 몰리고 이름을 맞추면 오른다는 모양은 그대로였습니다.</p>
<div class="takeaway">한 줄 결론: 모델이 좋아져도 문제의 모양은 같다.</div>

<h3 class="step"><span class="sn">④</span>R_stem/R_opts: 본문 이름인가, 보기인가</h3>
<p><b>왜 했나.</b> 객관식 문제에서는 질문 본문의 이름(Ringtone)뿐 아니라 보기 A–D에도 화면 글자가 나옵니다. R 조건은 둘을 함께 바꾸므로, 어느 쪽 덕분에 오르는지 알 수 없었습니다. 그래서 본문만 바꾸는 R_stem과 보기만 바꾸는 R_opts를 만들었습니다. 158문항, 4개 언어 12방향입니다.</p>
<p><b>결과 (4개 언어).</b> Qwen3-VL-8B에서 본문 이름 효과(S)가 +9.2%p, 보기 효과(P)가 +4.7%p로 둘 다 올렸고 본문 쪽이 더 컸습니다(S−P +4.5 [1.1, 7.8]). InternVL3.5-8B는 S +3.7, P +1.9로 방향은 같았지만 S−P의 근거는 없었습니다.</p>
<div class="takeaway">한 줄 결론: 본문 이름과 보기 모두 기여하고, 본문 이름 쪽이 같거나 조금 크다.</div>

<h3 class="step"><span class="sn">⑤</span>실험 A: 번역하면 되지 않나</h3>
<p><b>왜 했나.</b> “이름이 문제라면 이름을 화면 언어로 번역하면 되지 않나?”라는 질문이 자연스럽게 나옵니다. 그래서 질문 속 이름과 보기를 화면을 보지 않는 번역 모델(Gemma 3 12B)로 번역한 질문(T)과, 같은 자리에 화면에 적힌 글자를 넣은 질문(R)을 원래 질문(O)과 비교했습니다. 두 조건은 문장이 같고, 이름과 보기가 번역어인지 화면 글자인지만 다릅니다. 처음에는 4개 언어로 했고, ⑥에서 6개 언어로 넓혔습니다. 결과는 5.3절에 있습니다.</p>

<h3 class="step"><span class="sn">⑥</span>6개 언어 · 7개 모델로 확장</h3>
<p><b>왜 했나.</b> ②④⑤는 4개 언어와 두세 개 모델로만 확인한 상태였습니다. 결론이 특정 언어나 모델에만 해당하는지 보려고, 모든 실험을 6개 언어와 7개 모델(주 5 + 보충 2)로 다시 돌렸습니다. 논문에는 이 결과를 씁니다. 결과는 5장에서 질문별로 설명합니다.</p>
</section>
""")

# ------------------------------------------------------------------ 5 final results
A("""
<section>
<h2><span class="num">5</span>최종 결과: 6개 언어 · 7개 모델</h2>

<h3 class="step"><span class="sn">5.1</span>RQ1 · 언어가 다르면 얼마나 틀리나</h3>
<p>질문 6개 언어 × 화면 6개 언어, 2,195문항을 모델마다 79,020번 풀었습니다. 막대는 언어가 같을 때의 정답률에서 다를 때의 정답률을 뺀 값입니다.</p>
""" + sbars("언어가 같을 때 − 다를 때 정답률 (단순 차이, %p)", [
    (m, [("전체 문제", a, "", "c3"), ("REL 문제", b, "", "c1")]) for m, a, b in [
        ("Qwen3-VL-8B", 1.90, 6.17), ("Qwen3-VL-4B", 2.75, 8.15), ("InternVL2.5-8B", 3.28, 10.81),
        ("InternVL3.5-8B", 1.35, 5.28), ("InternVL3.5-4B", 1.94, 8.21), ("UI-TARS-1.5-7B", 3.95, 10.14),
        ("MiniCPM-V 4.5", 1.38, 4.17)]
], -1, 12, "문항 bootstrap 10,000회. 통계 모형(GLMM)으로 문항 난이도를 보정한 일치 이점도 일곱 모델 모두 0보다 큽니다(+1.38~+3.75, LRT p ≤ 6.1e-9).") + """
<p><b>결과.</b> 일곱 모델 모두 언어가 같을 때 더 맞혔지만 전체 차이는 1.4~4.0%p로 작았습니다. REL 문제에서는 4.2~10.8%p로 전체의 2.6~4.2배였습니다. 태국어를 질문과 화면 양쪽에서 모두 뺀 5×5에서도 일곱 모델 모두 일치 이점이 남았습니다. 그래서 “태국어 하나 때문”이라는 설명은 맞지 않습니다. 다만 Qwen3-VL-8B는 5×5에서 이점이 절반 정도로 줄어(+1.71 → +0.84) 태국어가 몫의 일부를 차지합니다.</p>
<p>화면 언어별로는 태국어 화면이 모든 모델에서 가장 낮았습니다. 예를 들어 InternVL2.5-8B는 영어 화면 77.1%, 중국어 73.9%, 프랑스어 73.4%, 일본어 71.3%, 러시아어 69.1%, 태국어 67.5%였습니다.</p>

<h4>REL 문항을 글자 의존 여부로 나누면</h4>
<table class="t compact">
<tr><th>모델</th><th>의존 문항 일치 이점</th><th>독립 문항 일치 이점</th><th>의존 − 독립</th><th>p</th></tr>
<tr><td>Qwen3-VL-8B</td><td>+7.43</td><td>+0.11 [−3.59, 3.47]</td><td>+7.33 [3.68, 11.15]</td><td>8.0e-4</td></tr>
<tr><td>Qwen3-VL-4B</td><td>+10.01</td><td>+0.72 [−3.31, 4.44]</td><td>+9.29 [5.18, 13.60]</td><td>1.5e-4</td></tr>
<tr><td>InternVL2.5-8B</td><td>+12.36</td><td>−0.46 [−4.55, 3.69]</td><td>+12.82 [8.31, 17.39]</td><td>1.9e-8</td></tr>
<tr><td>InternVL3.5-8B</td><td>+6.87</td><td>−1.22 [−5.19, 2.60]</td><td>+8.09 [3.98, 12.32]</td><td>4.6e-4</td></tr>
<tr><td>InternVL3.5-4B</td><td>+9.75</td><td>+1.69 [−2.44, 5.60]</td><td>+8.06 [3.77, 12.74]</td><td>7.4e-4</td></tr>
<tr><td>UI-TARS-1.5-7B</td><td>+11.51</td><td>+1.28 [−2.90, 5.35]</td><td>+10.24 [5.91, 14.85]</td><td>4.8e-5</td></tr>
<tr><td>MiniCPM-V 4.5</td><td>+4.71</td><td>+2.75 [−0.92, 6.17]</td><td class="no">+1.96 [−1.94, 5.98]</td><td class="no">0.60</td></tr>
</table>
<p><b>결과.</b> 일곱 모델 모두 독립 문항에서는 일치 이점의 근거가 없었습니다. 여섯 모델은 의존 문항과 독립 문항의 차이가 뚜렷했지만, MiniCPM-V 4.5는 방향만 같고 차이의 근거가 없었습니다. 독립 문항이 64개뿐이라 구간이 넓은 영향도 있습니다. 그래서 “일치 이점은 글자 의존 문항에 있다”는 문장은 <b>일곱 모델 중 여섯</b>에 대해서만 쓸 수 있습니다.</p>
<div class="takeaway">한 줄 결론: 언어가 다르다고 다 어려운 게 아니라, 화면 글자로 기준을 찾아야 할 때 어렵다.</div>

<h3 class="step"><span class="sn">5.2</span>RQ2 · 문장 때문인가, 이름 때문인가</h3>
<p>REL 의존 문항, 6개 언어의 서로 다른 30방향에서 O/R/C/F 네 조건을 비교했습니다.</p>
""" + sbars("의존 문항 · 네 조건 대비 (%p)", [
    (m, [("R−O 이름만", r, "", "c1"), ("C−O 문장만", c, "", "c4"), ("F−R 이름 뒤 문장", f, "", "c3")]) for m, r, c, f in [
        ("Qwen3-VL-8B", 8.6, -4.1, -1.2), ("Qwen3-VL-4B", 9.9, -2.2, -0.3), ("InternVL2.5-8B", 11.9, -1.5, 1.3),
        ("InternVL3.5-8B", 6.3, -4.1, 0.4), ("InternVL3.5-4B", 7.9, -2.7, 1.8), ("UI-TARS-1.5-7B", 12.0, -3.3, 0.1),
        ("MiniCPM-V 4.5", 4.7, -1.9, -0.2)]
], -6, 14, "문항 bootstrap 10,000회, Holm 보정. R−O와 C−O는 일곱 모델 모두 구간이 0을 넘지 않습니다(R−O는 위, C−O는 아래). F−R은 Qwen3-VL-8B(−1.2 [−2.4, −0.1])와 InternVL3.5-4B(+1.8 [0.3, 3.2])만 구간이 0을 벗어납니다.") + """
<p><b>결과.</b> 이름만 화면 글자로 바꾸면 일곱 모델 모두 4.7~12.0%p 올랐고, 문장만 화면 언어로 바꾸면 1.5~4.1%p 떨어졌습니다. 이름을 맞춘 뒤 문장까지 바꾸면 −1.2~+1.8%p로 작은 변화만 있었습니다. 태국어를 뺀 5개 언어에서도 방향이 같았습니다. 글자 독립 문항에서는 네 대비 모두 근거가 없었습니다(4개 언어 실행).</p>
<p>문장만 바꾸면 오히려 떨어지는 이유는 따로 검증하지 않았습니다. 질문 문장이 화면 언어가 되면서 원래 이름(Ringtone)이 낯선 언어 사이에 끼어 더 어색해졌을 수 있습니다.</p>
<div class="takeaway">한 줄 결론: 문제는 문장이 아니라, 질문 속 이름이 화면에 적힌 글자와 다르다는 것이다.</div>

<h3 class="step"><span class="sn">5.3</span>RQ3 · 번역하면 해결되나 (실험 A)</h3>
<p>158문항, 6개 언어 30방향(4,736쌍)에서 원래 질문(O), 이름과 보기를 번역한 질문(T), 같은 자리에 화면 글자를 넣은 질문(R)을 비교했습니다. T와 R은 문장이 같고 이름·보기의 출처만 다르므로, R−T는 “번역어 대신 화면 글자를 쓴 효과”입니다.</p>
""" + sbars("번역 효과(T−O)와 화면 이름 효과(R−T) (%p)", [
    (m, [("T−O 번역", t, ci, "c4"), ("R−T 화면 이름", r, "", "c1")]) for m, t, ci, r in [
        ("Qwen3-VL-8B", -1.6, "[−3.8, 0.5]", 13.4), ("Qwen3-VL-4B", 1.3, "[−0.8, 3.3]", 10.9),
        ("InternVL2.5-8B", 4.5, "[2.6, 6.4]", 11.4), ("InternVL3.5-8B", -4.3, "[−6.1, −2.7]", 11.4),
        ("InternVL3.5-4B", -0.1, "[−2.0, 1.7]", 10.8), ("UI-TARS-1.5-7B", -1.5, "[−3.8, 0.9]", 16.2),
        ("MiniCPM-V 4.5", -2.3, "[−4.0, −0.6]", 8.4)]
], -6, 18, "T−O는 원래 질문 대비, R−T는 번역 질문 대비입니다. R−T는 일곱 모델 모두 구간이 0 위에 있습니다.") + """
<p><b>결과.</b> 번역 효과는 모델마다 엇갈렸습니다. InternVL2.5-8B만 올랐고(+4.5), InternVL3.5-8B(−4.3)와 MiniCPM(−2.3)은 떨어졌으며, 나머지 넷은 근거가 없었습니다. 반면 번역어 대신 화면에 적힌 글자를 넣으면 일곱 모델 모두 8.4~16.2%p 더 맞혔습니다.</p>
<p>번역이 뜻을 제대로 옮긴 쌍(1,747쌍)만 남겨도 R이 번역보다 3.6~10.3%p 높았습니다. 번역기는 화면을 보지 못하므로, 뜻은 맞아도 화면에 적힌 것과 다른 단어를 고를 수 있습니다. 이것은 결과와 맞는 해석이지만 따로 검증하지는 않았습니다.</p>
<div class="takeaway">한 줄 결론: 필요한 것은 번역이 아니라 화면에 실제로 적힌 바로 그 글자다. 이 연구에서 가장 일관된 결과다.</div>

<h3 class="step"><span class="sn">5.4</span>RQ4 · 본문 이름인가, 보기인가 (R_stem/R_opts)</h3>
<p>실험 A와 같은 158문항, 6개 언어 30방향(4,740쌍)에서 본문 이름 효과(S)와 보기 효과(P)를 나눴습니다. S는 “보기를 그대로 둔 채 본문 이름만 바꿨을 때”와 “보기를 바꾼 상태에서 본문 이름까지 바꿨을 때”의 평균 효과이고, P도 같은 방식입니다.</p>
""" + sbars("본문 이름 효과(S)와 보기 효과(P) (%p)", [
    (m, [("S 본문 이름", s, "", "c1"), ("P 보기", p, "", "c2")]) for m, s, p in [
        ("Qwen3-VL-8B", 7.6, 4.1), ("Qwen3-VL-4B", 8.3, 3.9), ("InternVL2.5-8B", 8.1, 7.7),
        ("InternVL3.5-8B", 4.6, 2.4), ("InternVL3.5-4B", 6.6, 4.1), ("UI-TARS-1.5-7B", 8.4, 6.2),
        ("MiniCPM-V 4.5", 4.0, 2.0)]
], 0, 10, "S와 P는 일곱 모델 모두 Holm 보정 뒤 유의합니다. S−P 구간이 0을 넘는 모델은 다섯(하한 0.1~1.3%p로 작음), UI-TARS와 InternVL2.5는 근거 없음.") + """
<p><b>결과.</b> 본문 이름과 보기 모두 정답률을 올렸고, 본문 이름 쪽이 같거나 조금 컸습니다. 이 결과는 뒤의 메소드에서 본문 이름만 고치는 방식(M_S)과 보기까지 번역하는 방식(M_H)을 둘 다 시험한 이유가 됩니다.</p>

<h4>태국어 화면에서 갈린 결과</h4>
<p>같은 실험에서 태국어 화면만 떼어 보면 결과가 모델에 따라 크게 갈렸습니다. 정답 이름을 넣어 줘도(R−O) 오르지 않는 모델이 넷 있었습니다.</p>
""" + sbars("태국어 화면 · 정답 이름을 넣었을 때 변화 R−O (%p) · 괄호는 태국어 화면 성적", [
    ("Qwen3-VL-8B (0.95)", [("R−O", 34.4, "[28.1, 40.9]", "c1")]),
    ("Qwen3-VL-4B (0.89)", [("R−O", 32.2, "[25.6, 38.7]", "c1")]),
    ("UI-TARS-1.5-7B (0.96)", [("R−O", 27.2, "[21.5, 33.2]", "c1")]),
    ("InternVL3.5-4B (0.64)", [("R−O", 3.2, "[−1.0, 7.3]", "c4")]),
    ("InternVL2.5-8B (0.64)", [("R−O", -1.1, "[−5.7, 3.3]", "c4")]),
    ("InternVL3.5-8B (0.60)", [("R−O", -1.9, "[−7.1, 3.2]", "c4")]),
    ("MiniCPM-V 4.5 (0.64)", [("R−O", -2.0, "[−6.5, 2.3]", "c4")]),
], -10, 42, "태국어 화면 성적 = REL R 조건에서 태국어 화면 정답률 ÷ 영어 화면 정답률(간접 지표, 0.7은 결과를 본 뒤 정한 기준). 6×6에서 같은 비율을 계산한 다른 지표(b)로도 0.7 미만은 같은 네 모델입니다.") + """
<p><b>결과.</b> 오르지 않은 네 모델은 태국어 화면 성적이 0.60~0.64로 낮은 모델과 정확히 같았고, 성적이 0.89~0.96인 세 모델은 27~34%p 올랐습니다. 이름을 맞춰 줘도 화면의 태국어 글자를 제대로 읽지 못하면 찾을 수 없다는 해석과 맞습니다. 다만 이 대응은 관찰한 것이고 통계 검정은 하지 않았습니다.</p>
<div class="takeaway">한 줄 결론: 이름을 맞추는 것은 화면 글자를 읽을 수 있을 때만 도움이 된다.</div>
</section>
""")

# ------------------------------------------------------------------ 6 method
A("""
<section>
<h2><span class="num">6</span>해결 시도: AI가 질문을 스스로 고치기 (RQ5)</h2>
<h3>6.1 아이디어</h3>
<p>5장의 결론은 “질문 속 이름을 화면에 적힌 글자로 바꾸면 된다”입니다. 하지만 실제로 쓸 때는 정답 이름을 알 수 없습니다. 그래서 정답 정보 없이 AI가 화면 글자를 보고 직접 질문을 고치게 했습니다.</p>
<div class="flow">
  <div class="fstep">1. OCR<br><small>PP-OCRv5로 화면 글자 목록 만들기</small></div><div class="farr">→</div>
  <div class="fstep">2. 이름 찾기<br><small>모델이 질문에서 찾을 대상 이름을 고름</small></div><div class="farr">→</div>
  <div class="fstep key">3. 고쳐 쓰기<br><small>이름을 목록의 글자로 바꿈 (M_H는 보기도 번역)</small></div><div class="farr">→</div>
  <div class="fstep">4. 풀기<br><small>같은 모델이 고친 질문 + 원래 화면으로 답함</small></div>
</div>
<ul class="check">
<li>고치는 모델과 푸는 모델이 같습니다(자기 편집). 모든 모델이 함께 쓰는 공용 편집 모델은 없습니다.</li>
<li>고쳐 쓰는 단계에서는 이미지를 보지 않고 OCR 글자 목록만 봅니다. 코드가 질문 본문의 이름 부분만 치환합니다.</li>
<li>학습이나 미세조정은 하지 않았고, 정답·정답 이름·다른 언어판 질문을 쓰지 않습니다.</li>
</ul>

<h3 class="step"><span class="sn">⑦</span>방법 고르기 (4개 언어, Qwen3-VL-8B/4B)</h3>
<p><b>왜 했나.</b> OCR을 무엇으로 할지, 누가 고칠지(공용 모델 vs 자기 자신), 본문만 고칠지 보기까지 바꿀지 정해야 했습니다. 158문항, 4개 언어 12방향(1,895쌍)에서 여러 변형과 기존 방법을 비교했습니다. 이 단계는 B200 서버에서 돌렸습니다.</p>
<table class="t compact">
<tr><th>방법</th><th>설명</th><th>8B 정답률</th><th>4B 정답률</th><th>시간(초/쌍, 8B)</th></tr>
<tr><td>O 원래 질문</td><td>아무것도 안 함</td><td>70.18</td><td>69.02</td><td>0.56</td></tr>
<tr><td>Translate-Test</td><td>질문을 영어로 번역 후 풀기 (기존 방법)</td><td>71.13</td><td>—</td><td>1.02</td></tr>
<tr><td>CLP</td><td>교차 언어 프롬프팅 (기존 방법)</td><td>65.96</td><td>—</td><td>8.55</td></tr>
<tr><td>L-D-S</td><td>공용 Qwen3-8B가 본문만 고침</td><td>74.93</td><td>73.09</td><td>2.12</td></tr>
<tr><td>V-D-S</td><td>자기 편집, 본문만 (= M_S)</td><td>75.62</td><td>72.72</td><td>2.16</td></tr>
<tr><td><b>V-D-H</b></td><td><b>자기 편집, 본문 + 보기 번역 (= M_H, 최종)</b></td><td><b>78.26</b></td><td><b>73.98</b></td><td>2.50</td></tr>
<tr><td>참고: 정답 정보 사용</td><td>R_stem / R / F</td><td>77.68 / 83.96 / 81.85</td><td>—</td><td>—</td></tr>
</table>
<p><b>결과.</b> 8B에서 최종 방법(V-D-H)은 원래 질문보다 +8.07%p [5.44, 10.76], 4B는 +4.96%p 올랐습니다. 기존 방법인 Translate-Test는 +0.95%p [−1.53, 3.38]로 근거가 없었습니다. 원래 질문에서 정답 이름을 넣은 R까지의 거리 13.78%p 중 약 59%를 정답 정보 없이 되찾은 셈입니다. OCR 도구(PP-OCRv5, EasyOCR, 모델 전사) 사이의 차이는 근거가 없어서 가장 빠른 PP-OCRv5를 골랐습니다.</p>
<p class="small">주의: 방법을 고르는 데 쓴 158문항으로 평가도 했기 때문에 독립적인 검증이 아닙니다. Translate-Test와 CLP는 원 논문 재현이 아니라 Qwen3-8B에 옮겨 구현한 것이고, CLP는 1,895쌍 중 338쌍이 출력 길이 상한에서 잘렸습니다.</p>

<h3 class="step"><span class="sn">⑧</span>6개 언어 결과 (4개 모델) <span class="tag">예비</span></h3>
<p><b>왜 했나.</b> ⑦은 Qwen3 두 모델과 4개 언어에서만 고른 방법입니다. 다른 계열 모델과 6개 언어에서도 통하는지 보려고, 각 모델이 자기 질문을 고치게 해서 RTX 4090에서 다시 돌렸습니다(158문항, 4,740쌍).</p>
""" + sbars("메소드(M_H) 적용 후 정답률 변화 (%p)", [
    ("Qwen3-VL-8B", [("6개 언어 전체", 5.4, "[3.3, 7.6]", "c3"), ("태국어 화면", 27.7, "[22.0, 33.5]", "c1")]),
    ("Qwen3-VL-4B", [("6개 언어 전체", 3.0, "[1.1, 5.0]", "c3"), ("태국어 화면", 19.1, "[13.0, 25.2]", "c1")]),
    ("InternVL3.5-8B", [("6개 언어 전체", -2.2, "[−4.2, −0.2]", "c3"), ("태국어 화면", -5.1, "[−9.9, −0.3]", "c1")]),
    ("UI-TARS-1.5-7B", [("6개 언어 전체", -5.8, "[−7.7, −3.8]", "c3"), ("태국어 화면", -1.0, "[−5.8, 3.8]", "c1")]),
], -10, 34, "InternVL2.5-8B, MiniCPM-V 4.5, InternVL3.5-4B는 아직 돌리지 않았습니다.") + """
<table class="t compact">
<tr><th>모델</th><th>O</th><th>M_S</th><th>M_H</th><th>참고: R_stem</th><th>참고: R</th><th>고쳐 쓰기 성공 (M_H)</th><th>태국어 화면 성적</th></tr>
<tr><td>Qwen3-VL-8B</td><td>72.7</td><td>76.4</td><td>78.2</td><td>79.2</td><td>84.5</td><td>4,688 / 4,740</td><td>0.95</td></tr>
<tr><td>Qwen3-VL-4B</td><td>71.0</td><td>73.5</td><td>74.0</td><td>78.2</td><td>83.1</td><td>4,241 / 4,740</td><td>0.89</td></tr>
<tr><td>InternVL3.5-8B</td><td>71.5</td><td>71.8</td><td>69.4</td><td>75.7</td><td>78.5</td><td>4,278 / 4,740</td><td class="no">0.60</td></tr>
<tr><td>UI-TARS-1.5-7B</td><td>62.4</td><td>59.7</td><td>56.6</td><td>70.0</td><td>77.1</td><td class="no">633 / 4,740</td><td>0.96</td></tr>
</table>
<p><b>결과.</b> Qwen3 두 모델은 올랐고, 이득은 태국어 화면에 몰렸습니다(다른 화면 언어에서는 대체로 −2~+2%p). InternVL3.5-8B는 오른 근거가 없었는데, 5.4절에서 정답 이름을 넣어 줘도 태국어 화면에서 오르지 않던 모델입니다. UI-TARS는 질문을 지시대로 고쳐 쓰는 데 대부분 실패했고(4,740쌍 중 633쌍만 성공), 고친 질문은 오히려 해가 됐습니다. 정답 이름을 넣으면 크게 오르는 모델이므로(R−O +14.7), 막힌 곳은 화면 글자를 쓰는 단계가 아니라 질문을 다시 쓰는 단계로 보입니다.</p>
<div class="caution"><b>해석 (검증 전).</b> 이 방법은 (1) 그 언어의 화면 글자를 읽을 수 있고 (2) 지시대로 질문을 고쳐 쓸 수 있는 모델에서 작동하는 것으로 보입니다. Qwen3는 둘 다 되고, InternVL은 (1)에서, UI-TARS는 (2)에서 막힙니다. 네 모델만 본 관찰이라 이 두 조건을 따로 검증하지는 않았습니다.</div>
<div class="takeaway">한 줄 결론: 정답 없이도 이름을 고쳐 손해를 줄일 수 있지만, 글자를 읽고 지시를 따를 수 있는 모델에서만 그렇다.</div>
</section>
""")

# ------------------------------------------------------------------ 7 examples
A("""
<section>
<h2><span class="num">7</span>실제 문항과 모델 답으로 보는 예시</h2>
<p>아래는 결과 파일에 저장된 실제 문항과 모델 답입니다. 조건 차이가 잘 보이는 문항을 골랐으므로 <b>전체를 대표하는 사례는 아닙니다</b>. 전체 경향은 5·6장의 비율을 보세요.</p>
{EXAMPLES}
</section>
""")

# ------------------------------------------------------------------ 8 claims
A("""
<section>
<h2><span class="num">8</span>이 결과로 말할 수 있는 것과 없는 것</h2>
<h3>말할 수 있는 것 (측정된 것)</h3>
<ul class="check">
<li>질문과 화면의 언어가 다르면 일곱 모델 모두 정답률이 떨어지고, 그 손해는 위치 관계(REL) 문제에서 전체의 2.6~4.2배로 커진다.</li>
<li>REL 안에서 손해는 화면 글자로 기준을 찾아야 하는 문항에 몰린다(일곱 모델 중 여섯).</li>
<li>질문 속 이름만 화면 글자로 바꾸면 일곱 모델 모두 오르고, 문장만 화면 언어로 바꾸면 조금 떨어진다.</li>
<li>이름과 보기를 기계 번역한 효과는 모델마다 엇갈리고, 번역어 대신 화면 글자를 쓰면 일곱 모델 모두 8.4~16.2%p 높다.</li>
<li>본문 이름과 보기 모두 기여하고, 본문 이름 쪽이 같거나 조금 크다.</li>
<li>태국어 화면에서는 정답 이름을 넣어도 오르지 않는 모델이 넷이고, 이 넷은 태국어 화면 성적이 낮은 모델과 같다.</li>
<li>자기 편집 메소드는 Qwen3 두 모델에서 정답률을 올리고, InternVL3.5-8B와 UI-TARS에서는 떨어뜨린다(예비).</li>
</ul>
<h3>해석 (측정을 넘어선 설명)</h3>
<ul>
<li>번역이 실패하는 이유는 화면을 보지 못해 화면 글자와 다른 단어를 고르기 때문일 수 있다(검증 안 함).</li>
<li>태국어 화면에서 이름을 맞춰도 오르지 않는 것은 그 모델이 태국어 화면 글자를 읽지 못하기 때문일 수 있다(대응만 관찰, 검정 안 함).</li>
<li>메소드가 통하려면 글자 읽기와 지시 따르기 두 능력이 필요하다(네 모델 관찰, 검증 전).</li>
</ul>
<h3>말할 수 없는 것</h3>
<ul class="cross">
<li>실제로 앱을 조작하는 과제에서도 같은 결과가 나온다: 객관식·정지 화면만 재었다.</li>
<li>모델 A가 모델 B보다 낫다: 모델마다 장비·배치가 달라 모델끼리 비교하지 않았다.</li>
<li>R 조건의 이름이 화면 픽셀에 적힌 글자와 정확히 같다: 다른 언어판 문항에서 가져온 표현이고 사람이 화면과 전수 대조하지 않았다.</li>
<li>메소드가 다른 문항에서도 통한다: 방법을 고른 158문항으로 평가했고, 6개 언어 결과는 분석 계획 없는 기술 통계다.</li>
<li>글자 의존 라벨이 인과를 보여 준다: 같은 문항에서 라벨을 붙이고 분석한 관찰적 분류다.</li>
</ul>
</section>
""")

# ------------------------------------------------------------------ 9 next
A("""
<section>
<h2><span class="num">9</span>남은 일 (제안, 미결정)</h2>
<p>아래는 지금까지의 결과에서 나온 후보이고, 무엇을 할지는 아직 정하지 않았습니다.</p>
<table class="t">
<tr><th>후보</th><th>답하는 질문</th><th>비용</th></tr>
<tr><td>메소드 나머지 모델</td><td>InternVL2.5-8B, MiniCPM-V 4.5, InternVL3.5-4B에서도 같은 모양인가</td><td>GPU, 모델당 약 9시간</td></tr>
<tr><td>기존 방법과 비교</td><td>번역 후 풀기 같은 기존 방법보다 실제로 나은가 (기준선 계획 미정)</td><td>설계 필요</td></tr>
<tr><td>편집 정확도 분석</td><td>모델이 고른 화면 글자가 정답 이름과 같은 비율, 틀린 편집의 영향</td><td>로컬, 무료</td></tr>
<tr><td>OCR 재현율</td><td>정답 이름이 OCR 목록에 들어 있는 비율 = 메소드가 오를 수 있는 상한</td><td>로컬, 무료</td></tr>
<tr><td>편집과 풀이 분리</td><td>Qwen3-VL-8B가 고친 질문을 다른 모델이 풀면 오르는가 (두 조건 확인용)</td><td>GPU, 모델당 2~3시간</td></tr>
<tr><td>OCR 목록만 주기</td><td>고쳐 쓰지 않고 글자 목록만 붙여 주면 얼마나 오르는가</td><td>GPU + 설계</td></tr>
</table>
</section>
""")

# ------------------------------------------------------------------ appendix
A("""
<section>
<h2><span class="num">부록</span></h2>
<h3>용어 정리</h3>
<table class="t compact">
<tr><th>용어</th><th>뜻</th></tr>
<tr><td>시각언어모델(VLM)</td><td>이미지와 글을 함께 입력받아 답하는 AI 모델</td></tr>
<tr><td>6×6</td><td>질문 언어 6개 × 화면 언어 6개 = 36가지 조합. 같은 언어 6칸(대각), 다른 언어 30칸</td></tr>
<tr><td>일치 이점(보너스)</td><td>언어가 같을 때 정답률 − 다를 때 정답률</td></tr>
<tr><td>REL</td><td>위치 관계 문제. “○○ 아래/옆에 무엇이 있나”</td></tr>
<tr><td>의존 / 독립 문항</td><td>REL 중 화면 글자로 기준 요소를 찾아야 하는 문항 / 글자 없이 찾을 수 있는 문항</td></tr>
<tr><td>quartet</td><td>같은 문항·같은 언어쌍의 O, R, C, F 네 조건 묶음</td></tr>
<tr><td>쌍</td><td>같은 문항의 (질문 언어, 화면 언어) 한 조합</td></tr>
<tr><td>bootstrap</td><td>문항을 무작위로 다시 뽑아 같은 계산을 반복해 구간을 구하는 방법</td></tr>
<tr><td>GLMM</td><td>문항마다 난이도가 다른 것을 함께 고려하는 통계 모형</td></tr>
<tr><td>Holm 보정</td><td>여러 비교를 동시에 할 때 우연히 유의하게 나올 가능성을 줄이는 p값 보정</td></tr>
<tr><td>OCR</td><td>이미지 속 글자를 읽어 텍스트로 바꾸는 도구 (여기서는 PP-OCRv5)</td></tr>
<tr><td>자기 편집</td><td>질문을 고치는 모델과 문제를 푸는 모델이 같은 것</td></tr>
</table>
<h3>참고값: 위치 지정(grounding) 실험</h3>
<p>화면에서 요소의 좌표를 찍는 과제도 4개 언어(158문항 × 12쌍)로 돌렸습니다. 정답 이름을 넣으면 Qwen3-VL-8B +21.78%p [18.51, 24.95], InternVL3.5-8B +9.76%p [7.12, 12.50] 올랐습니다. 이 과제는 11/15에 연구 범위에서 뺐습니다.</p>
<h3>자료 위치 (CUAI_하계 컨퍼런스 폴더 기준)</h3>
<table class="t compact">
<tr><th>내용</th><th>위치</th></tr>
<tr><td>최종 결과 정리본</td><td>paper_plan_20261112/논문정리_20261122/논문용_실험결과_전체정리_20261122.md (.pdf)</td></tr>
<tr><td>이전 실험 사실표</td><td>paper_plan_20261112/논문정리_20261122/사실표_이전실험_20261122.md</td></tr>
<tr><td>여름 동결 저장소</td><td>mpr-gui-crosslocale-paper-freeze-20260814/</td></tr>
<tr><td>6×6</td><td>analysis_qwen3_20261108/, analysis_internvl35_6x6_20261112/, analysis_uitars_6x6_20261116/, analysis_6x6_rest_20261122/</td></tr>
<tr><td>REL · 실험 A (6개 언어)</td><td>analysis_6lang_20261116/</td></tr>
<tr><td>R_stem/R_opts (6개 언어)</td><td>analysis_rstem6_20261118/</td></tr>
<tr><td>메소드</td><td>method_6lang_20261119/ (개발 보고서는 repo/followup_rel_4lang/method_dev/reports/), 분석 analysis_method6_20261120/</td></tr>
<tr><td>분석 규칙(사전 고정)</td><td>paper_plan_20261112/분석규칙_v1*.FROZEN.txt</td></tr>
<tr><td>서버 보관본</td><td>server_archive_20261121/</td></tr>
</table>
</section>
""")

CSS = """
@page { size: A4; margin: 16mm 16mm 16mm 16mm; }
:root { --ink:#1d232b; --muted:#5b6672; --rule:#d9dee4; --soft:#f4f6f8; --accent:#2f5f9e;
        --c1:#1c3d66; --c2:#7fa7c9; --c3:#b9c8de; --c4:#c98a5a; --ok:#e7f3ea; --no:#fbeaea; }
* { box-sizing: border-box; }
body { font-family: "Apple SD Gothic Neo", "AppleSDGothicNeo", sans-serif; color: var(--ink);
       font-size: 10.2pt; line-height: 1.62; margin: 0; background: #fff; word-break: keep-all; }
section { page-break-before: always; }
section.cover { page-break-before: auto; padding-top: 30mm; }
h1 { font-size: 25pt; line-height: 1.3; margin: 8px 0 14px; letter-spacing: -0.5px; }
h2 { font-size: 16pt; margin: 0 0 12px; padding-bottom: 6px; border-bottom: 2px solid var(--ink); }
h2 .num { display:inline-block; min-width: 28px; color: var(--accent); margin-right: 6px; }
h3 { font-size: 12pt; margin: 18px 0 6px; }
h4 { font-size: 10.6pt; margin: 14px 0 4px; }
h3.step { font-size: 12.5pt; border-left: 4px solid var(--accent); padding-left: 10px; margin-top: 22px; }
.sn { color: var(--accent); margin-right: 6px; }
.tag { font-size: 8pt; background: #c98a1b; color: #fff; padding: 2px 7px; border-radius: 10px; vertical-align: middle; margin-left: 4px; font-weight: 600; }
p { margin: 6px 0 8px; }
.kicker { color: var(--muted); font-size: 9.5pt; letter-spacing: 0.3px; }
.sub { font-size: 12pt; color: var(--muted); margin-bottom: 24px; }
.meta { border-collapse: collapse; width: 100%; margin: 10px 0 22px; font-size: 9.6pt; }
.meta th { text-align: left; width: 70px; color: var(--muted); font-weight: 600; padding: 6px 8px 6px 0; vertical-align: top; border-top: 1px solid var(--rule); }
.meta td { padding: 6px 0; border-top: 1px solid var(--rule); }
.howto { background: var(--soft); padding: 12px 14px; border-radius: 6px; font-size: 9.6pt; }
.lead { font-size: 10.8pt; }
.finding { display: flex; gap: 12px; margin: 10px 0; padding: 10px 12px; border: 1px solid var(--rule); border-radius: 6px; page-break-inside: avoid; }
.fn { flex: 0 0 52px; font-weight: 700; color: var(--accent); }
.caution { background: #fff7e8; border-left: 4px solid #c98a1b; padding: 9px 12px; margin-top: 12px; font-size: 9.6pt; page-break-inside: avoid; }
.figrow { display: flex; gap: 10px; align-items: flex-start; margin: 10px 0; page-break-inside: avoid; }
.figrow figure { margin: 0; flex: 0 0 104px; text-align: center; }
.figrow img { width: 104px; border: 1px solid var(--rule); border-radius: 4px; }
.figrow figcaption { font-size: 8pt; color: var(--muted); }
.figtext { flex: 1; font-size: 9.6pt; }
.figtext p { margin: 0 0 6px; }
.qcard { border: 1px solid var(--rule); border-radius: 6px; padding: 8px 12px; margin: 8px 0; page-break-inside: avoid; font-size: 9.3pt; }
.qcard .qh { font-size: 8.4pt; color: var(--muted); font-weight: 600; margin-bottom: 3px; }
.mono { font-family: "Menlo", monospace; font-size: 8.3pt; }
table.t { border-collapse: collapse; width: 100%; font-size: 8.9pt; margin: 8px 0 10px; page-break-inside: avoid; }
table.t th { background: var(--soft); text-align: left; padding: 5px 7px; border-bottom: 1px solid var(--ink); font-weight: 600; }
table.t td { padding: 5px 7px; border-bottom: 1px solid var(--rule); vertical-align: top; }
table.t tr.grp td { background: #fafbfc; font-weight: 600; color: var(--accent); padding-top: 7px; }
table.t.compact td, table.t.compact th { padding: 4px 7px; }
td.ok { background: var(--ok); } td.no { background: var(--no); }
.small { font-size: 8.6pt; color: var(--muted); }
.box { background: var(--soft); border-radius: 6px; padding: 8px 14px; }
.flow { display: flex; align-items: center; gap: 4px; margin: 10px 0 12px; flex-wrap: nowrap; }
.fstep { flex: 1; text-align: center; border: 1px solid var(--rule); border-radius: 6px; padding: 6px 3px; font-size: 8.4pt; line-height: 1.35; background: #fff; }
.fstep small { color: var(--muted); font-size: 7.6pt; }
.fstep.key { border: 2px solid var(--accent); }
.farr { color: var(--muted); font-size: 9pt; }
.chart { border: 1px solid var(--rule); border-radius: 6px; padding: 8px 12px 6px; margin: 8px 0 10px; page-break-inside: avoid; }
.ctitle { font-size: 9pt; font-weight: 600; margin-bottom: 6px; }
.crow { display: flex; align-items: center; padding: 4px 0; border-top: 1px solid #eef0f2; }
.crow:first-of-type { border-top: none; }
.clabel { flex: 0 0 150px; font-size: 8.8pt; }
.cbars { flex: 1; }
.bar-line { display: flex; align-items: center; gap: 6px; height: 17px; }
.sk { flex: 0 0 96px; font-size: 7.8pt; color: var(--muted); white-space: nowrap; overflow: hidden; }
.track { flex: 1; height: 10px; background: #f1f3f5; border-radius: 2px; position: relative; }
.zero { position: absolute; top: -3px; bottom: -3px; width: 1px; background: #7a8591; }
.bar { position: absolute; top: 0; height: 10px; border-radius: 2px; }
.bar.c1 { background: var(--c1); } .bar.c2 { background: var(--c2); } .bar.c3 { background: var(--c3); } .bar.c4 { background: var(--c4); }
.val { flex: 0 0 118px; font-size: 8.4pt; text-align: right; font-variant-numeric: tabular-nums; }
.val small { color: var(--muted); font-size: 7.4pt; }
.cnote { font-size: 8pt; color: var(--muted); margin-top: 4px; }
.takeaway { margin-top: 8px; padding: 7px 12px; background: #eaf0f8; border-radius: 6px; font-weight: 600; font-size: 9.6pt; page-break-inside: avoid; }
.hl { background: #fff1b8; }
.ko { font-family: "Apple SD Gothic Neo", sans-serif; color: var(--muted); font-size: 8.6pt; }
.chat { margin: 8px 0 10px; display: flex; flex-direction: column; gap: 5px; page-break-inside: avoid; }
.msg { border-radius: 6px; padding: 6px 10px; font-size: 9pt; line-height: 1.45; }
.msg .who { font-size: 8pt; font-weight: 700; color: var(--muted); margin-bottom: 2px; }
.msg .txt { font-family: "Menlo", monospace; font-size: 8.3pt; word-break: break-word; }
.msg.sys { background: #eef0f3; } .msg.user { background: #e9f0fa; margin-left: 40px; }
.msg.ai { background: #f6f6f1; margin-right: 40px; } .msg.res { background: #fff; border: 1px dashed #8f9aa6; margin-right: 40px; }
td.mono { word-break: break-word; }
.lesson { border-left: 4px solid #3d8b5a; background: #f1f8f3; padding: 8px 12px; font-size: 9.4pt; margin-top: 8px; page-break-inside: avoid; }
ul.check, ul.cross { padding-left: 0; list-style: none; }
ul.check li, ul.cross li { position: relative; padding-left: 22px; margin: 5px 0; }
ul.check li::before { content: "✓"; position: absolute; left: 2px; color: #3d8b5a; font-weight: 700; }
ul.cross li::before { content: "✕"; position: absolute; left: 2px; color: #b5473f; font-weight: 700; }
section.st { page-break-before: auto; margin-top: 26px; }
"""

body = "".join(parts)
fill = {}
for key in ("TYPES", "ONECALL", "EXAMPLES"):
    f = HERE / f"part_{key.lower()}.html"
    fill[key] = f.read_text(encoding="utf-8") if f.exists() else f'<p class="small">({key} 작성 중)</p>'
for k, v in fill.items():
    body = body.replace("{" + k + "}", v)
doc = ('<!doctype html><html lang="ko"><head><meta charset="utf-8">'
       '<title>CUAI 다국어 GUI 실험 해설</title><style>' + CSS + '</style></head><body>' + body + '</body></html>')
OUT.write_text(doc, encoding="utf-8")
pdf = OUT.with_suffix(".pdf")
chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={pdf}", OUT.as_uri()], check=True,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
print("wrote", pdf)
