"""Rebuild the paper-facing control tables from released records, checking denominators and decompositions."""
import argparse, csv, gzip, json
from pathlib import Path

N=Path(__file__).resolve().parent
D=N/'reviewed/tables'
P=D.parent/'predictions'
TARGET=D.parent/'primary/CONTROL_RESULTS_KO.md'
MODELS=dict(qwen3_vl_8b='Qwen3-VL-8B',qwen3_vl_4b='Qwen3-VL-4B',internvl35_8b='InternVL3.5-8B',
            internvl35_4b='InternVL3.5-4B',internvl25_8b='InternVL2.5-8B',uitars_15_7b='UI-TARS-1.5-7B',
            minicpm_v45='MiniCPM-V 4.5')
DEFAULTS={'rel_D':('D','pair','R_O'),'rel_I':('I','pair','R_O'),'expa':('main','item','R_T'),
          'follow':('follow','pair','R_T'),'stem':('stem','item','Rstem_O')}
def read(name):
    p=D/name
    with (gzip.open if p.suffix=='.gz'else open)(p,'rt',encoding='utf-8',newline='')as f:yield from csv.DictReader(f)
def keyed(it,keys):
    result={}
    for row in it:
        key=tuple(row[k]for k in keys.split())
        assert key not in result,key
        result[key]=row
    return result
def same(a,b):
    assert abs(float(a)-float(b))<6.e-7,(a,b)
def pp(value):
    n=round(float(value),2)
    return (f'{n:+.2f}' if n else '0.00').replace('-','−')
def ci(r,n='estimate'):
    return f"{pp(r[n])} [{pp(r['lo'])}, {pp(r['hi'])}]"
def range_pp(v):
    return f'{pp(min(v))}~{pp(max(v))}'
def prob(r):
    p=r['p_holm']
    return ('<0.001'if p and float(p)<.001 else format(float(p),'.3f')if p else '산출 전')
