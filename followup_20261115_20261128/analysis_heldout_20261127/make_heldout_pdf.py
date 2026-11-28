"""Held-out 중간 점검 보고서: out_<model>/summary.json (analyze_heldout.py) + 본 실행 summary_7models.csv -> HTML -> Chrome PDF."""
import csv, json, subprocess, html
from datetime import datetime
from pathlib import Path

B = Path("/Users/baegihyeon/Desktop/CUAI/CUAI_하계 컨퍼런스")
A = B / "analysis_heldout_20261127"
OUTD = B / "output/heldout_results_20261127"; OUTD.mkdir(parents=True, exist_ok=True)
MODELS = [("qwen3_vl_8b", "Qwen3-VL-8B"), ("qwen3_vl_4b", "Qwen3-VL-4B"), ("uitars_15_7b", "UI-TARS-1.5-7B"), ("internvl35_8b", "InternVL3.5-8B"),
          ("internvl25_8b", "InternVL2.5-8B"), ("internvl35_4b", "InternVL3.5-4B"), ("minicpm_v45", "MiniCPM-V 4.5")]
S = {k: json.load(open(A / f"out_{k}/summary.json")) for k, _ in MODELS if (A / f"out_{k}/summary.json").exists()}
done = [(k, n) for k, n in MODELS if k in S]; todo = [n for k, n in MODELS if k not in S]
main = {}
for r in csv.DictReader(open(B / "analysis_methodL_20261125/summary_7models.csv")):
    if r["subset"] == "all" and r["model"] not in main:
        p = lambda s: [float(x) for x in s.strip("[]").replace("[", " ").replace(",", " ").split()]
        main[r["model"]] = {"LH-O": p(r["L_H-O"]), "LH-T": p(r["L_H-T"]), "O": float(r["O"]), "T": float(r["T"]), "LH": float(r["L_H"])}

def ci(d, bold=True):
    s = f'{d["pp"]:+.1f} <span class="ci">[{d["lo"]:+.1f}, {d["hi"]:+.1f}]</span>'
    sig = d["lo"] > 0 or d["hi"] < 0
    return f'<td class="{"hl" if sig and bold else ""}">{s}</td>'
def cim(v):
    sig = v[1] > 0 or v[2] < 0
    return f'<td class="{"hl" if sig else ""}">{v[0]:+.1f} <span class="ci">[{v[1]:+.1f}, {v[2]:+.1f}]</span></td>'

def forest(key, title):
    W, rowh, x0, x1, lo, hi = 640, 34, 170, 620, -6, 12
    X = lambda v: x0 + (max(lo, min(hi, v)) - lo) / (hi - lo) * (x1 - x0)
    H = 40 + rowh * len(done)
    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" xmlns="http://www.w3.org/2000/svg" font-family="Apple SD Gothic Neo" font-size="11">']
    for v in range(lo, hi + 1, 2):
        s.append(f'<line x1="{X(v)}" y1="20" x2="{X(v)}" y2="{H-14}" stroke="{"#333" if v == 0 else "#e3e3e3"}" stroke-width="{1.2 if v == 0 else 1}"/>'
                 f'<text x="{X(v)}" y="{H-2}" text-anchor="middle" fill="#666">{v:+d}</text>')
    s.append(f'<circle cx="{x0}" cy="10" r="4" fill="#999"/><text x="{x0+8}" y="14" fill="#555">본 실행 158문항</text>'
             f'<circle cx="{x0+120}" cy="10" r="4" fill="#1f5fa8"/><text x="{x0+128}" y="14" fill="#555">held-out 208문항</text>')
    for i, (k, n) in enumerate(done):
        y = 32 + i * rowh
        s.append(f'<text x="4" y="{y+8}" fill="#111">{n}</text>')
        m = main[k][key]; h = S[k]["all"][key]
        s.append(f'<line x1="{X(m[1])}" y1="{y}" x2="{X(m[2])}" y2="{y}" stroke="#999" stroke-width="2"/><circle cx="{X(m[0])}" cy="{y}" r="4" fill="#999"/>')
        s.append(f'<line x1="{X(h["lo"])}" y1="{y+12}" x2="{X(h["hi"])}" y2="{y+12}" stroke="#1f5fa8" stroke-width="2"/><circle cx="{X(h["pp"])}" cy="{y+12}" r="4" fill="#1f5fa8"/>')
    s.append("</svg>")
    return f'<div class="fig"><div class="figt">{title}</div>{"".join(s)}</div>'

