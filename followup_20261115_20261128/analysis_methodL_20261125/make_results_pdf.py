"""고정 편집(Qwen3-8B) 메소드 재실행 결과 보고서 HTML -> Chrome headless PDF.
입력: analysis_methodL_20261125/out_<model>/summary.json (compare_methodL.py), method_6lang_fixedL_20261125/results/METHODL_ALL_STATUS (편집 집계).
출력: output/methodL_results_20261126/고정편집_메소드_실험결과_20261126.{html,pdf}
"""
import html, json, re, subprocess
from pathlib import Path

B = Path("/Users/baegihyeon/Desktop/CUAI/CUAI_하계 컨퍼런스")
A = B / "analysis_methodL_20261125"
OUTD = B / "output/methodL_results_20261126"; OUTD.mkdir(parents=True, exist_ok=True)
MODELS = [("qwen3_vl_8b", "Qwen3-VL-8B"), ("qwen3_vl_4b", "Qwen3-VL-4B"), ("uitars_15_7b", "UI-TARS-1.5-7B"), ("internvl35_8b", "InternVL3.5-8B"),
          ("internvl25_8b", "InternVL2.5-8B"), ("internvl35_4b", "InternVL3.5-4B"), ("minicpm_v45", "MiniCPM-V 4.5")]
S = {k: json.loads((A / f"out_{k}/summary.json").read_text()) for k, _ in MODELS if (A / f"out_{k}/summary.json").exists()}
done = [(k, n) for k, n in MODELS if k in S]
missing = [n for k, n in MODELS if k not in S]
status = (B / "method_6lang_fixedL_20261125/results/METHODL_ALL_STATUS").read_text()
edit_line = [l for l in status.splitlines() if l.startswith('{"L-D-S"')][-1]
edit = json.loads(edit_line.split(" cost ")[0])
cost = re.search(r"'wall_seconds_this_invocation': ([\d.]+), 'editor_calls': (\d+)", edit_line)


def ci(d):
    if not d:
        return "—"
    sig = d["lo"] > 0 or d["hi"] < 0
    s = f'{d["pp"]:+.1f} <span class="ci">[{d["lo"]:.1f}, {d["hi"]:.1f}]</span>'
    return f'<b>{s}</b>' if sig else s


def acc(v, c):
    x = v["acc"].get(c)
    return "—" if x is None else f"{x:.1f}"