def build(partial):
    out=[]
    suffix='_interim'if partial else ''
    dec=keyed(read('correction_contributions'+suffix+'.csv'),'model experiment statistic weighting source_class')
    contrasts=keyed(read('group_contrasts.csv'),'model experiment sample weighting')
    toler=keyed(read('pending_bounds.csv'),'model experiment contrast weight subset')
    transfer=keyed(read('execution_shift'+suffix+'.csv'),'model experiment compared_to version metric statistic weight')
    def put(s):out.append(s)
    def table(columns,rows):
        out.append('| '+' | '.join(columns)+' |')
        out.append('|---|'+'---:|'*(len(columns)-1))
        for row in rows:
            assert len(row)==len(columns)
            out.append('| '+' | '.join(map(str,row))+' |')
        out.append('')
    data={};gates=[]
    codes=[m for m in MODELS if not partial or (D/('panel_'+m+'.csv.gz')).is_file()]
    assert codes and (partial or len(codes)==7)
    for m in codes:
        data[m]=keyed((r for r in read('panel_'+m+'.csv.gz')if r['metric']=='generation'),
                      'experiment sample comparison statistic')
        rec=json.loads((P/(m+'_receipt.json')).read_text(encoding='utf-8'))
        assert rec['n']==55372 and rec['gate']['pass_gate']
        a=rec['gate']['native_paired'];b=rec['gate']['original_native']
        assert a['n']==160 and min(int(a[k])for k in ('label','first'))>=157
        gates.append([MODELS[m],rec['edition'],f"{a['label']}/160",f"{a['first']}/160",f"{b['label']}/{b['n']}",
                      f"{rec['unparsed']:,}"])
    def row(m,e,s=None,v='v2',c='all'):
        return data[m][e,v,c,s or DEFAULTS[e][2]]
    def n(e,c='all'):
        (items,n),={(int(row(m,e,c=c)['items']),int(row(m,e,c=c)['n']))for m in codes}
        return f'{items:,}문항 {n:,}방향'
    def value(*args,**kw):return float(row(*args,**kw)['estimate'])
    def group(m,kind,w):
        r=contrasts[m,kind,'v2',w]
        e,f,s=('expa','follow','R_T')if kind.startswith('main-')else('rel_D','rel_I',kind[10:])
        for expected,side,k in [(e,'left','keys1'),(f,'right','keys2')]:
            cell=row(m,expected,s,c='all'if DEFAULTS[expected][1]==w else 'alt_weight')
            assert cell['keyset']==r[k]
            same(cell['estimate'],r[side])
        same(float(r['left'])-float(r['right']),r['delta'])
        assert partial or r['p_holm']
        return r
    put('# 같은 장비에서 다시 푼 명칭 통제 실험\n')
    if partial:put('**진행 중인 집계다. 중간 표의 모델 간 다중검정 수치는 인용하지 않는다.**\n')
    put('검수 전후를 한 장비에서 풀어 교정과 실행 환경의 영향을 구분했다. 같은 모델에서 화면 바이트와 최종 문항이 모두 같은 경우에만 답을 공유했다. 한 모델의 55,372입력에는 여러 조건의 비교에 필요한 교정 전·중간·교정 후 입력이 들어 있다. 모든 표는 처음 생성한 답안을 채점한다. 미파싱은 오답이고 차이는 %p다. 대괄호는 의미 문항별로 10,000회 재표집한 개별 95% 구간이다.\n')
    put('## 1. 명칭과 문맥\n')
    put(f"화면 글자 의존형 {n('rel_D')}, 비의존형 {n('rel_I')}을 사용했다. 질문과 화면 언어가 다른 조합만 비교하며 한 방향마다 같은 가중치를 준다. R은 병렬 질문의 대응 명칭을 옮기고 C는 명칭을 유지한 채 주변 문맥을 옮긴다. 원문은 O다. 집단 간 차이는 의존형의 R−O에서 비의존형의 R−O를 뺀 값이다.\n")
    rows=[]
    for m in codes:
        g=group(m,'D-minus-I_R_O','pair')
        rows.append([MODELS[m],ci(row(m,'rel_D')),ci(row(m,'rel_I')),ci(row(m,'rel_D','C_O')),ci(g,'delta'),prob(g)])
    table(['모델','의존 R−O','비의존 R−O','의존 C−O','집단 간 차이','보정 p'],rows)
    put('## 2. 병렬 표현과 화면 없는 명칭 번역\n')
    put(f"개발 {n('expa')}, 후속 {n('follow')}이다. T는 표시한 이름만 번역한다. 개발 주 분석은 문항 균등, 후속 주 분석은 방향 균등이어서 두 점추정치를 직접 빼지 않았다. 뒷부분 세 열은 두 표본 모두 문항 균등으로 통일한 대조다. 표본 구성과 교정 범위도 달라서 이 차이를 학습에 따른 과적합으로 단정할 수 없다.\n")
    rows=[]
    for m in codes:
        g=group(m,'main-minus-follow_R_T','item')
        rows.append([MODELS[m],ci(row(m,'expa')),ci(row(m,'follow')),pp(g['right']),ci(g,'delta'),prob(g)])
    table(['모델','개발 R−T','후속 R−T','후속 문항 균등','개발−후속 문항 균등','보정 p'],rows)
    put('집단 비교의 p는 같은 판본과 같은 가중 방식에서 모델 7개 × 대조 3개로 묶어 Holm 보정했다. 세 대조는 의존성에 따른 R−O 및 C−O 차이와 개발·후속 R−T 차이다. 두 집단에 공통 문항이 없음을 확인한 뒤 각 집단 안에서 따로 재표집했다. [전체 집단 대조](../tables/group_contrasts.csv)에 보조 가중 결과가 있다.\n')
    put('### 번역 자체도 원문보다 나아졌는가\n')
    put('첫 세 열은 생성 정확도(%)다. 개발은 문항마다 같은 가중치를 주고, 후속은 언어 방향별 한 쌍마다 같은 가중치를 준다. 각 행의 O·T·R은 동일한 문제와 정답을 쓴다. R−T가 양수일 때도 T가 O보다 좋은지 별도로 확인해야 한다.\n')
    rows=[]
    for m in codes:
        for e,label in [('expa','개발'),('follow','후속')]:
            acc=[row(m,e,'accuracy_'+x) for x in 'OTR']
            diff=[row(m,e,s) for s in ('T_O','R_T','R_O')]
            assert len({(x['keyset'],x['n'],x['weighting']) for x in acc+diff})==1
            assert all(x['unit']=='%' for x in acc) and all(x['unit']=='pp' for x in diff)
            for (i,j),effect in zip(((1,0),(2,1),(2,0)),diff,strict=True):
                same(float(acc[i]['estimate'])-float(acc[j]['estimate']),effect['estimate'])
                assert int(acc[i]['correct'])-int(acc[j]['correct'])==int(effect['wins'])-int(effect['losses'])
            rows.append([MODELS[m],label,*[f"{float(x['estimate']):.2f}" for x in acc],
                         ci(diff[0]),ci(diff[2])])
    table(['모델','표본','O','T','R','T−O','R−O'],rows)
    if 'internvl25_8b' in codes:
        effects=[row('internvl25_8b',e,'T_O') for e in ('expa','follow')]
        if all(float(x['lo'])>0 for x in effects):
            put(f"InternVL2.5-8B에서 T−O는 개발 {pp(effects[0]['estimate'])}%p, 후속 {pp(effects[1]['estimate'])}%p로 두 개별 구간이 모두 양수다. 병렬 표현과 이 명칭 번역 설정의 차이를 근거로 번역이 항상 무효라고 일반화할 수 없다.\n")
    put('## 3. 본문과 보기\n')
    put(f"개발 {n('stem')}에서 원문 대비 각 위치만 병렬 표현으로 옮긴 효과를 문항 균등으로 계산했다. 자동 편집기 V1의 실험과 구분한다. 네 조건은 원문, 본문만 교정, 보기만 교정, 양쪽 교정이다. 상호작용은 양쪽 교정 이득에서 각 위치만의 이득을 모두 뺀 값이다.\n")
    rows=[]
    for m in codes:
        r=[row(m,'stem',stat)for stat in ('Rstem_O','Ropts_O','stem_minus_options','interaction')]
        same(float(r[0]['estimate'])-float(r[1]['estimate']),r[2]['estimate'])
        rows.append([MODELS[m],*[ci(x)for x in r]])
    table(['모델','본문만−원문','보기만−원문','본문만−보기만','상호작용'],rows)
    put('## 4. 무엇이 수치를 바꿨나\n')
    put('옛 입력의 원래 분모에서 출발해 공통 문항과 방향만 남기고, 바뀐 번역 목록에 한해 먼저 구간 수정 전 원문을 Linux에서 재번역한 뒤, 명칭을 고치고, 마지막으로 정답을 고쳤다. 이 순서에서 나온 단계별 기여량은 서로 더할 수 있다. 순서를 바꿔도 같은 인과효과를 낸다고 볼 수 없다. 원래 분모와 교정 후 분모는 모두 이번 장비에서 평가했다.\n')
    for e,title in [('rel_D','의존형 R−O'),('expa','개발 R−T'),('follow','후속 R−T')]:
        put('### '+title+'\n')
        rows=[]
        for m in codes:
            q,w,s=DEFAULTS[e]
            cell={code:row(m,e,v=code) for code in ['v1','common_v1','common_v2','v2','change','controlled_input','rekey_only','backend_only']}
            assert len({r['keyset']for k,r in cell.items()if k!='v1'})==1
            delta=dec[m,e,s,w,'total']
            assert delta['key_digest']==cell['common_v1']['keyset']
            same(delta['contribution_pp'],cell['controlled_input']['estimate'])
            terms=[float(cell[k]['estimate'])for k in ('v1','common_v1','backend_only','controlled_input','rekey_only','v2')]
            a,b,d,f,g,z=terms
            same(b+d+f+g,z);same(cell['change']['estimate'],z-b)
            rows.append([MODELS[m],pp(a),pp(b-a),pp(d),ci(cell['controlled_input']),pp(g),pp(z)])
        table(['모델','교정 전','분모 변화','번역 재생','명칭 수정','정답 교정','교정 후'],rows)
    put('명칭 수정 열의 구간은 같은 문항을 함께 뽑은 교정 전후 차이의 구간이다. 수정 유형이 둘 이상인 방향은 [교정 유형별 기여](../tables/correction_contributions.csv)에서 복합으로 계산했다. 그 표의 신뢰구간은 유형 분석에 맞춘 공통 재표집 규칙이므로 주 분석 구간과 다를 수 있다.\n')
    put('## 5. 보류·중복·특정 언어에 민감한가\n')
    put('아래는 개별 모델의 효과 중 최솟값과 최댓값이다. 범위 양끝은 다른 모델일 수 있다. 보류 문항 제외는 확인 목록에 들어간 문항 전체를 제외한다. 정답 교정 문항 제외는 정답을 바꾼 5문항 전체를 빼는 별도 검사다. 태국어 제외는 질문·화면 어느 쪽에도 태국어가 없는 방향만 남긴다. 대칭 중복 제외는 O·R·T 어느 조건에서든 보기 중복이 있는 방향을 뺀다.\n')
    rows=[]
    for e,label in [('rel_D','의존 R−O'),('rel_I','비의존 R−O'),('expa','개발 R−T'),('follow','후속 R−T')]:
        q,w,s=DEFAULTS[e]
        def bounds(k):
            vals=[toler[m,q,s,w,k] for m in codes]
            count,={int(r['n'])for r in vals}
            return f"{range_pp([float(r['estimate'])for r in vals])} ({count:,})"
        def by(c):
            count,={int(row(m,e,c=c)['n'])for m in codes}
            return f"{range_pp([value(m,e,c=c)for m in codes])} ({count:,})"
        for m in codes:
            same(toler[m,q,s,w,'all']['estimate'],value(m,e))
        rows.append([label,by('all'),bounds('clear_list_item'),bounds('without_rekey_item'),by('no_thai'),by('symmetric')if s=='R_T'else '해당 없음'])
    table(['대조','주 분석','보류 문항 제외','정답 교정 문항 제외','태국어 제외','대칭 중복 제외'],rows)
    put('괄호 안은 언어 방향별 사례 수다. [보류 민감도](../tables/pending_bounds.csv)의 arbitrary_key_min과 arbitrary_key_max는 보류 사례마다 최악 또는 최선의 정답을 가정하는 수치다. 실제 새 정답을 부여한 결과나 표본 신뢰구간으로 해석하지 않는다.\n')
    put('## 6. 재실행에 따른 변동\n')
    table(['모델','사용 판','일반 생성과 답 일치','첫 토큰 일치','구 실행과 일반 생성 일치','전체 미파싱'],gates)
    put('일반 생성은 같은 장비에서 화면과 질문을 처음부터 함께 넣은 대조다. 160개 중 생성 라벨과 첫 토큰이 각각 157개 이상 같아야 한다. p02는 기준에 미달한 p01을 제외하고 질문을 한 번에 하나씩 처리한 결과다. 원래 장비와의 일치율은 별도 표본이다. 전체 미파싱은 합치기 전 논리행이나 검증 대조를 중복해서 세지 않고 모델당 55,372입력에서 집계했다.\n')
    if any(r[1]=='p03' for r in gates):
        put('InternVL2.5-8B의 첫 두 판은 생성 라벨이 각각 152/160, 153/160개 일치해 제외했다. p03은 언어모형 계산을 문항마다 전부 수행하고 같은 화면의 시각 특징만 재사용했다. [중지 기준 및 근거](../../NUMERICS_KO.md)에 같은 표본의 반복 사용과 적용 범위를 기록했다.\n')
    rows=[]
    for m in codes:
        vals=[]
        for e,s,w in [('orcf_dependent','R-O','pair'),('expa','R-T','item'),('follow','R-T','pair')]:
            a=transfer[m,e,'archived','v1','generation',s,w]
            same(float(a['panel'])-float(a['reference']),a['drift_pp'])
            vals.append(f"{ci(a,'drift_pp')} ({int(a['n']):,})")
        rows.append([MODELS[m],*vals])
    table(['새 장비−구 실행','의존형 R−O','개발 R−T','후속 R−T'],rows)
    put('같은 교정 전 입력의 효과를 실행별로 계산해 차이를 냈다. 괄호 안은 양쪽 개별 예측이 모두 있는 방향 수다. 구 후속 R과 T는 서로 다른 과거 실행에서 왔다. [실행 대조](../tables/execution_shift.csv)와 [구 실행 해설](CONTRACTS_KO.md)에서 공통 표본과 가중 방식을 확인한다. 장비·정밀도 계산 순서·배치·접두부 공유가 동시에 달라질 수 있다. 위 차이를 명칭 수정 효과에 더하지 않는다.\n')
    put('원자료는 [검산표](../tables/independent_check.csv)와 모델별 panel_*.csv.gz에 있다. [두 모델 4행 묶음 재실험](FACTORIAL_KO.md)에서만 RT와 TR까지 비교했다. 7모델의 후속 R−T는 그 실험의 RR−TT와 같은 효과를 겨냥하지만 수치를 한 표에 혼합하지 않는다.')
    source='\n'.join(out)+'\n'
    if partial:
        source=source.replace('묶어 Holm 보정했다.', '묶고 일곱 모델이 모두 끝난 뒤 Holm 보정을 적용한다.')
        source=source.replace('correction_contributions.csv','correction_contributions_interim.csv')
        source=source.replace('execution_shift.csv','execution_shift_interim.csv')
        source=source.replace('[검산표](../tables/independent_check.csv)와 ','')
        source=source.replace('7모델의 후속 R−T','추가 패널의 후속 R−T')
    return source
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--available',action='store_true')
    p.add_argument('--write',action='store_true')
    a=p.parse_args()
    assert __debug__
    source=build(a.available)
    if a.write:TARGET.write_text(source,encoding='utf-8')
    else:assert TARGET.read_text(encoding='utf-8')==source
    print('Panel tables checked')