def n_ok(key):
    return sum(S[k]["all"][key]["lo"] > 0 for k, _ in done), sum(S[k]["all"][key]["hi"] < 0 for k, _ in done)

ltp, ltn = n_ok("LH-T"); lop, lon = n_ok("LH-O")
prim = "".join(f'<tr><td>{n}</td>' + "".join(f'<td>{S[k]["all"]["acc"][c]:.1f}</td>' for c in ("O", "T", "LS", "LH")) +
               ci(S[k]["all"]["LH-T"]) + ci(S[k]["all"]["LH-O"]) + cim(main[k]["LH-T"]) + cim(main[k]["LH-O"]) + "</tr>" for k, n in done)
sec = "".join(f'<tr><td>{n}</td>' + "".join(ci(S[k]["all"][d]) for d in ("LS-T", "LS-O", "LH-LS", "T-O")) + "</tr>" for k, n in done)
SUBS = [("gui_th", "태국어 화면"), ("gui_not_th", "태국어 외 화면"), ("textdep_dependent", "텍스트 의존 문항"), ("textdep_independent", "텍스트 비의존 문항"),
        ("group_noncandidate", "비후보 187문항"), ("group_pilot", "pilot 12문항"), ("group_excluded", "주석 제외 9문항"), ("without_source_issue", "source_issue 쌍 제외")]
EXP = [("EXPLORATORY_names_1", "이름 1개 (추출 성공)"), ("EXPLORATORY_names_2+", "이름 2개 이상 (추출 성공)"), ("EXPLORATORY_names_fail", "추출 실패")]
def subtab(lst):
    out = ""
    for k, n in done:
        for i, (s, lab) in enumerate(lst):
            r = S[k][s]
            if not r.get("n_pairs"): continue
            out += (f'<tr><td>{n if i == 0 else ""}</td><td>{lab}</td><td>{r["n_pairs"]:,}</td><td>{r["acc"]["O"]:.1f}</td><td>{r["acc"]["T"]:.1f}</td><td>{r["acc"]["LH"]:.1f}</td>'
                    + ci(r["LH-T"]) + ci(r["LH-O"]) + "</tr>")
    return out
MAINROWS = list(csv.DictReader(open(B / "analysis_methodL_20261125/summary_7models.csv")))
mO = lambda k, sub: float(next(r["O"] for r in MAINROWS if r["model"] == k and r["subset"] == sub))
th = "".join(f'<tr><td>{n}</td><td>{mO(k, "gui_th"):.1f}</td><td>{mO(k, "no_th"):.1f}</td><td>{S[k]["gui_th"]["acc"]["O"]:.1f}</td><td>{S[k]["gui_not_th"]["acc"]["O"]:.1f}</td>'
             f'<td>{S[k]["all"]["T-O"]["pp"]:+.1f}</td><td>{main[k]["T"] - main[k]["O"]:+.1f}</td></tr>' for k, n in done)
unp = ", ".join(f'{n} {sum(S[k]["unparsed"].values())}' for k, n in done)
now = datetime.now().strftime("%Y-%m-%d %H:%M")

