"""Check and summarize the paired historical supplements, separately from the main paper tables."""
import argparse
import json

from paper_panel import D, P, MODELS, ci, keyed, pp, read, same

TARGET = D.parent / 'primary' / 'SUPPLEMENT_KO.md'
Q8, Q4 = 'qwen3_vl_8b', 'qwen3_vl_4b'
FOUR = 'qwen25_vl_7b'


def build(partial):
    lines = ['# 초기 실험과 보류 실험의 검산', '',
             '질문에서 이름의 범위를 바꾼 영향이 과거 진단 실험에 어떻게 전파되는지 확인한다. '
             '아래 비교는 후속 5조건이나 7모델의 주 결과에 합산하지 않는다. '
             '모든 효과는 앞 조건에서 뒤 조건을 뺀 생성 정답률 차이(%p)다. '
             '구간은 문항을 단위로 재표집한 95% 구간이다. 별도 다중비교 보정이 없는 탐색 결과다.', '']
    tables = {}
    receipts = []
    for title, tab, label in [('본문 실험 112문항', 'stem_supplement112', 'Qwen3_112'),
                              ('초기 4언어', 'panel_' + FOUR, FOUR),
                              ('번역 예비', 'extra_' + Q4, 'extra_' + Q4),
                              ('번역 예비와 초기 편집', 'extra_' + Q8, 'extra_' + Q8)]:
        filename = tab + '.csv.gz'
        if partial and not (D / filename).exists():
            continue
        receipt = json.loads((P / (label + '_receipt.json')).read_text(encoding='utf-8'))
        assert receipt['gate']['pass_gate'] and receipt['status'] == 'DONE'
        gate = receipt['gate']['native_paired']
        assert gate['n'] == 160 and min(gate['label'], gate['first']) >= 157
        model = 'Qwen2.5-VL-7B' if label == FOUR else MODELS[receipt['model']]
        receipts.append([title, model, receipt['edition'], f"{receipt['n']:,}", gate['label'], gate['first'],
                         receipt['unparsed']])
        tables[tab] = keyed((r for r in read(filename) if r['metric'] == 'generation'
                             and r['comparison'] == 'all' and r['weighting'] == 'pair'),
                            'experiment statistic sample')

    def table(headers, rows):
        lines.append('| ' + ' | '.join(headers) + ' |')
        lines.append('|---|' + '---:|' * (len(headers) - 1))
        for vals in rows:
            assert len(vals) == len(headers)
            lines.append('| ' + ' | '.join(map(str, vals)) + ' |')
        lines.append('')

    def contrast(tab, exp, stat, title, n0=None):
        before, old, new, result, delta = (tables[tab][exp, stat, k] for k in
                                           ('v1', 'common_v1', 'common_v2', 'v2', 'change'))
        if n0 is not None:
            assert int(before['n']) == n0
        assert len({x['keyset'] for x in (old, new, result, delta)}) == 1
        same(result['estimate'], new['estimate'])
        same(float(new['estimate']) - float(old['estimate']), delta['estimate'])
        same((int(new['wins']) - int(new['losses'])) * 100 / int(new['n']), new['estimate'])
        return [title, f"{int(before['n']):,} → {int(new['n']):,}", pp(before['estimate']),
                pp(old['estimate']), ci(new), ci(delta), f"{new['wins']} / {new['losses']}"]

    def summary(rows):
        table(['비교', '원래 → 검수 쌍', '원래', '공통 교정 전', '검수 후', '공통 전후 차이', '회복 / 손실'], rows)

    assert receipts and (partial or len(receipts) == 4)
    table(['실험', '모델', '판', '고유 입력', '일반 생성 일치 / 160', '첫 토큰 일치 / 160', '미파싱'], receipts)
    lines.extend(['원래 열은 옛 입력을 이번 장비에서 다시 평가한 값이다. 구 실행의 저장값은 별도로 보존했다. '
                  '공통 전후 차이는 같은 평가 쌍에서 두 조건 간 격차가 얼마나 바뀌었는지를 뜻한다. '
                  '회복·손실은 검수 후 두 조건 사이의 정오 전환 수다. '
                  '상단의 고유 입력 수는 대조용 별도 호출을 제외하며, 아래의 쌍 수는 같은 입력으로 합쳐진 방향까지 센다.', ''])
    stem = 'stem_supplement112'
    if stem in tables:
        lines.extend(['## 본문만 편집한 과거 비교', '',
                      '기존 후속 208문항 중 앞선 탐색에 사용한 60문항과 추가 36문항을 뺀 112문항이 출발점이다. '
                      '이번 검수 후 107문항이 남았다. R은 병렬 질문을 참조한다. '
                      'LaBSE는 이 실험 당시의 추출과 후보 목록에 점수차 0.10을 적용했다. '
                      '본문의 정렬용 병렬 이름이 바뀐 경우에만 해당 조건의 입력을 다시 구성했다. '
                      '자동 편집 조건을 고르는 데 교정한 이름을 사용하지 않았다.', ''])
        assert int(tables[stem][stem, 'R_stem_O', 'v2']['items']) == 107
        summary([contrast(stem, stem, k, t, 3345) for k, t in [
            ('R_stem_O', '본문 R − 원문'), ('LaBSE_O', 'LaBSE − 원문'),
            ('LaBSE_R_stem', 'LaBSE − 본문 R'), ('LaBSE_no_margin_LaBSE', '점수차 제거 − 0.10'),
            ('Hybrid_LaBSE', '혼합 편집 − LaBSE')]])
    four = 'panel_' + FOUR
    if four in tables:
        lines.extend(['## 초기 4언어 명칭과 문맥 대조', '',
                      '초기 Qwen2.5-VL-7B의 영어·중국어·러시아어·태국어 조건이다. '
                      '기존 32개 단위의 대조 묶음을 4개 이하로 나눴다. 같은 장비의 전후 비교를 사용한다.', ''])
        summary([contrast(four, exp, stat, title + ' ' + stat.replace('_', '−'), count)
                 for exp, title, count in [('rel_D', '의존', 3576), ('rel_I', '비의존', 716)]
                 for stat in ('R_O', 'C_O')])
    models = [m for m in (Q4, Q8) if 'extra_' + m in tables]
    if models:
        bf = list(read('../precision/translation_check.csv'))
        assert len({r['hash'] for r in bf}) == len(bf) == 78
        assert all(r['ok'] == '1' for r in bf)
        assert [sum(r['phase'] == k for r in bf) for k in ('before', 'after', 'control')] == [35, 35, 8]
        assert all(r['raw_equal'] == '1' for r in bf if r['phase'] != 'after')
        lines.extend(['## 번역 예비 실험', '',
                      '원래 두 번역 입력이 달랐던 233쌍은 710쌍 중 일부다. 전후 공통 쌍은 전체 710쌍에서 정했다. '
                      '[Gemma BF16 재생성](../precision/translation_check.csv)은 35건의 수정 전후와 고정 대조 8건, 총 78건이다. '
                      '모두 파싱했고, 앞선 35건의 원래 입력 및 8건의 고정 대조는 기존 생성 원문과 모두 일치했다. '
                      '체크포인트, 양자화, 실행 환경이 함께 달라질 수 있어 정밀도 하나의 효과로 해석할 수 없다. '
                      '기존에 보류한 예비 실험이므로 논문의 번역 대조를 바꾸는 근거로 쓰지 않는다.', ''])
        summary([contrast('extra_' + m, 'retired_710', 'BF16_minus_MLX', MODELS[m] + ' BF16 − MLX', 710)
                 for m in models])
    if Q8 in models:
        t = 'extra_' + Q8
        trace = list(read('../legacy1944/name_calls_final.csv'))
        assert len(trace) == len({r['digest'] for r in trace}) == 360
        guards = [r for r in trace if r['task'] == 'control']
        old = [r for r in trace if r['task'] == 'prior']
        assert (len(guards), len(old)) == (24, 168)
        calls = sum(int(r['calls']) for r in trace)
        def equal(rows):
            return sum(int(r['query_equal']) for r in rows)
        lines.extend(['## 초기 편집기에서 이름 범위를 제공한 영향', '',
                      '모델은 Qwen3-VL-8B다. 주석 범위를 제공한 조건에서 자동 추출 조건을 뺀다. '
                      '각 방식의 후보와 원래 지시문을 유지했다. 원래의 개발 표본과 진단용 부분집합이 겹치므로 합산하지 않는다. '
                      '주석 범위를 줘도 번역이나 화면 대응에 실패할 수 있다.', '',
                      f'[초기 편집기 재생](../legacy1944/name_calls_final.csv)에 Qwen3-8B를 {calls:,}회 호출했다. '
                      f'수정 전 입력을 다시 넣었을 때 최종 질문은 {equal(old)}/168건, 고정 대조는 {equal(guards)}/24건이 당시와 같았다. '
                      '재생 차이는 동일한 장비에서 이름 범위만 바꾼 차이와 분리했다.', ''])
        summary([contrast(t, 'diagnostic_exact', 'oracle_GUI_EXACT', 'GUI_EXACT'),
                 contrast(t, 'diagnostic_TS_screen', 'TS_GUI_auto', '2단계 GUI'),
                 contrast(t, 'diagnostic_TS_screen', 'TS_TXT_auto', '2단계 텍스트')])
    return '\n'.join(lines)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--write', action='store_true')
    p.add_argument('--available', action='store_true')
    args = p.parse_args()
    assert __debug__
    md = build(args.available)
    if args.write:
        TARGET.write_text(md, encoding='utf-8')
    else:
        assert TARGET.read_text(encoding='utf-8') == md
    print('Verified paired supplemental tables')
