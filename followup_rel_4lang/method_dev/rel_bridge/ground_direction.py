"""Post-hoc paired Thai diagnostics from the public CPU ledger and Phase B strings."""
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from .estimates import contrasts, linked_effects, subsets

ROOT = Path(__file__).resolve().parents[1] / 'reports'
PHASE = ROOT / 'phase_b' / 'ground.json.gz'
OUT = ROOT / 'rel_bridge'
QW, IV = 'qwen3_vl_8b', 'internvl35_4b'


def compare(ids, masks, matrices):
    with gzip.open(PHASE, 'rt') as f:
        texts = {r['pair_id']: r['texts'] for r in json.load(f)}
    assert len(ids) == len(set(ids)) == len(texts) == 1896 and set(ids) == set(texts)
    items = np.array([k.rsplit('::',2)[0] for k in ids])
    base = subsets([{'id': k} for k in ids])
    exact = np.array([texts[k][1] == texts[k][2] for k in ids])
    target = np.asarray(masks['anchor_only'], dtype=bool)
    th = base['thai_gui']
    assert sum(th & exact & target) == 243
    groups = dict(thai_gui=th, thai_query=base['thai_query'], no_thai=base['no_thai'],
                  thai_anchor=th & target, thai_exact=th & target & exact,
                  thai_different=th & target & ~exact,
                  other_gui_exact=~th & target & exact)
    outcomes = {}
    for m in (QW, IV):
        a = np.array(matrices[m], dtype=int)
        assert a.shape == (1896,6) and np.isin(a, [0,1]).all()
        assert np.array_equal(a[exact,1], a[exact,2])
        effects = linked_effects(a)
        if m == IV:
            changes = effects['R_O'][th]
            assert sum(changes == 1) == sum(changes == -1) == 39
        outcomes[m] = {k: effects[k] for k in ('ground','MCQ','R_O')}
    outcomes['QW_minus_IV'] = {k: d - outcomes[IV][k] for k,d in outcomes[QW].items()}
    summary = {}
    for name,mask in groups.items():
        vals = {m: contrasts(items[mask],{k:d[mask] for k,d in vs.items()}) for m,vs in outcomes.items()}
        counts = {m: np.asarray(v)[mask].sum(0).tolist() for m,v in matrices.items()}
        summary[name] = dict(n=int(mask.sum()),items=len(set(items[mask])),counts=counts,pp=vals)
    # Match differences on item first. All 158 items contribute to both strata.
    strata = {}
    keep = sorted(set(items))
    assert len(keep)==158
    for label, left, right in [('gui_minus_query',th,base['thai_query']), ('gui_minus_neither',th,base['no_thai'])]:
        assert all(np.unique(items[mask],return_counts=True)[1].tolist()==[int(mask.sum())//158]*158
                   for mask in (left,right))
        def itemdiff(v):
            return [v[left & (items==i)].mean()-v[right & (items==i)].mean() for i in keep]
        strata[label] = {m:contrasts(keep,{k:itemdiff(v) for k,v in vs.items()})
                         for m,vs in outcomes.items()}
    return dict(groups=summary,paired_item_interactions=strata,
                order=['O','R','V1','Inline','mcq_O','mcq_V1'],
                phase_b_sha256=hashlib.sha256(PHASE.read_bytes()).hexdigest())


def from_ledger():
    with gzip.open(OUT/'decisions.json.gz','rt') as f:
        raw=json.load(f)
    ids=[]
    scores={m:[] for m in (QW,IV)}
    for key,gold,(w,h),(l,t,r,b),rec in raw['ground']:
        ids.append(key)
        for m in scores:
            xy,mcq=rec[m]
            hit=[int(p is not None and l<=p[0]*w/1000<=r and t<=p[1]*h/1000<=b) for p in xy]
            scores[m].append(hit+[int(a==gold) for a in mcq])
    return compare(ids,raw['ground_masks'],scores)


def fmt(v):
    return f'{v[0]:+.2f} [{v[1]:+.2f}, {v[2]:+.2f}]'


def render(report):
    rows=['# 태국어의 방향과 위치 적중 변화', '',
          '위치 지정 결과를 확인한 뒤 수행한 탐색 분석이다. 두 모델은 같은 158문항과 방향, 이미지, 명칭을 사용했다. Qwen3-VL-8B와 InternVL3.5-4B는 대상 표지 기호와 모델별 이미지 처리 방식이 다르다. 두 실행의 차이에는 이 조건 차이가 포함된다.',
          '', '## 두 모델에서 같은 질문과 화면을 비교한 결과', '',
          '표의 단위는 %p이며 V1−O의 쌍 가중 차이와 문항 군집 95% 구간이다. 오른쪽 열은 같은 쌍에서 두 모델의 변화를 직접 뺀 뒤 문항을 함께 재표집했다. 모든 구간은 10,000회, seed 20261109, 다중 보정 전이다.',
          '', '|범위|문항|쌍|Qwen 위치|InternVL 위치|Qwen−InternVL 위치|Qwen−InternVL 객관식|',
          '|---|---:|---:|---:|---:|---:|---:|']
    labels=['태국어 화면','태국어 질문','양쪽 모두 태국어 제외','태국어 화면, 동일 명칭만 변경',
            '그중 V1과 R 일치','그중 V1과 R 불일치','다른 화면 언어, 동일 명칭만 변경하고 V1과 R 일치']
    for label,g in zip(labels,report['groups'].values(),strict=True):
        v=g['pp']
        rows.append('|'+'|'.join([label,str(g['items']),str(g['n']),fmt(v[QW]['ground']),fmt(v[IV]['ground']),
                                  fmt(v['QW_minus_IV']['ground']),fmt(v['QW_minus_IV']['MCQ'])])+'|')
    rows+=['','태국어 화면 474쌍 중 321쌍에서 두 과제 모두 기준 표현만 바뀌었다. 이 중 243쌍은 위치 지정에 사용된 V1 설명이 병렬 질문의 R 설명과 문자 그대로 같다. 이 부분집합은 편집 결과에 따라 선택됐다. 이 비교에서는 실제 화면 명칭이나 위젯 동일성에 대한 별도 사람 검수를 사용하지 않았다.',
           '','|범위|모델|위치 O|R|V1|객관식 O|객관식 V1|위치 R−O|',
           '|---|---|---:|---:|---:|---:|---:|---:|']
    for k,name in [('thai_gui','태국어 화면 전체'),('thai_exact','기준 표현만 교체, V1과 R 일치')]:
        g=report['groups'][k]
        for m in (QW,IV):
            a,b,c,_,p,q=g['counts'][m]
            rows.append(f"|{name}|{m}|{a}|{b}|{c}|{p}|{q}|{fmt(g['pp'][m]['R_O'])}|")
    rows+=['','## 화면 방향과 질문 방향의 차이', '',
           '각 문항 안에서 태국어 화면 3방향의 효과에서 태국어 질문 3방향의 효과를 뺐다. 158개 문항 모두 양쪽에 포함했다. 비교에 들어가는 언어 조합과 번역 방향이 달라지므로 태국 문자 인식 하나의 영향으로 해석할 수 없다.',
           '', '|비교|위치 V1−O 차이|객관식 V1−O 차이|위치 R−O 차이|','|---|---:|---:|---:|']
    for m,v in report['paired_item_interactions']['gui_minus_query'].items():
        rows.append('|'+m+'|'+'|'.join(fmt(v[k]) for k in ('ground','MCQ','R_O'))+'|')
    rows+=['','태국어 화면에서 InternVL의 R은 원문보다 39쌍을 더 맞히고 다른 39쌍을 놓쳤다. 원문과 순적중 수가 같아도 개별 예측은 달랐다. V1과 R이 일치하는 하위 집합에서도 두 모델의 방향이 달라서, 병렬 표현과의 문자열 불일치만으로 차이를 설명하기 어렵다. 모델의 언어 처리, 시각적 위치 지정, 출력 지시의 차이는 이번 설계에서 분리할 수 없다.',
           '', '[추가 집계](ground_direction.json) · [분석 코드](../../rel_bridge/ground_direction.py)']
    return '\n'.join(rows)+'\n'


def publish(data):
    (OUT/'ground_direction.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    (OUT/'GROUND_DIRECTION_KO.md').write_text(render(data))


if __name__=='__main__':
    if not __debug__:
        raise ValueError('Assertions required')
    data=from_ledger()
    if (OUT/'ground_direction.json').is_file():
        assert data==json.loads((OUT/'ground_direction.json').read_text())
    publish(data)
