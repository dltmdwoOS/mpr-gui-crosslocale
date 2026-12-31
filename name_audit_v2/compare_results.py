"""Produce a self-contained Korean reader for the small set of principal, paired effects."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRIMARY = ROOT/'reviewed'/'primary'
TABLES = ROOT/'reviewed'/'tables'
MODELS = dict(qwen3_vl_8b='Qwen3-VL-8B', qwen3_vl_4b='Qwen3-VL-4B',
              internvl35_8b='InternVL3.5-8B', internvl35_4b='InternVL3.5-4B',
              internvl25_8b='InternVL2.5-8B', uitars_15_7b='UI-TARS-1.5-7B',
              minicpm_v45='MiniCPM-V 4.5')
DUO = ['qwen3_vl_8b', 'internvl35_4b']
AXES = ('v1','common_v1','common_v2','v2','change')
B4 = '후속 출처 교차'
B7 = '통제 실험'
BA = '자동 정렬'
BG = '위치와 관계 추론'
GROUPS = {
    B4: '같은 장비에서 원래 4행 배치를 추적했다. RR은 본문과 보기에 병렬 명칭을, TT는 같은 위치에 화면 정보 없이 번역한 명칭을 쓴다. 첫 글자는 본문, 둘째 글자는 보기를 가리킨다.',
    B7: 'B200의 새 실행에서 동일한 화면과 같은 질문을 묶었다. 과거 RTX에서 발표한 숫자는 별도 표에 있다. 개발과 후속은 선정 과정이 다르다.',
    BA: '자동 방법 V1은 본문의 이름만 OCR 후보로 바꾼다. 입력을 보존하고 비교에 쓸 문항과 채점 키를 검수했다. 전체 REL의 InternVL3.5-8B는 원문 예측이 있는 범위다.',
    BG: '네 언어의 동일 문항에서 위치 적중률과 객관식 정답률을 짝지었다. 서로 다른 과제의 변화량 차이이며 인과적 매개효과로 해석할 수 없다.'
}
def definitions():
    specs = {}
    def add(group, exp, effects, models, table, metric='generation', weight='pair'):
        for stat, label in effects.items():
            key = exp+'__'+stat
            assert key not in specs
            specs[key] = dict(group=group, title=label, experiment=exp, statistic=stat,
                              models=list(models), table=table, metric=metric, weight=weight)
    add(B4, 'source_B200_24', dict(RR_TT='병렬 명칭 − 번역 명칭', stem='본문의 출처 효과',
         options='보기의 출처 효과', interaction='출처 간 상호작용', stem_minus_options='본문 효과 − 보기 효과',
         RR_O='병렬 명칭 − 원문', TT_O='번역 명칭 − 원문'), DUO, 'bridge24_{}')
    for code, name in [('rel_D','텍스트 의존형'),('rel_I','텍스트 비의존형')]:
        add(B7, code, dict(R_O=name+' · R − O', C_O=name+' · C − O'), MODELS, 'panel_{}')
    add(B7, 'expa', dict(R_T='개발 · R − T'), MODELS, 'panel_{}', weight='item')
    add(B7, 'follow', dict(R_T='후속 · R − T'), MODELS, 'panel_{}')
    add(B7, 'stem', dict(Rstem_O='개발 · 본문 병렬 명칭 − 원문',Ropts_O='개발 · 보기 병렬 명칭 − 원문'),
        MODELS, 'panel_{}', weight='item')
    add(BA, 'auto_REL', dict(V1_O='전체 REL · V1 − 원문'), MODELS, 'auto')
    add(BA, 'phaseB_follow', dict(proposed_O='후속 · V1 − 원문',
        V1_t_matched_positions='후속 · V1 − 같은 위치 번역',V1_same_family='후속 · V1 − 같은 계열의 다른 화면',
        V1_other_family='후속 · V1 − 다른 계열의 화면'), DUO, 'controls_auto')
    add(BA, 'auto_scope', dict(both_V1='개발 · 본문과 보기 편집 − 본문 편집'), DUO, 'linked')
    add(BG, 'ground_link', dict(ground='기준 요소 적중 · V1 − 원문',MCQ='객관식 정답 · V1 − 원문',
        gap='위치 적중 변화 − 객관식 변화'), DUO, 'linked', metric='point+generation')
    return specs

def build(available=False):
    specs = definitions()
    tasks = defaultdict(dict)
    for name, s in specs.items():
        for m in s['models']:
            path = s['table'].format(m)+'.csv.gz'
            k = (s['experiment'], s['statistic'], s['metric'], s['weight'], m)
            assert k not in tasks[path]
            tasks[path][k] = name
    allrows = defaultdict(dict)
    sources = {}
    for path, study in tasks.items():
        f = TABLES/path
        if available and not f.is_file():
            continue
        sources[path] = hashlib.sha256(f.read_bytes()).hexdigest()
        with gzip.open(f, 'rt', encoding='utf8', newline='')as stream:
            for i,row in enumerate(csv.DictReader(stream),2):
                k=tuple(row[z] for z in ('experiment','statistic','metric','weighting','model'))
                if row['comparison']!='all' or k not in study or row['sample'] not in AXES:
                    continue
                rows=allrows[study[k]].setdefault(row['model'],{})
                assert row['sample'] not in rows and row['unit']=='pp'
                z={part:float(row[part])for part in ('estimate','lo','hi')}
                assert all(math.isfinite(v)for v in z.values())and z['lo']<=z['hi']
                z.update({part:int(row[part]) for part in ('n','items','seed')})
                rows[row['sample']]=dict(z,keys=row['keyset'],holm=row['p_holm'],line=i,file=path)
    tabs=[]
    for key,s in specs.items():
        panels=[]
        for m in s['models']:
            data=allrows[key].get(m)
            if available and not data:
                continue
            assert data and set(data)==set(AXES),(m,key,str(data)[:200])
            pre,old,new,post,move=[data[z]for z in AXES]
            for field in ('n','items','keys'):
                assert old[field]==new[field]==move[field]
            assert abs(new['estimate']-old['estimate']-move['estimate'])<1.1e-6
            assert pre['n']>=old['n'] and post['n']>=new['n']
            panels.append(dict(name=MODELS[m],data=data))
        if panels:tabs.append(dict(id=key,title=s['title'],group=s['group'],rows=panels,
                                  weight='문항 균등' if s['weight']=='item' else '쌍 균등'))
    assert tabs and (available or len(tabs)==len(specs))
    return dict(sets=tabs,notes=GROUPS,sources=sources,partial=available)

PAGE = '''<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';script-src 'unsafe-inline';style-src 'unsafe-inline';base-uri 'none'">
<title>MPR-GUI · 명칭 검수 전후 비교</title>
<style>
:root{font-family:system-ui,"Noto Sans CJK KR","Malgun Gothic",sans-serif;color:#182932;background:#f5f6f3;line-height:1.58;--green:#00675d;--line:#cbd7d3;--muted:#4b6067;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}body{margin:0}main,header>div{margin:auto;max-width:1120px;padding:0 30px}header{background:#0f3337;color:white;padding:24px 0 30px;border-top:5px solid #92dbbc}
.kicker{font-size:13px;color:#b8e6d4;letter-spacing:.08em;font-weight:650}h1,h2,h3,p{margin:0;word-break:keep-all;overflow-wrap:anywhere}h1{font-size:clamp(24px,3vw,32px);line-height:1.25;margin:5px 0 10px;letter-spacing:-.045em}h2{font-size:21px;letter-spacing:-.035em}header p{max-width:970px;font-size:15px;color:#e3f0ef}
nav,.bar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px}
nav{margin:20px 0 14px}label,small,.small{font-size:13px;color:var(--muted)}label{display:block;font-weight:650;margin-bottom:3px}
select,button{font:inherit;border:1px solid #96aba8;border-radius:7px;color:inherit;background:white;padding:9px 13px;font-size:15px;font-weight:600;max-width:100%}
select{min-width:min(300px,100%)}button{cursor:pointer}button:hover{background:#edf5f1}button[aria-pressed=true]{color:white;background:var(--green);border-color:var(--green)}.steps{display:flex;gap:6px;flex-wrap:wrap}.steps button{font-size:14px;padding:7px 12px}.card{border:1px solid var(--line);border-radius:12px;background:white;margin:14px 0;padding:19px 23px}.tag{font-size:13px;color:var(--green);font-weight:660;background:#e5f4ed;border-radius:5px;padding:3px 8px}
#note{font-size:14px;margin:7px 0 18px;max-width:930px}.grid{display:grid;grid-template-columns:180px minmax(150px,1fr) 212px 172px;column-gap:14px;align-items:center;padding:9px 0;border-top:1px solid #e0e7e4}.grid strong{font-size:15px}.grid .ci{text-align:right;white-space:nowrap}.grid .ci b{font-size:18px}.grid .ci span{font-size:14px;color:var(--muted)}.ci.neg b{color:#92491d}.ci.pos b{color:var(--green)}.grid .nn{text-align:right;font-size:14px}.axis{color:var(--muted);font-size:13px}.line{position:relative;height:32px;background:linear-gradient(90deg,transparent 49.8%,#bdc6c7 49.8%,#bdc6c7 50.2%,transparent 50.2%)}
.line i{height:3px;position:absolute;border-radius:2px;top:15px;background:currentColor}.line i:before,.line i:after{content:"";background:currentColor;width:2px;height:11px;position:absolute;top:-4px}.line i:after{right:0}.line em{width:11px;height:11px;position:absolute;top:11px;border-radius:50%;transform:translateX(-50%);background:currentColor;box-shadow:0 0 0 2px white}.ticks{display:flex;justify-content:space-between;margin:0 -4px}
#caption{margin-top:8px}.tablebox{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px;margin:10px 0}th,td{text-align:right;border-bottom:1px solid #dee5e2;padding:9px 8px;white-space:nowrap}td:first-child,th:first-child{text-align:left;padding-left:0;font-weight:600}td:last-child{font-weight:bold;background:#edf5f2}th{color:var(--muted);font-size:13px}summary{cursor:pointer;font-size:14px;font-weight:bold;color:var(--green)}details{padding-top:13px}details p{margin:7px 0;font-size:14px}code{display:block;font-size:12px;margin:6px 0;overflow-wrap:anywhere;color:var(--muted)}footer{padding:8px 4px 32px}a{color:var(--green);margin-right:22px}#how{color:var(--green);font-size:14px;font-weight:600;margin-bottom:6px}#brief{font-size:14px;margin:3px 0 9px}noscript{display:block;padding:20px}#chooser{max-width:100%}
@media(max-width:900px){.grid{grid-template-columns:164px 1fr 199px}.grid .nn{grid-column:1/-1;font-size:12px}.axis .nn{display:none}}
@media(max-width:675px){main,header>div{padding:0 14px}.card{padding:16px}.grid{grid-template-columns:auto 1fr;gap:3px 6px}.grid .line,.grid .ticks{grid-column:1/-1;grid-row:2}.grid .ci{grid-column:2;grid-row:1}.grid strong{font-size:13px}.grid .ci span{font-size:12px;display:block}.grid .ci b{font-size:15px}.grid .nn{grid-row:3}.axis{font-size:12px}.steps button{padding:7px 8px;font-size:13px}select{width:100%;min-width:0}#chooser{width:100%}nav{margin-top:13px}.ticks{margin:6px 0 0}}
@media print{header{background:white;color:black;padding:8px 0}header p,.kicker{color:#333}nav,footer{display:none}.card{break-inside:avoid}.line,.line i,.line em{print-color-adjust:exact}.axis .nn{display:none}}
</style></head><body>
<header><div><div class="kicker">MPR-GUI &nbsp; / &nbsp; 명칭 검수 2.4.1</div>
<h1>같은 문항에서 얼마나 달라졌나</h1>
<p>원래 전체와 검수 후 전체의 차이에는 표본 구성의 영향도 들어갑니다. 같은 문항과 언어쌍에서 생긴 변화는 ‘공통 쌍의 변화’를 선택해 확인하세요.</p></div></header>
<main><noscript>그래프를 보려면 자바스크립트가 필요합니다. REPORT_KO.md와 results_delta.csv에 원수치가 있습니다.</noscript>
<nav aria-label="결과 선택"><div id="chooser"><label for="study">비교 항목</label><select id="study"></select></div>
<div><label>확인할 결과</label><div role="group" aria-label="표본과 판본" id="buttons" class="steps"></div></div></nav>
<section class="card" aria-live="polite"><div class="bar"><h2 id="title"></h2><span class="tag" id="w"></span></div>
<p id="note"></p><div id="how"></div><div id="plot"></div><p class="small" id="caption"></p></section>
<section class="card"><h2>표본 변화와 같은 쌍에서의 변화</h2>
<p id="brief">제외 영향, 공통 쌍의 변화, 추가 영향을 더하면 전체 차이가 됩니다. 단위는 모두 %p입니다.</p>
<div class="tablebox" tabindex="0"><table><thead><tr><th scope="col">모델</th><th scope="col">검수 전</th><th scope="col">검수 후</th><th scope="col">제외 영향</th><th scope="col">공통 쌍의 변화</th><th scope="col">추가 영향</th><th scope="col">전체 차이</th></tr></thead><tbody id="tbl"></tbody></table></div>
<p class="small">제외 영향은 원 표본에서 공통 표본으로 좁힐 때, 추가 영향은 공통 표본에서 검수 후 표본으로 넓힐 때의 차이입니다. 공통 쌍의 변화에는 입력 변경, 실행 차이, 정답 재채점 중 해당하는 영향이 함께 들어갑니다. 반올림으로 합이 조금 다를 수 있습니다.</p>
<details><summary>근거 파일과 재표집 기준</summary><p>원문 O, 주변 문맥을 유지한 병렬 명칭 R, 이름을 유지한 병렬 문맥 C, 지정된 명칭만 번역한 T를 비교합니다. 자동 본문 정렬 V1은 원문 명칭을 추출하고 화면 OCR 후보와 연결합니다.</p><p>각 구간은 문항 단위 군집 재표집 10,000회의 95% 구간입니다. 개별 구간은 다중비교 보정 전입니다. 함께 기록된 Holm 보정값의 적용 범위는 보고서를 참조하세요. 행 번호는 CSV 헤더부터 1로 셉니다.</p><div id="src"></div></details></section>
<footer><a href="REPORT_KO.md">결과 보고서</a><a href="results_delta.csv">수치 원장</a><a href="REPLAY.md">검산 방법</a></footer>
</main>
<script>
"use strict";
const db=DATAHERE;
const steps={v2:"검수 후",v1:"검수 전",common_v1:"공통 쌍 · 전",common_v2:"공통 쌍 · 후",change:"공통 쌍의 변화"};
const labels={v2:"검수 후 조건 간 차이",v1:"검수 전 조건 간 차이",common_v1:"두 시점에 모두 남은 쌍에서 검수 전 차이",common_v2:"두 시점에 모두 남은 쌍에서 검수 후 차이",change:"공통 쌍에서 검수 후 차이 − 검수 전 차이"};
const byId=id=>document.getElementById(id);
const num=n=>n.toLocaleString("ko-KR");
const fmt=x=> (Math.abs(x)<.005?"0.00":((x>0?"+":"−")+Math.abs(x).toFixed(2)));
const tabs=byId("study"),group={};let step="v2";
for(const c of db.sets){
 if(!group[c.group]){group[c.group]=document.createElement("optgroup");group[c.group].label=c.group;tabs.append(group[c.group])}
 group[c.group].append(new Option(c.title,c.id));
}
for(const [id,title]of Object.entries(steps)){
 const b=document.createElement("button");b.type="button";b.textContent=title;b.dataset.step=id;
 b.onclick=()=>{step=id;paint()};byId("buttons").append(b);
}
function paint(){
 const s=db.sets.find(t=>t.id===tabs.value); const key=s.rows.map(t=>t.data[step]);
 for(const p of byId("buttons").children)p.setAttribute("aria-pressed",String(p.dataset.step===step));
 byId("title").textContent=s.title;
 byId("note").textContent=db.notes[s.group];
 byId("how").textContent=labels[step]+"  (%p)";
 byId("w").textContent=(db.partial?"부분 검산 · ":"")+s.group+"  /  "+s.weight;
 const span=Math.max(...key.flatMap(r=>[Math.abs(r.lo),Math.abs(r.hi),Math.abs(r.estimate)]));
 const scale=([.25,.5,1,2,3,4,5,6,8,10,12,15,20,25,30,40,50,75,100,200].find(a=>a>=span*1.04)||300);
 const pos=x=>50+50*x/scale;
 let html='<div class="grid axis"><span>모델</span><div class="ticks"><span>−'+scale+'</span><span>0</span><span>+'+scale+'</span></div><div class="ci">추정치 [95% 구간]</div><div class="nn">문항 / 언어쌍 사례</div></div>';
 let rows="";const src=byId("src");src.replaceChildren();
 for(const t of s.rows){
  const a=t.data, r=a[step], col=r.estimate>=0?"#08746b":"#ab5220";
  html+='<div class="grid"><strong>'+t.name+'</strong><div aria-hidden="true" class="line" style="color:'+col+'"><i style="left:'+pos(r.lo)+'%;width:'+(pos(r.hi)-pos(r.lo))+'%"></i><em style="left:'+pos(r.estimate)+'%"></em></div><div class="ci '+(r.estimate>=0?"pos":"neg")+'"><b>'+fmt(r.estimate)+'</b> <span>['+fmt(r.lo)+', '+fmt(r.hi)+']</span></div><div class="nn">'+num(r.items)+'문항 / '+num(r.n)+'쌍</div></div>';
  const v=a.v1.estimate, q=a.v2.estimate;
  rows+='<tr><th scope="row">'+t.name+'</th>'+[v,q,a.common_v1.estimate-v,a.change.estimate,q-a.common_v2.estimate,q-v].map(n=>'<td>'+fmt(n)+'</td>').join("")+'</tr>';
  const e=document.createElement("code");
  e.textContent=t.name+"  ·  "+r.file+"  #"+r.line+"  ·  seed "+r.seed+(r.holm?"  ·  Holm p "+r.holm:"")+"  ·  표본 SHA-256 "+r.keys;
  src.append(e)
 }
 byId("plot").innerHTML=html;byId("tbl").innerHTML=rows;
 byId("caption").textContent="점은 추정치, 가로선은 95% 구간입니다. 눈금은 선택에 따라 바뀝니다. "+(step==="change"?"변화량의 구간은 같은 문항을 함께 다시 뽑아 구했습니다.":"차이를 계산한 순서와 가중 방식을 확인하세요.");
}
tabs.addEventListener("change",paint);paint();
</script></body></html>
'''

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--available',action='store_true')
    ap.add_argument('--verify',action='store_true')
    args=ap.parse_args()
    db=build(args.available)
    page=PAGE.replace('DATAHERE',json.dumps(db,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))
    out=(ROOT/'work' if args.available else PRIMARY)/'compare.html'
    if args.verify:assert out.read_text(encoding='utf8')==page
    else:out.write_text(page,encoding='utf8')
    print(len(db['sets']),'effects,',sum(len(v['rows'])for v in db['sets']),'model comparisons')

if __name__=='__main__':main()