def svg_forest(key, sub="all", src="vs", title=""):
    rows = []
    for k, n in done:
        d = (S[k]["vs_T"][sub] if src == "T" else S[k][sub]).get(key)
        if d:
            rows.append((n, d))
    W, H, L, R = 620, 34 + 26 * len(rows), 150, 30
    lo = min(-6, min(d["lo"] for _, d in rows) - 1); hi = max(12, max(d["hi"] for _, d in rows) + 1)
    X = lambda v: L + (v - lo) / (hi - lo) * (W - L - R)
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{html.escape(title)}">']
    for t in range(int(lo // 2 * 2), int(hi) + 1, 2):
        out.append(f'<line x1="{X(t):.1f}" y1="14" x2="{X(t):.1f}" y2="{H-14}" stroke="{"#222" if t == 0 else "#e3e3e3"}" stroke-width="{1.2 if t == 0 else 0.8}"/>')
        out.append(f'<text x="{X(t):.1f}" y="{H-2}" font-size="9" text-anchor="middle" fill="#666">{t:+d}</text>')
    for i, (n, d) in enumerate(rows):
        y = 26 + 26 * i
        col = "#1f5fa8" if d["lo"] > 0 else ("#b3261e" if d["hi"] < 0 else "#888")
        out.append(f'<text x="{L-8}" y="{y+4}" font-size="10.5" text-anchor="end">{n}</text>')
        out.append(f'<line x1="{X(d["lo"]):.1f}" y1="{y}" x2="{X(d["hi"]):.1f}" y2="{y}" stroke="{col}" stroke-width="2.2"/>')
        out.append(f'<circle cx="{X(d["pp"]):.1f}" cy="{y}" r="4.2" fill="{col}"/>')
        out.append(f'<text x="{X(d["hi"])+6:.1f}" y="{y+4}" font-size="9.5" fill="#333">{d["pp"]:+.1f}</text>')
    out.append("</svg>")
    return "\n".join(out)


def table_main():
    h = ['<table><tr><th>모델</th><th>O</th><th>T</th><th>R_stem</th><th>R</th><th>L-D-S</th><th>L-D-H</th><th>자기 편집 V-D-H</th></tr>']
    for k, n in done:
        v, t = S[k]["all"], S[k]["vs_T"]["all"]
        h.append(f'<tr><td>{n}</td><td>{acc(v,"O")}</td><td>{acc(t,"T")}</td><td>{acc(v,"R_stem")}</td><td>{acc(v,"R")}</td>'
                 f'<td>{acc(v,"L_S")}</td><td class="hl">{acc(v,"L_H")}</td><td>{acc(v,"V_H")}</td></tr>')
    return "\n".join(h) + "</table>"


def table_diff(sub):
    h = ['<table><tr><th>모델</th><th>L-D-H − O</th><th>L-D-H − T</th><th>L-D-S − O</th><th>L-D-S − T</th><th>T − O</th><th>R − L-D-H</th></tr>']
    for k, n in done:
        v, t = S[k][sub], S[k]["vs_T"][sub]
        rl = v.get("L_H-R"); rl = {"pp": -rl["pp"], "lo": -rl["hi"], "hi": -rl["lo"]} if rl else None
        h.append(f'<tr><td>{n}</td><td>{ci(v.get("L_H-O"))}</td><td>{ci(t.get("L_H-T"))}</td><td>{ci(v.get("L_S-O"))}</td>'
                 f'<td>{ci(t.get("L_S-T"))}</td><td>{ci(t.get("T-O"))}</td><td>{ci(rl)}</td></tr>')
    return "\n".join(h) + "</table>"


def table_self():
    h = ['<table><tr><th>모델</th><th>자기 편집 V-D-H − O</th><th>고정 편집 L-D-H − O</th><th>L-D-H − V-D-H</th><th>L-D-S − V-D-S</th></tr>']
    for k, n in done:
        v = S[k]["all"]
        if "V_H" not in v["acc"]:
            continue
        h.append(f'<tr><td>{n}</td><td>{ci(v.get("V_H-O"))}</td><td>{ci(v.get("L_H-O"))}</td><td>{ci(v.get("L_H-V_H"))}</td><td>{ci(v.get("L_S-V_S"))}</td></tr>')
    return "\n".join(h) + "</table>"


def table_gui():
    langs = [("en", "영어"), ("zh", "중국어"), ("th", "태국어"), ("ru", "러시아어"), ("fr", "프랑스어"), ("ja", "일본어")]
    h = ['<table><tr><th>모델</th>' + "".join(f"<th>{n} 화면</th>" for _, n in langs) + "</tr>"]
    for k, n in done:
        h.append(f"<tr><td>{n}</td>" + "".join(f'<td>{ci(S[k][f"gui_{g}"].get("L_H-O"))}</td>' for g, _ in langs) + "</tr>")
    return "\n".join(h) + "</table>"


agree = ", ".join(f'{n} {S[k]["vs_T"]["O_correct_agreement_between_runs"]*100:.2f}%' for k, n in done)
unp = ", ".join(f'{n} {sum(S[k]["unparsed"].values())}' for k, n in done)
n_pos_T = sum(1 for k, _ in done if S[k]["vs_T"]["all"]["L_H-T"]["lo"] > 0)
n_pos_O = sum(1 for k, _ in done if S[k]["all"]["L_H-O"]["lo"] > 0)
n_noev_O = [n for k, n in done if S[k]["all"]["L_H-O"]["lo"] <= 0 <= S[k]["all"]["L_H-O"]["hi"]]
es, eh = edit["L-D-S"], edit["L-D-H"]
th_big = [n for k, n in done if S[k]["gui_th"]["L_H-O"]["lo"] > 0]
noth_none = [n for k, n in done if S[k]["no_th"]["L_H-O"]["lo"] <= 0 <= S[k]["no_th"]["L_H-O"]["hi"]]
noth_T = [n for k, n in done if S[k]["vs_T"]["no_th"]["L_H-T"]["lo"] > 0]
N = 4740

body = f"""
<p class="kicker">CUAI 다국어 GUI 연구 · 메소드 재실행 결과 · 2026-11-26</p>
<h1>고정 편집기로 질문을 고친 결과</h1>
<p class="sub">Qwen3-8B 한 모델이 4,740쌍의 질문을 한 번 고치고, {len(done)}개 모델이 같은 고친 질문을 풀었다.{' 미완료: ' + ', '.join(missing) + '.' if missing else ''}</p>

<div class="box"><b>요약.</b> 화면 글자를 보고 이름과 보기를 고친 질문(L-D-H)은 {len(done)}개 모델 중 <b>{n_pos_T}개에서 번역(T)보다</b>,
<b>{n_pos_O}개에서 원래 질문(O)보다</b> 정답률이 높았다(95% 구간이 0보다 위). {('O와 차이의 근거가 없는 모델: ' + ', '.join(n_noev_O) + '. ') if n_noev_O else ''}
사람이 화면 이름을 맞춘 R에는 모든 모델에서 미치지 못했다. 같은 158문항에서 낸 예비 기술 통계이고, 이 문항은 방법 개발에 쓰였다.</div>

<h2>1. 실험 구성</h2>
<table class="meta">
<tr><th>문항·쌍</th><td>REL 158문항 × 질문 언어와 화면 언어가 다른 30방향 = 4,740쌍 (영어·중국어·태국어·러시아어·프랑스어·일본어)</td></tr>
<tr><th>편집기</th><td>Qwen/Qwen3-8B (revision 47719a24), 텍스트 모델. 화면은 직접 보지 않고 PP-OCRv5로 읽은 화면 글자 목록을 받는다. 모든 풀이 모델에 같은 편집 결과를 쓴다.</td></tr>
<tr><th>L-D-S</th><td>질문 본문의 화면 요소 이름만 화면 표기로 바꾼다. 보기는 그대로.</td></tr>
<tr><th>L-D-H</th><td>본문 이름을 바꾸고 보기 A–D도 화면 언어로 옮긴다.</td></tr>
<tr><th>비교 조건</th><td>O 원래 질문 · T 이름과 보기를 화면 없이 Gemma 3 12B로 번역(실험 A) · R_stem 본문 이름만 사람이 맞춘 화면 표기 · R 본문과 보기 모두 사람이 맞춘 표기 · V-D-H 11/19 자기 편집(풀이 모델이 직접 편집, 4개 모델)</td></tr>
<tr><th>통계</th><td>문항 단위 bootstrap(parallel_id, 10,000회, seed 20261109). 차이는 %p, 괄호는 95% 구간. 굵은 글씨는 구간이 0을 포함하지 않는 경우.</td></tr>
<tr><th>장비</th><td>RTX 4090 1장(Vast.ai), 2026-11-25~26.</td></tr>
</table>

<h3>편집 결과</h3>
<table><tr><th>셀</th><th>정상 편집</th><th>그 밖</th></tr>
<tr><td>L-D-S</td><td>{es.get("success",0):,} ({es.get("success",0)/N*100:.1f}%)</td><td>원문으로 되돌림 {es.get("fallback_original",0)} · 고칠 것 없음 {es.get("no_op_no_edits",0)}</td></tr>
<tr><td>L-D-H</td><td>{eh.get("success",0):,} ({eh.get("success",0)/N*100:.1f}%)</td><td>일부만 되돌림 {eh.get("partial_fallback",0)} · 고칠 것 없음 {eh.get("no_op_no_edits",0)}</td></tr></table>
<p class="note">편집 호출 {int(cost.group(2)):,}회, 편집 시간 {float(cost.group(1))/3600:.1f}시간. "정상 편집"은 형식 검사를 통과했다는 뜻이고, 고친 내용이 맞는지는 풀이 정답률로만 본다.</p>

<h2>2. 정답률 (%)</h2>
{table_main()}
<p class="note">T는 실험 A 실행의 값으로, 두 실행에 모두 있는 4,736쌍에서 계산했다. 같은 쌍의 원래 질문 정오는 두 실행에서 {agree} 일치했다. 답을 읽지 못한 응답: {unp}.</p>

<h2>3. 조건 간 차이 (전체, %p)</h2>
<div class="fig"><div class="figt">L-D-H − O (원래 질문 대비)</div>{svg_forest("L_H-O", title="L-D-H minus O")}</div>
<div class="fig"><div class="figt">L-D-H − T (번역 대비)</div>{svg_forest("L_H-T", src="T", title="L-D-H minus T")}</div>
<p class="note">파란색: 구간이 0보다 위, 빨간색: 0보다 아래, 회색: 0을 포함.</p>
{table_diff("all")}

<h2>4. 태국어 화면과 그 밖</h2>
<h3>태국어 화면만</h3>
{table_diff("gui_th")}
<h3>태국어 제외 (질문과 화면 모두 태국어가 아닌 쌍)</h3>
{table_diff("no_th")}
<h3>화면 언어별 L-D-H − O</h3>
{table_gui()}

<h2>5. 자기 편집과 고정 편집</h2>
{table_self()}
<p class="note">자기 편집(11/19)은 풀이 모델이 직접 편집한 결과로 4개 모델만 있다. 편집기와 실행이 다르므로 두 줄의 차이에는 편집 품질과 실행 차이가 함께 들어 있다.</p>

<h2>6. 읽을 때 주의할 점</h2>
<ul>
<li><b>개발 문항과 평가 문항이 같다.</b> 편집 방법은 이 158문항에서 만들어졌다. 개발에 쓰지 않은 나머지 REL 문항으로 확인하는 held-out 실행을 준비하고 있다.</li>
<li><b>미리 정한 분석 계획이 없다.</b> 모두 탐색적 기술 통계이고, 여러 비교를 동시에 보고 있어 구간 하나만으로 결론을 내리면 안 된다.</li>
<li><b>T는 별도 실행에서 왔다.</b> 같은 풀이 모델과 설정이지만 실행이 다르다. 원래 질문의 정오 일치율이 99% 이상이라 비교 가능성은 높다고 보지만, 같은 실행 안의 비교는 아니다.</li>
<li><b>태국어 화면의 기여가 크다.</b> 태국어 화면에서 O 대비 이득이 큰 모델: {', '.join(th_big)}. 태국어를 빼면 O 대비 차이의 근거가 없어지는 모델: {', '.join(noth_none) or '없음'}. 태국어를 빼도 번역 T 대비 이득이 남는 모델: {len(noth_T)}개/{len(done)}개.</li>
<li><b>R과의 차이.</b> 사람이 맞춘 R이 여전히 높아, 자동 편집이 화면 이름을 다 맞추지는 못한다.</li>
</ul>

<h2>7. 다음 단계</h2>
<p>개발에 쓰지 않은 208문항(6,200쌍)으로 같은 비교(O, T, L-D-S, L-D-H)를 7개 모델에서 다시 한다. 다른 언어 화면 파일이 잘못 들어간 10쌍은 제외했다.
번역 T를 만드는 중이고, 끝나면 같은 서버에서 이어서 실행한다(약 35~45시간, 추정).</p>
"""

css = """
:root { --ink:#1b1b1b; --muted:#666; --rule:#ddd; --soft:#f4f6f9; --accent:#1f5fa8; }
@page { size: A4; margin: 16mm 15mm; }
body { font-family: "Apple SD Gothic Neo", "AppleSDGothicNeo", sans-serif; color: var(--ink); font-size: 9.8pt; line-height: 1.6; word-break: keep-all; background:#fff; }
h1 { font-size: 22pt; margin: 4px 0 8px; } h2 { font-size: 14pt; border-bottom: 2px solid var(--ink); padding-bottom: 4px; margin-top: 26px; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 14px 0 6px; page-break-after: avoid; }
.kicker { color: var(--muted); font-size: 9pt; } .sub { color: var(--muted); font-size: 11pt; margin-bottom: 14px; }
.box { background: var(--soft); border-left: 4px solid var(--accent); padding: 10px 14px; margin: 12px 0; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 8.8pt; page-break-inside: avoid; }
th, td { border-bottom: 1px solid var(--rule); padding: 4px 6px; text-align: right; } th:first-child, td:first-child { text-align: left; }
th { background: #fafafa; font-weight: 600; } td.hl { background: #eef4fb; font-weight: 600; }
.meta th { width: 80px; text-align: left; vertical-align: top; background: none; color: var(--muted); } .meta td { text-align: left; }
.ci { color: var(--muted); font-size: 8pt; } .note { color: var(--muted); font-size: 8.6pt; }
.fig { margin: 8px 0 4px; page-break-inside: avoid; } .figt { font-weight: 600; font-size: 9.6pt; margin-bottom: 2px; }
ul { padding-left: 18px; } li { margin: 4px 0; }
"""
doc = f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>고정 편집 메소드 실험 결과</title><style>{css}</style></head><body>{body}</body></html>'
htmlp = OUTD / "고정편집_메소드_실험결과_20261126.html"; pdf = OUTD / "고정편집_메소드_실험결과_20261126.pdf"
htmlp.write_text(doc, encoding="utf-8")
chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", htmlp.as_uri()],
               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
print(pdf, "models", [n for _, n in done], "missing", missing)
