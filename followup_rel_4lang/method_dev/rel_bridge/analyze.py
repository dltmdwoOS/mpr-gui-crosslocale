"""Re-score the three studies from raw outputs, including invalid generations."""
import gzip
import json
import re
from collections import Counter

import numpy as np

from .estimates import contrasts, linked_effects, scope_effects, source_effects, subsets, summarize
from .models import WORK, PHASE, IV, QW, ROOT, log, read, save, sha
from .prepare import SCOPE, POINT, FIVE
from .protocol import ORDER, selected, score
from .queue import reassemble, rows_for, pilot_check


def results(model, stage, rows):
    folder=WORK/model/stage
    receipt=read(folder/'complete.json')
    assert receipt['contract']==sha(folder/'contract.json')
    assert receipt['sha256']==sha(folder/'predictions.sqlite')
    assert receipt['n']==len(rows)
    assert read(folder/'contract.json')['input_sha256']==read(WORK/'plan.json')['stage_hashes'][
        'pilot' if stage in ORDER else stage]
    return reassemble(stage,rows,folder)


def pilots():
    out={}
    for stage in ORDER:
        info=pilot_check(results(IV,stage,rows_for(stage)))
        out[stage]=info
        assert info['proceed']==read(WORK/IV/stage/'complete.json')['proceed']
        if info['proceed']:
            break
    return out


def mcq(stage, model, rows, answers):
    names = SCOPE if stage=='scope' else FIVE
    extra={}
    if stage=='factorial':
        extra={v:np.array([x['change']==v for x in rows]) for v in ('same','stem','options','both')}
        no_dup=np.array([not r['duplicates'] for r in rows])
        if not no_dup.all():
            extra['symmetric_exclusion']=no_dup
    else:
        extra['edited_options'] = np.array([x['texts']['options_only']!=x['texts']['original'] for x in rows])
    scores={}
    for j,metric in enumerate(('label','first')):
        labels=[[a[k][metric] for k in names] for a in answers]
        gold=np.array([r['gold'] for r in rows])
        x=(np.array(labels,dtype=object)==gold[:,None]).astype(int)
        if stage=='factorial':
            assert np.all(x[extra['same'],1:]==x[extra['same'],1:2])
            assert not source_effects(x[~extra['both']])['interaction'].any()
            scores[metric]=summarize(rows,names,x,source_effects,extra,equal=True)
        else:
            scores[metric]=summarize(rows,names,x,scope_effects,extra)
        scores[metric]['all']['unparsed']={a:sum(y[i] is None for y in labels) for i,a in enumerate(names)}
        if metric=='label':
            o=x[:,0]
            scores[metric]['all']['vs_original']={a:[int(sum(z>o)),int(sum(z<o))]
                                                  for a,z in zip(names,x.T,strict=True)}
            if stage=='scope':
                unchanged=~extra['edited_options']
                scores['unchanged_option_label_flips']=sum(int(y[1]!=y[3]) for y,t in zip(labels,unchanged) if t)
            if stage=='factorial':
                # An unchanged source location cannot have a nonzero conditional effect.
                assert np.all(x[extra['stem'],1]==x[extra['stem'],2])
                assert np.all(x[extra['options'],1]==x[extra['options'],3])
    return scores


POSITIONS=ROOT/'followup_rel_4lang/results/grounding_protocol_inputs_v3/grounding_pairs.jsonl'


