"""논문 근거표를 표준 라이브러리로 확인한다. --local은 비배포 원문도 검사한다."""
import argparse
import ast
import csv
import gzip
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    'qwen3_vl_8b', 'qwen3_vl_4b', 'internvl35_8b', 'internvl35_4b',
    'internvl25_8b', 'uitars_15_7b', 'minicpm_v45',
}


def table(name):
    with (ROOT / (name + '.csv')).open(encoding='utf-8-sig', newline='') as src:
        return list(csv.DictReader(src))


def verify_files():
    manifest = (ROOT / 'SHA256SUMS').read_text().splitlines()
    names = set()
    for line in manifest:
        digest, name = line.split('  ', 1)
        assert name.endswith('.csv') and name == Path(name).name and name not in names
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
        rows = table(Path(name).stem)
        assert rows and not any(None in row or None in row.values() for row in rows), name
        names.add(name)
    assert len(names) == 37
    for doc in ['CLAIM_AUDIT_KO', 'MISSING_KO', 'REPLAY']:
        links = re.findall(r'\]\(([^)]+)\)', (ROOT / (doc + '.md')).read_text())
        assert links
        for link in links:
            assert (ROOT / unquote(link)).is_file(), (doc, link)
    for source in (ROOT / 'checks').glob('*.py'):
        ast.parse(source.read_text(), filename=str(source))
    index = table('EVIDENCE_INDEX')
    assert len({r['claim_id'] for r in index}) == len(index) == 781
    assert all(all(t.strip() for t in r.values()) and (ROOT / r['detail']).is_file() for r in index)
    assert len({r['status'] for r in index}) == 6
    assert len(table('SAMPLE_FLOW')) == 58
    return len(names), len(index)


def verify_controls():
    assert all(v['lock'] == 'True' and v['n'] == v['question_in_prompt'] == v['same_fingerprint']
               for v in table('A12_lineage'))
    assert sum(int(x['n']) for x in table('A1_exclusions')) == 138
    assert len(table('A1_widget_review_ids')) == 4284
    assert Counter(r['type'] for r in table('A1_duplicates')) == {'O already duplicated': 10, 'T new duplicate': 4}
    assert len(table('A12_same_prompt_flips')) == 2
    assert all(r['in_field'] == r['n'] for r in table('A1_OCR'))
    assert sum(int(r['n']) for r in table('A2_scope') if r['equal_text'] == 'True') == 2930
    factorial = table('A2_factorial')
    assert len(factorial) == 49 and {r['model'] for r in factorial} == MODELS
    for r in factorial:
        for new, old in [('p_boot', 'historical_p'), ('holm', 'historical_holm')]:
            if r[old]:
                assert abs(float(r[old]) - float(r[new] if '<' not in r[new] else 0)) < 1e-5
    for model in MODELS:
        rows = [r for r in table('A1_ORCF') if r['model'] == model and r['group'] == 'all6']
        if model == 'internvl35_8b':
            assert len(rows) == 4 and all(not r['lo'] and not r['hi'] for r in rows)
        else:
            assert len(rows) == 5 and float(rows[-1]['lo']) > 0
            adjusted = 0
            for i, r in enumerate(sorted(rows[:4], key=lambda x: float(x['p_raw']))):
                adjusted = max(adjusted, min(1, (4-i) * float(r['p_raw'])))
                assert abs(float(r['holm']) - adjusted) < 1e-9
        contrasts = [r for r in table('A1_OTR') if r['model'] == model and r['subset'] == 'primary_full']
        acc = {r['arm']: float(r['accuracy_equal_items']) for r in table('A1_OTR_counts') if r['model'] == model}
        assert len(contrasts) == 2 and float(contrasts[1]['holm']) < 0.05
        for measured, row in zip([acc['T'] - acc['O'], acc['R'] - acc['T']], contrasts):
            assert math.isclose(measured, float(row['pp']), abs_tol=1e-6), model
        assert len({r['revision'] for r in table('A3_B3_runs') if r['model'] == model}) == 1
    assert len(table('A3_fits')) == 21 and sum(int(t['rds']) for t in table('A3_fits')) == 50
    assert Counter(r['dependency'] for r in table('A4_selection')) == {'dependent': 302, 'independent': 64}


def verify_followup():
    assert len(table('B2_missing')) == 40 and len(table('B2_source_issue_ids')) == 226
    for x in table('B2_followup'):
        if x['subset'] == 'all':
            y = next(r for r in table('B2_screens') if r['model'] == x['model'] and r['arm'] == 'original')
            assert int(x['correct']) - int(y['correct']) == int(x['wins_vs_O']) - int(x['losses_vs_O'])
    assert len(table('B3_recovered')) == 30 and len(table('B3_O_missing')) == 1500
    assert len(table('B3_common_extras')) == 7
    assert len([r for r in table('B3_REL') if r['subset'] == 'full' and float(r['lo']) > 0]) == 6
    assert len(table('B4_history')) == 55
    assert all(r['items'] == '274' and r['n'] == '2664' for r in table('B4_UGIF') if r['subset'] == 'all')


def verify_local():
    assert len(table('B1_clock')) == 8
    invalid = table('B4_Venus_invalid')
    assert len(invalid) == 760
    assert all(x['truncated'] == 'False' and hashlib.sha256(x['response'].encode()).hexdigest() == x['raw_sha256']
               for x in invalid)
    path = ROOT.parent / 'followup_rel_4lang/method_dev/artifacts/ugif_v1/items.jsonl.gz'
    with gzip.open(path, 'rt', encoding='utf-8-sig') as src:
        items = [json.loads(line) for line in src]
    assert {x['gui_language'] for x in items} == {'en'}
    assert len({(x['group'], x['relation']) for x in items}) == 274
    assert len({x['parallel_id'].rsplit('-', 1)[0] for x in items}) == 274


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without -O to enable validation.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local', action='store_true', help='원문 CSV 두 개와 UGIF 생성 문항을 추가 확인')
    args = parser.parse_args()
    count, entries = verify_files()
    verify_controls()
    verify_followup()
    if args.local:
        verify_local()
    print(f'PASS {count} archived CSVs, {entries} claims and contrasts, 58 sample-flow rows, local={args.local}')
