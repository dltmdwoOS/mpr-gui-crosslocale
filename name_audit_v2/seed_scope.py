"""Partition the observed corrections by the original audit invitation. No new inference.

Split the *keys* into four groups, but attribute each patch to exactly one semantic item.
A contribution keeps the full common denominator and the original answer. This is not a
simulation of a partial repair (which could change batching, routing or translation calls).
"""
import argparse
import csv
import io
import json
from collections import Counter
import numpy as np

from decompose import FINAL, cohorts, csvread, original
from stress import D, MODELS, P, item, read, summarize, tag

SOURCE = ('seed100', 'extra212', 'other_direction', 'other_item')
TARGETS = {'rel_D': ('R_O',), 'rel_I': ('R_O',), 'expa': ('R_T',),
           'follow': ('R_T',), 'stem': ('Rstem_O','Ropts_O')}
BRIDGE = 'source_B200_24'


def partition():
    with (FINAL / 'audit.jsonl').open(encoding='utf-8') as stream:
        ledger = {row['pair_id']: row for row in map(json.loads, stream)}
    assert len(ledger) == 13176
    assert Counter(r['status_v2'] for r in ledger.values())['open_included']==2068
    assert all(row['category'] == ledger[row['id']]['category'] for row in read(P/'inclusion.jsonl.gz'))
    initial, extra = [{item(k) for k, v in ledger.items() if v['category'] == label}
                      for label in SOURCE[:2]]
    all_items = set(map(item, ledger))
    known = initial | extra
    assert (len(initial), len(extra), len(known), len(all_items)) == (13, 24, 27, 366)
    assignment = {}
    for k, v in ledger.items():
        val = v['category']
        assert val in ('seed100', 'extra212', 'outside')
        if val == 'outside':
            val = 'other_direction' if item(k) in known else 'other_item'
        assignment[k] = val
    assert tuple(Counter(assignment.values())[g] for g in SOURCE) == (100, 212, 660, 12204)
    changes = []
    for g in SOURCE:
        group = [r for k, r in ledger.items() if assignment[k] == g]
        changes.append(dict(origin=g, keys=len(group),
                            off_diagonal=sum(r['pair_id'].rsplit('::', 2)[1] !=
                                             r['pair_id'].rsplit('::', 2)[2] for r in group),
                            eligible_v1=sum(r['status_v1'] == 'eligible' for r in group),
                            common=sum(r['status_v2'] in ('retained','open_included') for r in group),
                            **{a: sum(a in r['changes'] for r in group) for a in 'RCT'},
                            any_change=sum(bool(r['changes']) for r in group)))
    assert [sum(g[col] for g in changes) for col in ('eligible_v1','common','R','C','T','any_change')] == [
        10714, 9566, 938, 938, 622, 947]
    edits = [r for r in csvread(FINAL/'role_index.csv.gz') if r['patch_line']]
    assert sorted(int(r['patch_line']) for r in edits) == list(range(1, 214))
    for r, patch in zip(sorted(edits, key=lambda x: int(x['patch_line'])),
                        map(json.loads, (FINAL/'patches.jsonl').read_text(encoding='utf-8').splitlines()), strict=True):
        assert all(r[f] == patch[f] for f in ('parallel_id','locale','field'))
    patches = []
    for g, members in [('first_13', initial), ('added_14', extra-initial), ('other_339', all_items-known)]:
        corrected = [r for r in edits if r['parallel_id'] in members]
        kinds = Counter(r['action'] for r in corrected)
        assert set(kinds) <= {'roles', 'boundary', 'unquoted'}
        patches.append(dict(origin=g, items=len(members), corrected=len({r['parallel_id'] for r in corrected}),
                            roles=kinds['roles'], boundary=kinds['boundary'], unquoted=kinds['unquoted'],
                            patches=len(corrected)))
    assert sum(r['patches'] for r in patches) == 213
    assert sum(r['corrected'] for r in patches) == 53
    return assignment, changes, patches