body = f"""
<div class="kicker">중간 점검 · {now} KST · {len(done)}/7개 모델</div>
<h1>Held-out 확인 결과 (중간)</h1>
<div class="sub">고정 편집(Qwen3-8B, L-D-H)을 개발에 쓰지 않은 208문항 6,200쌍에서 다시 확인</div>
<div class="box"><b>지금까지.</b> 결과가 나온 {len(done)}개 모델({", ".join(n for _, n in done)}) 가운데
L-D-H가 T보다 높은 모델 {ltp}개, 낮은 모델 {ltn}개, O보다 높은 모델 {lop}개, 낮은 모델 {lon}개다(95% 구간이 0을 포함하지 않는 경우만 셈).
본 실행 158문항에서는 같은 모델들이 T와 O 모두보다 높았다. 미리 정한 판정 기준은 "L-D-H &gt; T가 7개 중 5개 이상이면 재현"이며,
남은 모델({", ".join(todo) if todo else "없음"})의 결과가 나와야 판정할 수 있다.</div>

<h2>1. 설정</h2>
<table class="meta">
<tr><th>문항</th><td>전체 366문항 중 본 실행 158문항을 뺀 208문항, 방향 쌍 6,200개(다른 언어 화면 파일이 들어간 10쌍 제외). 비후보 187문항이 5,570쌍으로 대부분.</td></tr>
<tr><th>조건</th><td>O 원래 질문 · T 이름·보기 번역(Gemma 3 12B, 화면 안 봄) · L-D-S, L-D-H 고정 편집기 Qwen3-8B @47719a24 (주 조건 L-D-H)</td></tr>
<tr><th>계획</th><td>결과 전 고정: ANALYSIS_PLAN_HELDOUT_20261126.md (sha256 9e7bcd42…), 부록 (edfebd66…). 주 비교 L-D-H − T, L-D-H − O.</td></tr>
<tr><th>통계</th><td>정확도 = 정답 / 6,200쌍(못 읽은 응답은 오답; 실제 0건: {unp}). 95% 구간은 문항 단위 bootstrap(parallel_id, 10,000회, seed 20261109). 차이는 %p. 파란 칸은 구간이 0을 포함하지 않는 경우.</td></tr>
</table>

<h2>2. 편집 단계 결과</h2>
<table><tr><th>지표</th><th>held-out 6,200쌍</th><th>본 실행 4,740쌍</th></tr>
<tr><td>이름 추출 실패 (고유 질문 기준)</td><td>432 / 1,245 (35%)</td><td>13 / 945 (1.4%)</td></tr>
<tr><td>L-D-S 편집 성공 / 원래 질문으로 되돌아감</td><td>2,890 (47%) / 2,592 (42%)</td><td>4,496 (95%) / 194 (4%)</td></tr>
<tr><td>L-D-H 편집 성공 / 일부만 고침</td><td>3,315 (53%) / 2,651 (43%)</td><td>4,433 (94%) / 304 (6%)</td></tr></table>
<p class="note">원인: 이름이 2개 이상인 질문에서 편집기가 occurrence 칸에 순번(0, 1, 2)을 적어 원문 위치를 찾지 못함. held-out은 이런 질문이 1,245개 중 449개, 본 실행은 945개 중 15개.
"한 번만 나오는 이름은 occurrence 0" 규칙으로 저장된 응답을 다시 검사하면 432건 중 420건이 복구됨(보정판, 아직 실행 전).</p>

<h2>3. 주 비교</h2>
<table><tr><th>모델</th><th>O</th><th>T</th><th>L-D-S</th><th>L-D-H</th><th>L-D-H − T</th><th>L-D-H − O</th><th>본 실행 L-D-H − T</th><th>본 실행 L-D-H − O</th></tr>{prim}</table>
<p class="note">본 실행 값은 158문항 결과 보고서(문항 평균 방식)에서 옮김. held-out은 계획대로 쌍 기준 정확도.</p>
{forest("LH-T", "L-D-H − T (%p): 본 실행 vs held-out")}
{forest("LH-O", "L-D-H − O (%p): 본 실행 vs held-out")}

<h2>4. 보조 비교</h2>
<table><tr><th>모델</th><th>L-D-S − T</th><th>L-D-S − O</th><th>L-D-H − L-D-S</th><th>T − O</th></tr>{sec}</table>

<h2>5. 문항 집합의 차이: 고칠 문제가 얼마나 있었나</h2>
<table><tr><th>모델</th><th>본 실행 O<br>태국어 화면</th><th>본 실행 O<br>그 외</th><th>held-out O<br>태국어 화면</th><th>held-out O<br>그 외</th><th>held-out<br>T − O</th><th>본 실행<br>T − O</th></tr>{th}</table>
<p class="note">본 실행 158문항은 태국어 화면에서 O가 크게 떨어졌고(언어 불일치가 실제로 성능을 깎음), held-out은 그 차이가 훨씬 작다.</p>

<h2>6. 부분집합 (보조)</h2>
<table><tr><th>모델</th><th>부분집합</th><th>쌍</th><th>O</th><th>T</th><th>L-D-H</th><th>L-D-H − T</th><th>L-D-H − O</th></tr>{subtab(SUBS)}</table>
<p class="note">매핑 점검 20문항 제외 분석은 목록 파일 위치를 아직 확인하지 못해 적용하지 않았다(확인 필요).</p>

<h2>7. 탐색적 분석: 질문 속 이름 개수</h2>
<p class="note">부록 계획에 결과 전 적어 둔 탐색적 분석. 이름 개수는 고정 편집기의 추출 결과 기준.</p>
<table><tr><th>모델</th><th>부분집합</th><th>쌍</th><th>O</th><th>T</th><th>L-D-H</th><th>L-D-H − T</th><th>L-D-H − O</th></tr>{subtab(EXP)}</table>

<h2>8. 읽는 법과 주의</h2>
<ul>
<li><b>측정된 것.</b> 결과가 나온 모델에서 held-out L-D-H는 T나 O보다 높지 않았다. 추출이 성공한 이름 1개 질문만 보아도 이득의 근거가 없다.</li>
<li><b>해석(미검증).</b> held-out 문항은 언어 불일치로 인한 손해 자체가 작아(T − O가 0 근처, 태국어 화면 격차도 작음) 편집이 얻을 몫이 적고, 질문을 바꾸는 데서 오는 손해만 남았을 수 있다. 본 실행 158문항은 '구조 후보'로 골라진 문항이라 이 선별이 차이를 만들었을 가능성이 있다(확인 필요).</li>
<li><b>아직 판정 전.</b> 7개 중 {len(done)}개 결과이며, 본 실행에서 효과가 컸던 InternVL2.5(+9.4%p)와 UI-TARS(+5.3%p) 결과가 남아 있다.</li>
<li>14개 주 비교에 다중비교 보정은 하지 않았다(계획대로). 모델 수 대비 몇 개에서 차이가 났는지로 요약한다.</li>
</ul>

<h2>9. 다음</h2>
<ul>
<li>남은 모델 결과가 나오는 대로 같은 분석을 돌려 이 보고서를 갱신한다. 전체 완료는 11월 28일 낮 무렵(추정).</li>
<li>보정판(추출 규칙 수정, 약 9~10시간·2달러 안팎 추정)은 7개 모델 결과를 본 뒤 실행 여부를 다시 정한다.</li>
<li>논문 방향(메소드를 주 기여로 둘지, 언어 불일치가 큰 질문에 한정한 조건부 결과로 둘지)은 전체 결과 후 함께 정한다.</li>
</ul>
"""
css = """
:root { --ink:#1b1b1b; --muted:#666; --rule:#ddd; --soft:#f4f6f9; --accent:#1f5fa8; }
@page { size: A4; margin: 15mm 14mm; }
body { font-family: "Apple SD Gothic Neo", sans-serif; color: var(--ink); font-size: 9.6pt; line-height: 1.6; word-break: keep-all; background:#fff; }
h1 { font-size: 21pt; margin: 4px 0 6px; } h2 { font-size: 13pt; border-bottom: 2px solid var(--ink); padding-bottom: 4px; margin-top: 22px; page-break-after: avoid; }
.kicker { color: var(--muted); font-size: 9pt; } .sub { color: var(--muted); font-size: 10.5pt; margin-bottom: 12px; }
.box { background: var(--soft); border-left: 4px solid var(--accent); padding: 10px 14px; margin: 12px 0; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 8.6pt; page-break-inside: avoid; }
th, td { border-bottom: 1px solid var(--rule); padding: 4px 6px; text-align: right; vertical-align: top; } th:first-child, td:first-child { text-align: left; }
th { background: #fafafa; font-weight: 600; } td.hl { background: #eef4fb; font-weight: 600; }
.meta th { width: 60px; text-align: left; background: none; color: var(--muted); } .meta td { text-align: left; }
.ci { color: var(--muted); font-size: 7.8pt; } .note { color: var(--muted); font-size: 8.4pt; }
.fig { margin: 8px 0; page-break-inside: avoid; } .figt { font-weight: 600; font-size: 9.4pt; margin-bottom: 2px; }
ul { padding-left: 18px; } li { margin: 4px 0; }
"""
doc = f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>Held-out 중간 결과</title><style>{css}</style></head><body>{body}</body></html>'
htmlp = OUTD / "heldout_중간결과_20261127.html"; pdf = OUTD / "heldout_중간결과_20261127.pdf"
htmlp.write_text(doc, encoding="utf-8")
subprocess.run(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={pdf}", htmlp.as_uri()], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
print(pdf, "models", [n for _, n in done])