def grounding_groups(ground,dev):
    """Compare the edit at the annotated offset, even if the string occurs twice."""
    assert sha(POSITIONS)=='8a022cec932bc76b63541d11e28e33e03d078dda8a6565ab24b6865434be56e3'
    with POSITIONS.open() as stream:
        marked={p['pair_id']:p['question_O'] for p in map(json.loads,stream) if p['split']=='main'}
    mcq={r['id']:r['texts'] for r in dev}
    kinds=[]
    for r in ground:
        k=r['id']
        a,b=[re.search(r'<ref>(.*?)</ref>',r['texts'][arm])[1] for arm in ('O','V1')]
        left,right=marked[k].split(f'<ref>{a}</ref>')
        old,new=[mcq[k][arm].split(' A: ',1)[0] for arm in SCOPE[:2]]
        assert old==left+a+right
        exact=new==left+b+right
        kinds.append({(True,True):'anchor_only',(False,True):'unchanged',
                      (True,False):'anchor_plus',(False,False):'other_only'}[a!=b,exact])
    assert Counter(kinds)==dict(anchor_only=1397,unchanged=485,anchor_plus=12,other_only=2)
    large=read(ROOT/'followup_rel_4lang/grounding_eval/annotation_audit.json')['main_broad_region_items_gt_0_15']
    return dict(no_large8=np.array([r['id'].rsplit('::',2)[0] not in large for r in ground]),
                anchor_only=np.array(kinds)=='anchor_only',unchanged=np.array(kinds)=='unchanged')


def grounding(model, ground, dev, answers):
    old={r['id']:r for r in dev}
    issue=Counter()
    x=[]
    iou=Counter()
    for row,rec in zip(ground,answers,strict=True):
        r=old[row['id']]
        assert r['sha256']==row['sha256'] and r['gold']==row['gold']
        point=[int(rec[arm]['point_in_gt_box']) for arm in POINT]
        for arm in POINT:
            issue[arm]+=int(not rec[arm]['valid_output'])
            if 'iou' in rec[arm]:
                iou[arm]+=int(rec[arm]['iou']>=.5)
        mcq=[int(r['prior'][model][arm][0]==r['gold']) for arm in SCOPE[:2]]
        x.append(point+mcq)
    x=np.array(x)
    extra=grounding_groups(ground,dev)
    out=summarize(ground,POINT+['mcq_O','mcq_V1'],x,linked_effects,extra)
    out['all'].update(unparsed=dict(issue))
    if iou:
        out['all']['iou_ge_0_5']=dict(iou)
    # Rows and columns are paired before/after correctness states 00,01,10,11.
    for name,mask in {**subsets(ground),**extra}.items():
        mat=np.zeros((4,4),dtype=int)
        for o,_,v,_,a,b in x[mask]:
            mat[2*o+v,2*a+b]+=1
        assert mat.sum()==out[name]['n']
        out[name]['ground_by_mcq_00_01_10_11']=mat.tolist()
        out[name]['both_wrong_at_O']=int(mat[:2,:2].sum())
        out[name]['both_recovered']=int(mat[1,1])
    return out,x


def qwen_ground(ground):
    with gzip.open(PHASE/'ground.json.gz','rt') as f:
        old={r['pair_id']:r for r in json.load(f)}
    records=[]
    for row in ground:
        r=old[row['id']]
        assert row['sha256']==r['image_sha256'] and row['gt_bbox']==r['gt_bbox']
        assert row['texts']==dict(zip(POINT,r['texts'],strict=True))
        records.append({a:score('pilot',t,row) for a,t in zip(POINT,r['raw'],strict=True)})
    return records


def prior_scope(rows):
    return [{a:dict(label=r['prior'][QW][a][0],first=r['prior'][QW][a][1]) for a in SCOPE} for r in rows]


def references(ground,dev):
    q,x=grounding(QW,ground,dev,qwen_ground(ground))
    assert q['all']['correct']==dict(O=1385,R=1800,V1=1603,Inline=1595,mcq_O=1334,mcq_V1=1391)
    assert np.allclose(q['all']['pp']['gap'],[8.4915612,5.7489451,11.340981])
    opts=mcq('scope',QW,dev,prior_scope(dev))
    assert list(opts['label']['all']['correct'].values())==[3452,3546,3418,3566]
    return q,x,opts