def compute(m, test, stat, keys, arm, prev, curr, gold, origin, ref):
    equal = test in ('expa','stem')
    weight = 'item' if equal else 'pair'
    before, after = [((a == gold).astype(int) @ arm) for a in (prev, curr)]
    delta = after - before
    assert all(x is None or x in ('A','B','C','D') for x in np.concatenate([prev,curr]).flat)
    assert arm.count(1)==arm.count(-1)==1 and sum(map(abs,arm))==2
    changed = (curr == gold).astype(int) - (prev == gold).astype(int)
    left, right = changed[:,arm.index(1)], changed[:,arm.index(-1)]
    assert np.array_equal(delta, left-right)
    baseline = ref[test, stat, weight]
    assert tag(keys) == baseline['keyset'] and len(keys) == int(baseline['n'])
    estimate, boot, n = summarize(keys, delta, equal)
    assert abs(estimate - float(baseline['estimate'])) < 1.1e-6
    assert n == int(baseline['items'])
    group = np.array([origin[k] for k in keys])
    draws = np.zeros_like(boot)
    check = 0
    for g in SOURCE:
        mask = group == g
        selected = [k for k, keep in zip(keys, mask, strict=True) if keep]
        change = delta * mask
        pp, dist, count = summarize(keys, change, equal)
        check += pp
        draws += dist
        lo, hi = np.quantile(dist, [.025, .975])
        assert count == n
        yield dict(model=m, experiment=test, statistic=stat, weighting=weight,
                   seed=20261113 if equal else 20261109, common=len(keys), common_items=n,
                   keyset=baseline['keyset'], origin=g, members=len(selected),
                   items=len(set(map(item, selected))), part_keys=tag(selected),
                   increased=int((change > 0).sum()), decreased=int((change < 0).sum()),
                   left_net_correct=int(left[mask].sum()), right_net_correct=int(right[mask].sum()),
                   delta_sum=int(change.sum()), contribution_pp=round(pp, 7),
                   lo=round(float(lo), 7), hi=round(float(hi), 7), total_pp=round(estimate, 7))
    assert np.allclose(boot, draws, rtol=0, atol=1e-8) and abs(check-estimate) < 1e-8


def results(available):
    origin, changes, patches = partition()
    designs = list(cohorts())
    out = []
    for m in MODELS:
        if m in (MODELS[0], MODELS[3]):
            ref = original(D/('bridge24_'+m+'.csv.gz'), 'correct_names')
            rec = {r['id']: r['v'] for r in read(P/(m+'_bridge24.jsonl.gz'))}
            _, keys, _, _, gold, _, _, _ = next(t for t in designs if t[0]=='follow')
            prev, curr = [np.array([rec[k][version][0] for k in keys], dtype=object)
                          for version in ('linux','post')]
            out.extend(compute(m, BRIDGE, 'RR_TT', keys, [0,1,0,0,-1],
                               prev, curr, gold, origin, ref))
        f = D/('panel_'+m+'.csv.gz')
        if available and not f.is_file():
            continue
        ref = original(f, 'controlled_input')
        aa = []
        for i, letter, *_ in read(P/(m+'_panel.jsonl.gz')):
            assert i == len(aa)
            aa.append(letter)
        arr = np.array(aa, dtype=object)
        for test, keys, idx1, idx2, gold, coeff, _, _ in designs:
            for stat in TARGETS[test]:
                out.extend(compute(m, test, stat, keys, coeff[stat],
                                   arr[idx1], arr[idx2], gold, origin, ref))
    if not available:
        assert len(out)==4*(6*7+2)
    return changes, patches, out


