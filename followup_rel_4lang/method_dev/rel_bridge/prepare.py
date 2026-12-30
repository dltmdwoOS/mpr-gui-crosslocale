"""Build and lock all three comparisons before any solver results are examined."""
import gzip
import hashlib
import io
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
import subprocess

from followup_rel_4lang.grounding_eval import run_qwen3_prompt_pilot as pilot
from mpr_crosslocale.inference.answer_parser import parse_label
from .models import ARCHIVE, BASE, ROOT, WORK, PHASE, OLD, IV, QW, sha, log, save, read

BUNDLE = Path(read(OLD / 'ready.json')['bundle'])
READY = read(OLD / 'ready.json')
TR = 'expA_translation_heldout_20261125/work/'
SCOPE = ['original', 'proposed', 'options_only', 'stem_options']
POINT = ['O', 'R', 'V1', 'Inline']
FIVE = ['O', 'RR', 'RT', 'TR', 'TT']
inputs = {}


def track(path):
    inputs[str(path.relative_to(ROOT))] = sha(path)
    return path


def unpack(path):
    with gzip.open(track(path), 'rt') as src:
        return json.load(src)


def local(split, name):
    path = track(OLD / split / (name + '.jsonl.gz'))
    assert sha(path) == READY['manifests'][split][name]
    with gzip.open(path, 'rt') as f:
        return [json.loads(line) for line in f]


def archive(name):
    ref = ARCHIVE + ':followup_20261115_20261128/' + name
    b = subprocess.check_output(['git', 'show', ref], cwd=ROOT)
    inputs[ref] = hashlib.sha256(b).hexdigest()
    if name.endswith('.gz'):
        with gzip.GzipFile(fileobj=io.BytesIO(b)) as src:
            yield from map(json.loads, src)
    else:
        yield json.loads(b)


def key(r):
    k = '::'.join(r[f] for f in ('parallel_id','source_language','gui_language'))
    assert r['pair_id'] == 'cross_locale::{}::q={}::gui={}'.format(*k.rsplit('::',2))
    return k


def pack(stage, rows):
    path = WORK / (stage + '.json.gz')
    raw = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode()
    if path.exists():
        with gzip.open(path) as f:
            if f.read() != raw:
                raise ValueError('Existing input changed: ' + stage)
    else:
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(gzip.compress(raw, mtime=0))
        tmp.replace(path)
    log(stage, len(rows), 'records')
    return sha(path)


@lru_cache(None)
def image(rel):
    p = (ROOT / rel).resolve()
    assert p.is_relative_to(ROOT) and p.is_file()
    return sha(p)


def meta(r):
    rel = str((BUNDLE / r['image_path']).relative_to(ROOT))
    assert image(rel) == r['image_sha256']
    return dict(id=key(r), image=rel, sha256=r['image_sha256'], gold=r['gold_answer'])


def ground(dev):
    examples = []
    for row in pilot._inputs():
        relative = str(row['image_path'].relative_to(ROOT))
        assert image(relative) == row['image_sha256']
        examples.append(dict(id=row['screen_id'], image=relative, sha256=row['image_sha256'],
                             image_size=row['image_size'], gt_bbox=row['gt_bbox'],
                             texts={k:row[k+'_text'] for k in pilot.ARMS}))
    assert len(examples) == 48
    trial = pack('pilot', examples)
    frozen = unpack(PHASE / 'ground.json.gz')
    ref = track(WORK.parent / 'rel_phase_b_v1/ground.jsonl.gz')
    source = {key(r): r for r in dev}
    with gzip.open(ref,'rt') as f:
        locked = {x['pair_id']: x for x in map(json.loads, f)}
    assert len(frozen) == len(locked) == 1896
    main = []
    for r in frozen:
        k = r['pair_id']
        assert all(locked[k][f] == r[f] for f in ('texts','image_size','gt_bbox','image_sha256','parallel_id'))
        m = meta(source[k])
        assert m['sha256'] == r['image_sha256']
        main.append(dict(**m, image_size=r['image_size'], gt_bbox=r['gt_bbox'],
                         texts=dict(zip(POINT,r['texts'],strict=True))))
    assert len({z['id'] for z in main}) == 1896
    ids = Counter(z['id'].rsplit('::',2)[0] for z in main)
    assert set(ids.values()) == {12} and len(ids) == 158
    assert not (set(ids) & {x['id'].rsplit('::',1)[0] for x in examples})
    main.sort(key=lambda r: sum(map(len,r['texts'].values())), reverse=True)
    return trial, pack('ground', main)


def question(stem, opts):
    assert list(opts) == list('ABCD')
    return stem + ' ' + ' '.join(f'{k}: {opts[k]}' for k in 'ABCD')