def collect():
    plan=read(WORK/'plan.json')
    out=dict(plan_sha256=sha(WORK/'plan.json'),position_sha256=sha(POSITIONS),pilot=pilots(),protocol=selected(),
             factorial={},ground={},scope={},input_audit=plan['factorial'])
    dev,ground,factorial=map(rows_for,('scope','ground','factorial'))
    q,base,opts=references(ground,dev)
    out['ground'][QW]=q
    out['scope'][QW]=opts
    if selected():
        a=results(IV,'ground',ground)
        assert read(WORK/IV/'ground/contract.json')['coordinate_rule']==selected()
        g,iv=grounding(IV,ground,dev,a)
        out['ground'][IV]=g
        delta={k:v-linked_effects(base)[k] for k,v in linked_effects(iv).items()}
        out['ground_model_difference_IV_minus_QW']=contrasts([r['id'].rsplit('::',2)[0] for r in ground],delta)
        assert g['all']['correct']['mcq_V1']-g['all']['correct']['mcq_O']==41
    out['scope'][IV]=mcq('scope',IV,dev,results(IV,'scope',dev))
    for model in (QW,IV):
        out['factorial'][model]=mcq('factorial',model,factorial,results(model,'factorial',factorial))
    out['inferences']=sum(read(p)['fresh_plan'] for m in (IV,QW) for p in (WORK/m).glob('*/complete.json'))
    assert out['inferences']==plan['total']+48*(len(out['pilot'])-1)-(0 if selected() else plan['jobs']['ground'])
    return out


def format_ci(vals):
    return f'{vals[0]:+.2f} [{vals[1]:+.2f}, {vals[2]:+.2f}]'


