"""Derive the manuscript's language-adjusted diagnostic table without pooling the two InternVL2.5 runs."""
import argparse
from paper_panel import MODELS, read, keyed, same, ci, pp, TARGET, D
DEST=TARGET.parent/'DIAGNOSIS_KO.md'
DIAG={'qwen':'Qwen2.5-VL-7B 초기','internvl':'InternVL2.5-8B 초기',**MODELS}
del DIAG['internvl35_8b']
DIAG['internvl25_8b']+=' 후속'
def build(available):
    rows=list(read('glmm.csv'))
    vals=keyed(rows,'analysis sample model contrast')
    jobs={(r['model'],r['analysis'],r['sample']) for r in rows}
    assert set(r['model']for r in rows)==set(DIAG)
    assert len(jobs)==94 or available
    controls=list(read('control_glmm.csv'))
    fits={(r['experiment'],r['archive'],r['version'])for r in controls}
    assert len(fits)==50 or available
    text=[]
    put=text.append
    def table(cols,items):
        put('| '+' | '.join(cols)+' |')
        put('|---|'+'---:|'*(len(cols)-1))
        for row in items:
            assert len(row)==len(cols)
            put('| '+' | '.join(row)+' |')
        put('')
    def cell(m,k='DID',s='v2',t='REL_GLMM'):
        return vals[t,s,m,k]
    def point(*args):return pp(cell(*args)['estimate'])
    put('# 원문에서 언어가 일치할 때의 이득\n')
    put(f"6언어 진단 {len(jobs)}/94회, 4언어 통제 모형 {len(fits)}/50회의 적합 결과를 반영했다. 비어 있는 칸은 결과 미확정이다. 단위는 별도 표시가 없는 한 %p다. 원문을 풀이한 답안에 같은 판정 기준을 적용했다. 통제 실험에서 바뀐 명칭이나 자동 편집 입력을 원문 응답에 섞지 않았다.\n")
    put('## 표본과 추정 대상\n')
    put('같은 문항을 여섯 질문 언어와 여섯 GUI 언어로 교차했다. 전체 2,195문항 79,020방향에서 원래 REL 366문항 13,176방향을 검수했고, 다른 다섯 차원은 원문 점수와 분모를 유지했다. 검수판 전체는 2,183문항 77,578방향, REL은 354문항 11,734방향이다. 원자료에 문제가 있는 방향을 제외하면서 일부 문항의 36칸 중 빈칸이 생겼다. 교정한 표본을 완전교차 원자료와 같은 분모로 기술해서는 안 된다.\n')
    put('초기 2회와 후속 6회의 합계다. InternVL2.5-8B를 두 번 실행했다. InternVL3.5-8B의 전체 원문 격자는 개별 예측이 부족해 이 표에서 빠졌다. 같은 이름의 7모델 명칭 통제 실험과 구성이 다르다. 문항별 랜덤 절편을 포함한 이항 로짓 혼합모형을 썼다. 일치 이득은 질문·화면 언어 등을 고정하고 일치 지표만 바꾼 두 모형 예측의 평균 확률 차이다. 따라서 모형에 의존하며, 실제로 같은 두 언어를 고정한 채 일치 여부를 바꾼 대조는 관측할 수 없다. 대괄호는 95% 구간이다. 랜덤 절편 표준편차를 적합값에 고정하고 고정효과 계수의 정규 근사에서 2,000회 추출했다. seed는 42다.\n')
    put('## 1. REL 내부에서 화면 글자 의존성에 따른 차이\n')
    put('원래 정한 의존형 및 비의존형을 유지하고 두 집단에 대한 질문 언어, 화면 언어 및 일치의 상호작용을 허용했다. 마지막 열은 일치와 의존성의 상호작용을 빼고 다시 적합한 모형과의 우도비 검정이다. 개별 p는 로그 오즈 척도, 집단 차이는 확률 척도다. p에는 여러 실행 간 보정을 하지 않았다.\n')
    blocks=[]
    for m in DIAG:
        r=cell(m)
        p=float(r['LRT_matched_by_dependency'])
        same(float(cell(m,'dependent')['estimate'])-float(cell(m,'independent')['estimate']),r['estimate'])
        blocks.append([DIAG[m],ci(cell(m,'dependent')),ci(cell(m,'independent')),ci(r),'<0.001'if p<.001 else f'{p:.3f}'])
    table(['실행','의존형','비의존형','의존−비의존','p'],blocks)
    put('### 분모를 바꾼 영향과 정답을 바꾼 영향\n')
    put('공통 문항·방향은 기존 정답으로 채점한다. 그다음 같은 표본에 교정 정답을 사용한다. 마지막 두 열은 각각 완전한 36칸이 남은 286문항 10,296방향, 화면 판정을 보류한 방향을 제외한 286문항 9,123방향이다. 문항 수가 같아도 두 집합은 서로 다를 수 있다.\n')
    table(['실행','기존','공통·기존 답','교정 후','36칸 유지','보류 방향 제외'],
          [[DIAG[m],*[point(m,'DID',s)for s in ('v1','common_v1','v2','complete_grid','no_pending')]]for m in DIAG])
    put('초기 두 실행의 GEE는 이번에 추가한 민감도 분석이다. 같은 문항 안의 교환가능 상관을 가정하고 강건 표준오차와 델타 방법으로 구간을 계산했다. 검수 후 집단 간 차이는 '+', '.join(DIAG[m]+' '+ci(cell(m,'DID','v2','new_GEE'))for m in ('qwen','internvl'))+'이다. 과거 GEE 원자료를 복원했다는 의미는 없다.\n')
    put('## 2. 전체와 여섯 과제의 일치 이득\n')
    put('전체 열은 차원과 두 언어의 효과를 통제한다. 여섯 과제별 결과는 차원에 따라 언어 효과와 일치 효과가 달라질 수 있는 별도 모형으로 적합했다. 과제별 최대 점추정치만으로 차이 자체의 유의성을 판정하지 않는다.\n')
    report=[]
    for m in DIAG:
        a=[DIAG[m],ci(cell(m,'overall','v2','RQ1'))]
        for k in ('WF','WI','AU','AP','AEL','REL'):
            r=vals.get(('RQ2','v2',m,k))
            a.append((ci(r)if k=='REL'else pp(r['estimate']))if r else '—')
        report.append(a)
    table(['실행','전체','WF','WI','AU','AP','AEL','REL'],report)
    warnings={tuple(r[k]for k in ('model','sample','analysis'))for r in rows if r['messages']or r['singular']=='TRUE'}
    drift=max(abs(float(r['refit_minus_prior_pp'])) for r in rows if r['refit_minus_prior_pp'])
    put(f'기존 발표값과 연결한 원문 진단의 적합값 중 최대 절대차는 {drift:.6f}%p다. 수렴 메시지 또는 특이 적합 표시가 있는 진단 모형은 {len(warnings)}개다. [진단 추정값](../tables/glmm.csv)에 과제별 구간과 모형 진단을 포함했다.\n')
    put('## 3. 4언어 통제 실험의 별도 모형\n')
    put('기존의 10개 자료 구성은 초기 O/R/C/F 2개, 개발 본문·보기 분리 2개, O/T/R 6개다. 원래 보관 실행과 이번 장비의 입력 교정 전·공통 표본 두 판·교정 후를 분리해 최대 50개 모형을 적합했다. 다음 표에는 교정 후만 표시한다. 의존형 R−O는 의존 집단에 한정한 대조다. 본문 또는 보기 계수는 다른 쪽이 원문일 때의 조건부 효과다. R−T는 개발 명칭 대조다. 각 행은 오즈비와 Wald 95% 구간이며 위의 %p와 구별한다.\n')
    lines=[]
    selected={'rel':{'dependent_R_minus_O':'의존 R−O'},'stem':{'stem_gui':'본문','opts_gui':'보기'},'expa':{'R_vs_T':'R−T'}}
    for r in controls:
        e=r['experiment'];a=r['archive']
        if r['version']!='v2' or r['name']not in selected[e]:continue
        title={**DIAG,**MODELS,'qwen':'Qwen2.5-VL-7B','internvl':'InternVL2.5-8B','qwen3':'Qwen3-VL-8B','internvl35':'InternVL3.5-8B'}[a]
        lines.append([title,selected[e][r['name']],f"{int(r['n_pairs']):,}",f"{float(r['OR']):.2f} [{float(r['lo']):.2f}, {float(r['hi']):.2f}]"])
    if lines:
        table(['모델','대조','전체 적합 쌍','조건부 오즈비'],lines)
        if any(r['version']=='v2'and r['experiment']=='rel' for r in controls):
            assert {int(r['n_pairs']) for r in controls if r['version']=='v2' and r['experiment']=='rel'}=={3828}
            put('초기 4언어 O/R/C/F 모형은 의존 3,148쌍과 비의존 680쌍을 합쳐 3,828쌍으로 적합했다. '
                '의존 R−O는 이 모형에서 텍스트 의존형에 해당하는 계수들을 결합했다. '
                '모형의 오즈비는 무작위 효과를 조건으로 한다. 정확도가 해당 배수로 오르거나 전체 문항에서 같은 배수로 오즈가 증가한다는 뜻으로 읽을 수 없다.\n')
    else:put('현재는 원래 4언어 모형의 검산까지 완료했다.\n')
    flagged=sorted({(r['experiment'],r['archive'],r['version'])for r in controls if r['full_fit_flag']!='ok'})
    if flagged:
        put('**수렴·식별 경고**가 있는 통제 모형은 '+', '.join('/'.join(f)for f in flagged)+'이다. '
            '원래 계수와 구간은 재현 자료로만 보존한다. 해당 모형의 Wald 구간과 p값을 논문의 근거로 쓰지 않는다. '
            '문항별로 재표집한 정답률 차이의 계산은 이 적합을 사용하지 않는다.\n')
    if (D/'stem_optimizer.csv').exists():
        sens=list(read('stem_optimizer.csv'))
        assert len(sens)==30 and len({(r['archive'],r['version'])for r in sens})==10
        put('### 수렴 경고가 있던 본문·보기 모형의 별도 점검\n')
        put('InternVL3.5-8B의 교정 전 입력을 새 기기에서 다시 푼 판(paired_v1)에서 경고가 발생했다. '
            '결과를 확인한 뒤 두 모델의 다섯 판 전체를 동일한 식과 동일한 입력으로 다시 적합했다. '
            'bobyqa에서 nloptwrap으로 최적화 방식과 해당 수치 설정만 변경했다. '
            '아래 표는 처음 경고가 있었던 판의 보조 적합이다. 원래 판을 덮어쓰거나 주 분석으로 승격하지 않았다.\n')
        review=[r for r in sens if r['original_flag']=='review']
        assert len(review)==3 and all(r['archive']=='internvl35' and r['version']=='paired_v1'for r in review)
        table(['항','기존 로그 오즈비','보조 로그 오즈비','보조 오즈비와 95% 구간','보조 진단'],[
            [r['term'],f"{float(r['original_logOR']):.4f}",f"{float(r['logOR']):.4f}",
             f"{float(r['OR']):.2f} [{float(r['lo']):.2f}, {float(r['hi']):.2f}]" if r['flag']=='ok' else '사용 보류',
             r['flag']] for r in review])
        marked={(r['archive'],r['version'])for r in sens if r['flag']!='ok'}
        full={(r['archive'],r['version'])for r in sens if 'm_full ' in r['model_notes']}
        assert full=={('internvl35','paired_v1')} and all(r['model_notes'] for r in sens if r['flag']!='ok')
        stable=max(abs(float(r['delta']))for r in sens if r['original_flag']=='ok')
        put(f"[열 개 모형 대조](../tables/stem_optimizer.csv)에서 경고가 난 보조 적합은 {len(marked)}개다. "
            f"전체 모형의 수렴 경고가 반복된 것은 위 한 판이다. 나머지 {len(marked-full)}개는 "
            "우도비 검정용 축소 모형에서만 경고가 발생했다. 이들 보조 적합의 우도비 검정을 근거로 삼지 않았다. "
            f"원래 전체 모형에 경고가 없던 9개 판의 로그 오즈비 변화는 절댓값 최대 {stable:.6f}이었다.\n")
    else:assert available
    put('[통제 모형의 추정값](../tables/control_glmm.csv)에는 명세와 적합 상태, 가능한 경우 원래 모형과의 차이를 남겼다. [재현 방법](REPLAY.md)의 마지막 절에서 지정한 한 모형씩 다시 적합할 수 있다. [원자료 위치와 검증 해시](../resume/fits/index.json)의 모형별 입력 해시도 함께 확인한다.')
    return '\n'.join(text)+'\n'
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--available',action='store_true')
    ap.add_argument('--write',action='store_true')
    cfg=ap.parse_args()
    assert __debug__
    report=build(cfg.available)
    if cfg.write:DEST.write_text(report,encoding='utf-8')
    else:assert DEST.read_text(encoding='utf-8')==report
    print('Checked model tables')