def report(changes, patches, out):
    labels = ('첫 100방향', '추가 212방향', '같은 27문항의 나머지 방향', '나머지 339문항')
    by_items = ('최초 13문항', '추가로 등장한 14문항', '나머지 339문항')
    def table(data, names, cols):
        return '\n'.join('| '+name+' | '+' | '.join(f"{r[k]:,}" for k in cols.split())+' |'
                         for name, r in zip(names, data, strict=True))
    def fmt(x):
        return ('0.000' if x==0 else f'{x:+.3f}').replace('-', '−')
    def row(r):
        return (f"| {labels[SOURCE.index(r['origin'])]} | {r['members']:,} | {r['left_net_correct']:+d} | "
                f"{r['right_net_correct']:+d} | {r['delta_sum']:+d} | {fmt(r['contribution_pp'])} "
                f"[{fmt(r['lo'])}, {fmt(r['hi'])}] |").replace('+0 |','0 |').replace('| -','| −')
    def details(m):
        rows = [r for r in out if r['model']==m and r['experiment']==BRIDGE]
        assert tuple(r['origin'] for r in rows) == SOURCE
        a, b, n = (sum(r[k] for r in rows) for k in ['left_net_correct','right_net_correct','members'])
        assert n == rows[0]['common'] and abs(100*(a-b)/n - rows[0]['total_pp']) < 1e-6
        return ('| 구분 | 포함 방향 | RR 정답 수 변화 | TT 정답 수 변화 | 두 변화의 차이 | 전체 차이에 기여한 %p [95% 구간] |\n'
                '|---|---:|---:|---:|---:|---:|\n'+'\n'.join(map(row, rows))+
                f"\n| 합계 | {n:,} | {a:+d} | {b:+d} | {a-b:+d} | {fmt(rows[0]['total_pp'])} |")
    assert [p['roles'] for p in patches] == [29,8,0]
    assert patches[2]['corrected']==33 and patches[2]['patches']==159
    for m in (MODELS[0],MODELS[3]):
        bridge_rows = [t for t in out if t['experiment']==BRIDGE and t['model']==m]
        assert [t['members'] for t in bridge_rows] == [84,68,246,3147]
        assert all(t['common_items']==132 for t in bridge_rows)
    assert [(t['left_net_correct'],t['right_net_correct']) for t in out if t['experiment']==BRIDGE
            and t['origin']=='seed100' and t['model']==MODELS[0]]==[(29,-1)]
    assert changes[2]['R']+changes[3]['R']==722
    return f"""# 최초 후보가 가리킨 오류와 전수 확인으로 추가된 오류

**기존에 제보되지 않은 339문항 중 33문항에서 명칭 159개를 고쳤다.** 이 159개는 경계와 비인용 이름 문제다. 확인된 의미역 재연결 37개는 모두 두 목록에 등장한 문항 안에 있었다. 기존 후보는 특정 문제를 찾도록 골랐으며, 새 감사 역시 사람의 독립 판정과 대조되지 않았다. 따라서 후보 목록의 오류 탐지 재현율을 추정할 수 없다.

## 1. 명칭과 언어 방향을 따로 세면

한 문항이 첫 목록과 추가 목록에 모두 있으면 명칭 수는 첫 목록에만 넣었다. 추가 212방향에 등장한 24문항 중 10문항은 첫 목록과 겹친다. [문항별 분류 집계](../tables/candidate_items.csv)에서 행을 합하면 수정된 53문항과 명칭 213개가 된다.

| 최초 등장 | 수정 문항 | 의미역 | 경계 | 비인용 누락 | 명칭 수정 합계 |
|---|---:|---:|---:|---:|---:|
{table(patches,by_items,'corrected roles boundary unquoted patches')}

같은 문항이라도 각 언어 방향은 해당 목록에만 넣었다. R이 바뀐 938방향 중 목록 밖 722방향에는 목록에 등장한 문항의 다른 방향 {changes[2]['R']}개와 미등장 문항의 {changes[3]['R']}개가 포함된다. [방향별 분류 집계](../tables/candidate_keys.csv)의 모집단은 언어가 일치하거나 조립되지 않은 경우까지 합한 13,176방향이다. R·C·T의 변경 수는 실제로 존재한 입력에서 세며 서로 겹칠 수 있다. 마지막 두 열은 6언어 O/R/C/F의 분석 분모다.

| 방향 출처 | 이론 방향 | R 변경 | C 변경 | T 변경 | 기존 적격 | 교정 후 적격 |
|---|---:|---:|---:|---:|---:|---:|
{table(changes,labels,'keys R C T eligible_v1 common')}

## 2. 후속 5조건에서 명칭 교정으로 생긴 차이

[두 모델의 실제 실험](FACTORIAL_KO.md)에서 132문항 3,545방향을 비교했다. 교정 전후에 장비·배치 위치·번역 설정과 기존 정답을 동일하게 유지했다. 본문·보기 모두 병렬 명칭인 RR과 양쪽 모두 번역 명칭인 TT에서 교정 뒤 정답 수가 얼마나 변했는지 보았다. 예를 들어 첫 100방향 중 84방향이 들어간 Qwen 실험에서는 RR 정답이 29개 늘고 TT 정답이 1개 줄었다. 이 부분이 전체의 RR−TT 변화를 30/3,545만큼 설명한다.

### Qwen3-VL-8B

{details(MODELS[0])}

### InternVL3.5-4B

{details(MODELS[3])}

교정 후 RR−TT의 증가분은 두 목록에서 주로 나왔다. 미등장 문항에서도 수정 건수는 컸지만 두 조건의 정답 수 차이가 커졌다는 근거는 없었다. 이 결과로 명칭 범위 교정이 불필요하다고 판단할 수는 없다. 입력이 어떤 표현을 지칭하는지 보존한 것과 풀이 모델이 해당 표현으로 정답을 고른 것은 별개다.

## 3. 해석과 검산

- 이 표는 이미 일부 결과를 본 뒤 수행한 사후 분해다. 각 행의 %p는 해당 부분의 기여분을 전체 공통 분모로 나눈 값이다. 한 행에서 RR과 TT가 서로 반대로 바뀔 수 있어 두 변화의 차이를 회복 문항 수로 읽을 수 없다. 해당 부분만 따로 수정한 가상의 실행으로 해석하지 않는다. 같은 문항의 여러 방향이 서로 다른 행에 걸칠 수 있어 행별 구간을 합치지 않는다.
- [모델·실험별 분해표](../tables/candidate_contributions.csv)에는 후속 5조건과 별도 7모델 대조를 구분해 기록했다. 공통 분모를 고정하고 다른 행의 기여를 0으로 두어 문항 단위로 10,000회 재표집했다. 각 재표집에서 네 행의 합은 전체 명칭 교정 효과와 같다. 쌍 가중은 seed 20261109, 문항 균등은 20261113이다. 개발 O/T/R과 본문·보기의 %p는 문항 균등 가중이라 정답 수를 방향 수로 나눈 값과 다를 수 있다.
- 새 표본으로 옮기면서 생긴 전체 변화는 [표본 분해](sample_decomposition.csv)에 따로 제시했다. 원본 번역을 다른 기기에서 재생하면서 난 차이와 정답표 교정분도 명칭 교정 기여량에서 제외했다.
"""