def report(out):
    section={'all':'전체','thai_gui':'태국어 화면','thai_query':'태국어 질문','no_thai':'태국어 양쪽 제외',
             'no_large8':'넓은 상자 8문항 제외','anchor_only':'동일 명칭만 변경','unchanged':'두 과제 모두 유지'}
    lines=['# 위치 지정과 참조명 출처 실험 결과','',
           f"두 모델의 신규 추론 {out['inferences']:,}행에 파일럿을 포함했다. 생성 답안을 채점했고 파싱 실패를 오답으로 포함했다. 구간은 문항별로 10,000회 재표집한 95% 구간이며 단위는 %p다. 모든 비교는 탐색적이며 다중 보정 전이다. 표는 기본적으로 쌍에 같은 가중치를 준다.",
           '', '## 위치 적중과 객관식 정답률 변화', '',
           f"InternVL의 파일럿 형식은 `{out['protocol']}`로 결정됐다. 모델별로 같은 1,896쌍의 V1−O를 비교한다. 위치는 짧은 설명을 사용하고 객관식은 본문과 보기를 사용한다. 두 효과의 차이가 인과적 매개를 입증하지 않는다. 모델별 참조 표시 기호가 다르다.",'',
           '|모델|O|R|V1|Inline|R−O|Inline−V1|좌표 파싱 실패 합계|',
           '|---|---:|---:|---:|---:|---:|---:|---:|']
    for m,records in out['ground'].items():
        v=records['all']
        cols=[m]+[str(v['correct'][k]) for k in POINT]+[format_ci(v['pp'][k]) for k in ('R_O','Inline_V1')]
        lines.append('|'+'|'.join(cols+[str(sum(v['unparsed'].values()))])+'|')
    lines+=['','표의 화살표 양쪽은 적중 수 또는 정답 수다. 언어별 구분과 함께 넓은 정답 영역을 제외한 결과, 두 과제에서 표시한 명칭만 같은 방식으로 바뀐 결과를 제시한다. 두 과제 모두 유지한 쌍은 입력이 같을 때의 변동 점검용이다.','',
           '|모델|범위|쌍|위치 O → V1|위치 변화|객관식 O → V1|객관식 변화|위치 변화 − 객관식 변화|',
           '|---|---|---:|---:|---:|---:|---:|---:|']
    for m,records in out['ground'].items():
        for name,v in records.items():
            c=v['correct']
            t=v['pp']
            lines.append(f"|{m}|{section[name]}|{v['n']}|{c['O']} → {c['V1']}|{format_ci(t['ground'])}|{c['mcq_O']} → {c['mcq_V1']}|{format_ci(t['MCQ'])}|{format_ci(t['gap'])}|")
    lines+=['','위치 지정이 오답에서 정답으로 바뀐 쌍에서 객관식도 어떻게 변했는지 나눴다. 원래 객관식을 맞힌 쌍에서는 추가 회복이 불가능하다. 이 표의 분모는 개입 후 결과로 선택됐으므로 기술통계로만 읽는다.','',
            '|모델|위치 회복|객관식 오답 유지|객관식 회복|객관식 하락|객관식 정답 유지|',
            '|---|---:|---:|---:|---:|---:|']
    for m,records in out['ground'].items():
        row=records['all']['ground_by_mcq_00_01_10_11'][1]
        lines.append('|'+'|'.join([m,str(sum(row)),*map(str,row)])+'|')
    lines+=['','## 후속 의존형 명칭 출처 비교','','143문항 4,174쌍이다. 앞 글자는 본문, 뒤 글자는 보기다. R은 병렬 질문의 명칭, T는 기존 Gemma 명칭 번역이다. O는 원문이다. 본문과 보기 효과의 합은 RR−TT와 같다. 각 조건의 수는 정답 수다.','',
            '|모델|O|RR|RT|TR|TT|RR−TT|본문|보기|본문−보기|상호작용|',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for m,a in out['factorial'].items():
        v=a['label']['all']
        cols=[m]+[str(v['correct'][k]) for k in FIVE]+[format_ci(v['pp'][k]) for k in ('RR_TT','stem','options','stem_minus_options','interaction')]
        lines.append('|'+'|'.join(cols)+'|')
    lines+=['','문항마다 가용한 방향 수가 다르므로 문항 균등값도 계산했다. 두 위치가 동시에 달라지는 1,367쌍 외에는 입력 구성상 상호작용이 0이다. 마지막 열은 이 1,367쌍에서 따로 계산했다.','',
            '|모델|RR−O|TT−O|문항 균등 RR−TT|양쪽 변경 시 상호작용|',
            '|---|---:|---:|---:|---:|']
    for m,a in out['factorial'].items():
        v=a['label']['all']
        vals=[v['pp']['RR_O'],v['pp']['TT_O'],v['equal_item_pp']['RR_TT'],a['label']['both']['pp']['interaction']]
        lines.append('|'+'|'.join([m,*map(format_ci,vals)])+'|')
    lines+=['','## 개발 집합 자동 편집 범위','','158문항 4,740쌍이다. Qwen은 기존 예측이고 InternVL은 기존 원문과 V1에 두 조건을 연결했다.','',
            '|모델|원문|V1|보기만|본문과 보기|본문과 보기 − V1|상호작용|','|---|---:|---:|---:|---:|---:|---:|']
    for m,a in out['scope'].items():
        v=a['label']['all']
        cols=[m]+[str(v['correct'][k]) for k in SCOPE]+[format_ci(v['pp'][k]) for k in ('both_V1','interaction')]
        lines.append('|'+'|'.join(cols)+'|')
    lines+=['','원문·V1·보기만·본문과 보기의 상호작용은 양쪽 편집의 효과에서 두 단독 효과를 각각 뺀 값이다. 효과가 작고 구간이 넓을 때 두 방식의 동등성까지 주장할 수 없다.','',
            '[실험 설계와 제약](README_KO.md) · [세부 대비와 첫 토큰 채점](summary.json) · [예측별 판정](decisions.json.gz) · [입력 및 실행 계약](provenance.json)']
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    if not __debug__:
        raise ValueError('Assertions required')
    data=collect()
    (WORK/'RESULTS_KO.md').write_text(report(data))
    save(WORK/'summary.json',data)
    from .archive_results import export
    from .verify_archive import verify
    export(data)
    verify(PHASE.parent/'rel_bridge')
    log('validated',data['inferences'],'inferences across all stages')