def factorial():
    held = {key(r):r for r in local('heldout', 'original')}
    main = {r['pair_id']: r for r in archive(TR+'pairs_new.jsonl.gz')}
    assert set(held) == set(main) and len(held) == 6200
    eligible = {}
    for r in archive('followup_rel_6lang/data/rel_all_366/conditions_6lang.jsonl.gz'):
        k, c = r['pair_id'],r['condition']
        if k in held and c in 'OR':
            assert r['text_dependency'] == main[k]['text_dependency'] == held[k]['text_dependency']
            assert bool(r['source_issue']) == bool(main[k]['source_issue'])
            if r['text_dependency']=='dependent' and not r['source_issue']:
                assert r['gold_agrees_across_locales'] and not r['matched']
                eligible[k,c] = r
    dupl = set(next(archive(TR+'T_gemma_report.json'))['pairs_T_options_not_distinct_while_O_distinct'])
    assert len(dupl) == 8 and len(eligible)==4182*2
    records = {}
    for path in ('OR','T'):
        for r in archive(TR+path+'_gemma_conditions.jsonl.gz'):
            k,c = r['pair_id'],r['condition'][0]
            o = held[k]
            assert r['gold_answer']==o['gold_answer'] and r['image_sha256']==o['image_sha256']
            assert r['image_path'].split('/images/')[1] == o['image_path'].removeprefix('images/')
            assert r['question']==question(r['question_stem'],r['options'])
            if c=='O':
                assert r['question']==o['question_raw']
            if (k,c) in eligible:
                assert all(r[f]==eligible[k,c][f] for f in ('question','options','question_stem','gold_answer'))
            assert (k,c) not in records
            records[k,c]=r
    assert len(records)==3*6200
    result, changed = [], Counter()
    independent = excluded = 0
    dup_by_arm = Counter()
    for k,row in sorted(held.items()):
        if row['text_dependency'] != 'dependent':
            independent+=1
            continue
        if (k,'O') not in eligible:
            excluded+=1
            continue
        parts = {c:records[k,c] for c in 'ORT'}
        dup = [c for c,v in parts.items() if len(set(v['options'].values()))<4]
        assert (k in dupl) == ('T' in dup and 'O' not in dup)
        if k in dupl:
            continue
        dup_by_arm.update(dup)
        texts = {'O':parts['O']['question']}
        for arm in FIVE[1:]:
            texts[arm] = question(parts[arm[0]]['question_stem'], parts[arm[1]]['options'])
        assert texts['RR']==parts['R']['question'] and texts['TT']==parts['T']['question']
        stem = texts['RR']!=texts['TR']
        opts = texts['RR']!=texts['RT']
        change = ('same','stem','options','both')[int(stem)+2*int(opts)]
        changed[change]+=1
        result.append(dict(**meta(row), texts=texts, change=change, duplicates=dup))
    total = sum(len(set(x['texts'].values())) for x in result)
    audit = dict(input=len(held), independent=independent, ineligible=excluded, new_duplicate=len(dupl),
                 n=len(result), items=len({r['id'].rsplit('::',2)[0] for r in result}),
                 changed=dict(changed), duplicates=dict(dup_by_arm), symmetric=sum(not r['duplicates'] for r in result),
                 per_model=total)
    log('factorial',audit)
    assert (independent,excluded,len(result),audit['items'])==(1920,98,4174,143)
    assert changed == dict(same=538, stem=1269, options=1000, both=1367) and total==14637
    return pack('factorial',result), audit


def scope(dev):
    from ..heldout_followup import phase_b
    arms = [dev] + [local('development',name) for name in SCOPE[1:]]
    assert all(len(x)==4740 for x in arms)
    frozen = {model:unpack(PHASE/(model+'_development.json.gz')) for model in (IV,QW)}
    _,_,pred = phase_b.restore(IV,'development',{})
    result = []
    for i, rows in enumerate(zip(*arms,strict=True)):
        row = rows[0]
        m = meta(row)
        assert all(dict(r, question_raw=row['question_raw'])==row for r in rows)
        texts = {name:r['question_raw'] for name,r in zip(SCOPE,rows,strict=True)}
        # Keep the same stem in both option regimes and the same options in both stem regimes.
        split = [r['question_raw'].split(' A: ',1) for r in rows]
        assert all(len(v)==2 for v in split)
        assert split[2] == [split[0][0],split[3][1]] and split[3][0]==split[1][0] and split[0][1]==split[1][1]
        old = {}
        for model,table in frozen.items():
            item,src,gui,dep,gold,labels,*_=table['rows'][i]
            assert item+'::'+src+'::'+gui==m['id'] and gold==m['gold'] and dep=='dependent'
            old[model] = {a:labels[table['arms'].index(a)][:2] for a in SCOPE if a in table['arms']}
        for a in SCOPE[:2]:
            p=pred[a][row['pair_id']]
            assert old[IV][a]==[parse_label(p['response']),p['scored_label']]
        result.append(dict(**m, texts=texts, prior=old))
    known = set()
    counts={}
    for a in SCOPE:
        n=0
        for j in range(0,len(result),4):
            group = tuple((r['id'],r['texts'][a]) for r in result[j:j+4])
            if group not in known:
                n += len(group)
                known.add(group)
        counts[a]=n
    log('scope fresh by exact batch', counts)
    return pack('scope',result), counts


def prepare():
    if not __debug__:
        raise ValueError('Assertions required')
    assert sha(OLD/'ready.json')==read(OLD/IV/'contract.json')['ready_sha256']
    dev=local('development','original')
    trial,points = ground(dev)
    cross,audit=factorial()
    options,counts=scope(dev)
    jobs=dict(pilot=96,ground=7584,factorial=audit['per_model'],
              scope=sum(counts[k] for k in SCOPE[2:]))
    total=jobs['pilot']+jobs['ground']+jobs['factorial']*2+jobs['scope']
    plan=dict(files=inputs, stage_hashes=dict(pilot=trial,ground=points,factorial=cross,scope=options),
              jobs=jobs, total=total, factorial=audit, scope=counts, image_count=image.cache_info().currsize)
    if (WORK/'plan.json').exists():
        assert read(WORK/'plan.json')==plan
    save(WORK/'plan.json',plan)
    log('Ready',jobs,total,plan['image_count'],'images checked')


if __name__=='__main__':
    prepare()