def main():
    p=argparse.ArgumentParser()
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true')
    mode.add_argument('--available', action='store_true', help='inspect completed jobs without writing')
    opt=p.parse_args()
    assert __debug__
    parts=results(opt.available)
    for name, data in zip(('candidate_keys','candidate_items','candidate_contributions'),
                          parts, strict=True):
        buf=io.StringIO()
        w=csv.DictWriter(buf, fieldnames=list(data[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(data)
        f=D/(name+'.csv')
        if opt.available:
            if name!='candidate_contributions':
                print(buf.getvalue().rstrip())
            else:
                for row in data:
                    if row['experiment']==BRIDGE:
                        print(*(row[k] for k in ('model','origin','members','left_net_correct','right_net_correct','delta_sum','contribution_pp','lo','hi')))
        elif opt.write:
            f.write_text(buf.getvalue(),encoding='utf-8')
        else:
            assert f.read_text(encoding='utf-8')==buf.getvalue(), name
        print(name,len(data))
    md = report(*parts)
    path = FINAL/'CANDIDATES_KO.md'
    if opt.write:
        path.write_text(md, encoding='utf-8')
    elif not opt.available:
        assert path.read_text(encoding='utf-8')==md
    print('Candidate scope checked')


if __name__=='__main__':
    main()
