"""Benchmark screenshot inventories and dense retrieval on the fixed text-dependent development set."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import tarfile
import time

from . import archive as a
from .diagnostics import coverage, expected, mappings, norm
from .embedding_match import ENCODERS, encode, inventory_labels
from .embedding_study import DEFAULT as PRIOR, load
from .launch import HF_CACHE, HOME_DIR, setup_environment
from .redesign import exclusive
from .statistics import stats

DEFAULT = a.ARTIFACTS / 'text_dependent_components_v1'
BASELINE = 'ppocrv5_mobile'
EASY_ARCHIVE = a.ARTIFACTS / 'gpu_ocr_full_dev_completed.tar.gz'
BGE = {'model_id': 'BAAI/bge-m3', 'revision': '5617a9f61b028005a4858fdac845db406aefb181',
       'pooling': 'cls', 'prefix': '', 'max_length': 512}
SPECS = {**ENCODERS, 'bge_m3': BGE}


def development():
    rows = a.inputs('main')
    labels = set()
    with a.rows_from_git(a.DATA + '/conditions_6lang.jsonl.gz') as stream:
        for source in stream:
            if source['condition'] != 'O' or source['pair_id'] not in rows:
                continue
            row = rows[source['pair_id']]
            if (source['text_dependency'] != 'dependent' or row['parallel_id'] != source['parallel_id']
                    or row['question_stem'] != source['question_stem'] or row['options'] != source['options']):
                raise ValueError(f'Development text or label differs: {row["pair_id"]}')
            labels.add(row['pair_id'])
    if labels != rows.keys():
        raise ValueError('Incomplete text-dependent development set')
    return rows


def referents(rows):
    refs = mappings()
    cases = []
    for key, row in rows.items():
        stem = row['question_stem']
        for pos, target in expected(row, refs[row['parallel_id']]).items():
            source = stem[slice(*pos)]
            if target is not None and source != target:
                cases.append({'item': row['parallel_id'], 'span': f'{key}:{pos[0]}:{pos[1]}',
                              'image': row['image_sha256'], 'language': row['gui_language'],
                              'source': source, 'target': target})
    return cases


def archived_easyocr(images):
    saved = {}
    with tarfile.open(EASY_ARCHIVE, 'r|gz') as tar:
        for member in tar:
            if '/easyocr_cuda/ocr/' not in member.name or not member.name.endswith('/inventories.jsonl'):
                continue
            with tar.extractfile(member) as artifact:
                for row in a.json_lines(artifact):
                    key = row['image_sha256']
                    if key not in images:
                        continue
                    if (row['engine'] != 'easyocr' or row['execution_mode'] != 'cuda:0' or row['query_content_exposed']
                            or row['gui_language'] != images[key]['gui_language']):
                        raise ValueError(f'Unexpected archive inventory at {key}')
                    if key in saved and saved[key]['visible_strings'] != row['visible_strings']:
                        raise ValueError(f'Conflicting archived EasyOCR inventory at {key}')
                    saved[key] = row
    return saved


def read_inventory(path, images):
    with a.local_rows(path) as stream:
        rows = a.index(a.json_lines(stream), lambda r: r['image_sha256'])
    if not rows or not rows.keys() <= images.keys():
        raise ValueError(f'{path} has missing or unexpected development image IDs')
    for k, row in rows.items():
        if row['status'] == 'failed':
            raise ValueError(f'OCR failed in {path} at {k}. Reprocess it before comparing models.')
        if (row['gui_language'] != images[k]['gui_language'] or row['query_content_exposed'] is not False
                or row['status'] not in ('success', 'empty')
                or not isinstance(row['visible_strings'], list)
                or any(not isinstance(s, str) for s in row['visible_strings'])
                or (row['status'] == 'success') != bool(row['visible_strings'])):
            raise ValueError(f'Invalid inventory record in {path}: {k}')
    return rows


def coverages(cases, images):
    labels = {k: set(inventory_labels(r['visible_strings'])) for k, r in images.items()}
    literal = {k: set(r['visible_strings']) for k, r in images.items()}
    hits = {}
    for case in cases:
        img, text = case['image'], case['target']
        if img in images:
            kind = 'exact' if text in literal[img] else coverage(text, labels[img])
            hits[case['span']] = kind
    return hits


def grouped(cases, values):
    groups = defaultdict(Counter)
    for case in cases:
        value = values.get(case['span'])
        if value is not None:
            groups['all'].update(value)
            groups[case['language']].update(value)
    return groups


def image_metrics(images):
    import statistics

    lengths = [len(inventory_labels(r['visible_strings'])) for r in images.values()]
    timing = [r['runtime_ms'] for r in images.values() if 'runtime_ms' in r]
    return {'images': len(images), 'counts': Counter(r['status'] for r in images.values()),
            'median_candidates': statistics.median(lengths),
            'median_archived_runtime_ms': statistics.median(timing) if len(timing) == len(lengths) else None}


def ocr_report(cases, inventories):
    result = {}
    baseline = coverages(cases, inventories[BASELINE])
    present = ('exact', 'normalized')
    for name, images in inventories.items():
        hits = coverages(cases, images)
        selected = [c for c in cases if c['span'] in hits]
        groups = grouped(selected, {k: Counter({'total': 1, v: 1}) for k, v in hits.items()})
        unique = {(c['image'], c['target']): hits[c['span']] for c in selected}
        comparison = stats({c['span']: c['item'] for c in selected},
                           {k: [int(hits[k] in present), int(baseline[k] in present)] for k in hits},
                           {'candidate_minus_ppocrv5': (0, 1)})
        result[name] = {'inventory': image_metrics(images), 'by_gui_language': groups,
                        'unique_image_target': Counter(unique.values()), 'paired': comparison}
    return result


def model_snapshot(spec, download):
    from huggingface_hub import snapshot_download

    dense = spec['pooling'] == 'cls'
    weight = 'pytorch_model.bin' if dense else 'model.safetensors'
    required = [weight, 'config.json', 'tokenizer.json']
    if spec['pooling'] == 'cls_dense_tanh':
        required.append('2_Dense/model.safetensors')
    snapshot = Path(snapshot_download(repo_id=spec['model_id'], revision=spec['revision'], cache_dir=HF_CACHE,
                                      allow_patterns=[*required, '*.json', '*.txt', '*.model'],
                                      ignore_patterns=['onnx/*', 'openvino/*'],
                                      local_files_only=not download, max_workers=3))
    if not all((snapshot / f).is_file() for f in required):
        raise ValueError(f'The pinned embedding checkpoint is incomplete: {snapshot}')
    return snapshot


def bge_dense(texts, spec, snapshot):
    import numpy as np
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(3)
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
    model = AutoModel.from_pretrained(snapshot, local_files_only=True, use_safetensors=False, weights_only=True).eval()
    vectors = []
    with torch.inference_mode():
        for start in range(0, len(texts), 32):
            batch = tokenizer(texts[start:start + 32], padding=True, truncation=True,
                              max_length=spec['max_length'], return_tensors='pt')
            dense = model(**batch).last_hidden_state[:, 0]
            vectors.append(torch.nn.functional.normalize(dense.float(), dim=-1).numpy())
            if start % 1024 == 0 or start + 32 >= len(texts):
                print(f'Embedding {min(start + 32, len(texts))}/{len(texts)} strings', flush=True)
    return np.concatenate(vectors)


def embedding_bank(name, texts, out, download):
    import numpy as np

    spec = SPECS[name]
    path = out / f'{name}-{spec["revision"][:8]}.npz'
    vectors = {}
    persisted = set()
    sources = [path]
    prior_manifest = PRIOR / 'manifest.json'
    if name in ENCODERS and prior_manifest.is_file() and load(prior_manifest)['encoders'][name] == spec:
        sources.insert(0, PRIOR / f'{name}.npz')
    for source in sources:
        if source.is_file():
            with np.load(source, allow_pickle=False) as file:
                keys = file['texts'].tolist()
                vectors.update(zip(keys, file['matrix'], strict=True))
                if source == path:
                    persisted.update(keys)
    missing = sorted(set(texts) - vectors.keys())
    print(f'{name}: {len(texts) - len(missing)} cached, {len(missing)} fresh strings', flush=True)
    if missing:
        snapshot = model_snapshot(spec, download)
        add = bge_dense if name == 'bge_m3' else encode
        vectors.update(zip(missing, add(missing, spec, snapshot), strict=True))
        temporary = path.with_suffix('.partial')
        saved = sorted(persisted | set(texts))
        with temporary.open('wb') as file:
            np.savez(file, texts=np.array(saved), matrix=np.stack([vectors[t] for t in saved]))
        temporary.replace(path)
    return {t: vectors[t] for t in texts}


def rank_report(cases, labels, names, out, download):
    import numpy as np

    texts = sorted({c['source'] for c in cases} | {s for strings in labels.values() for s in strings.values()})
    comparison, result = {}, {}
    for name in names:
        bank = embedding_bank(name, texts, out, download)
        started = time.perf_counter()
        matrices = {img: (sorted(v.values()), np.stack([bank[t] for t in sorted(v.values())]))
                    for img, v in labels.items() if v}
        counts, per_span = {}, {}
        for case in cases:
            target = norm(case['target'])
            img = case['image']
            available = target in labels[img]
            position = None
            if available:
                candidates, matrix = matrices[img]
                match = candidates.index(labels[img][target])
                scores = matrix @ bank[case['source']]
                order = np.argsort(-scores, kind='stable')
                position = int(np.flatnonzero(order == match)[0]) + 1
            key = case['span']
            counts[key] = Counter(total=1, available=available, top1=position == 1,
                                  top3=position is not None and position <= 3,
                                  reciprocal_rank=1 / position if position else 0)
            if available:
                per_span[key] = int(position == 1)
        del matrices, bank
        comparison[name] = per_span
        result[name] = {'model': SPECS[name], 'unique_strings': len(texts),
                        'ranking_seconds': time.perf_counter() - started,
                        'by_gui_language': grouped(cases, counts)}
    first = next(iter(comparison))
    eligible = {c['span']: c['item'] for c in cases if c['span'] in comparison[first]}
    scores = {k: [c[k] for c in comparison.values()] for k in eligible}
    pairs = {f'{name}_minus_{first}': (i, 0) for i, name in enumerate(comparison) if i}
    return {'ranking': result, 'reference_model': first, 'paired_conditional_top1': stats(eligible, scores, pairs)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('unit', choices=('ocr', 'embedding'))
    p.add_argument('--inventory', action='append', default=[], metavar='NAME=PATH')
    p.add_argument('--use-inventory', default=BASELINE)
    p.add_argument('--encoder', action='append', choices=tuple(SPECS))
    p.add_argument('--download', action='store_true', help='Allow model downloads for this invocation')
    p.add_argument('--out', type=Path, default=DEFAULT)
    args = p.parse_args()
    setup_environment()
    os.environ.update(HF_HUB_OFFLINE='0' if args.download else '1')
    out = args.out.resolve()
    if not out.is_relative_to(HOME_DIR):
        p.error('Use a personal workspace output directory')
    rows = development()
    cases = referents(rows)
    with a.rows_from_git(a.FIXED + '/package/inventories6_B.jsonl.gz') as stream:
        base = a.index(stream, lambda r: r['image_sha256'])
    inventories = {BASELINE: base}
    for option in args.inventory:
        name, sep, file = option.partition('=')
        path = Path(file).resolve()
        if not sep or not re.fullmatch(r'[A-Za-z0-9_-]+', name) or name in inventories or not path.is_relative_to(HOME_DIR):
            p.error('Use a unique NAME=PATH inside the personal workspace')
        inventories[name] = read_inventory(path, base)
    out.mkdir(parents=True, exist_ok=True)
    if args.unit == 'ocr':
        inventories['easyocr_archived_4lang'] = archived_easyocr(base)
        summary = {'models': ocr_report(cases, inventories)}
        path = out / 'ocr_coverage.json'
    else:
        if args.use_inventory not in inventories:
            p.error('Choose --use-inventory from the supplied inventory names')
        selected = inventories[args.use_inventory]
        if selected.keys() != base.keys():
            p.error('The primary retrieval comparison requires the same 948 images for every encoder')
        names = list(dict.fromkeys(args.encoder or SPECS))
        labels = {k: inventory_labels(record['visible_strings']) for k, record in selected.items()}
        with exclusive(out / '.embedding.lock'):
            summary = {'inventory': args.use_inventory, **rank_report(cases, labels, names, out, args.download)}
        path = out / f'embedding_{args.use_inventory}_{"_".join(names)}.json'
    a.write_json(path, {'archive': a.ARCHIVE, 'items': len({r['parallel_id'] for r in rows.values()}),
                       'pairs': len(rows), 'required': len(cases), **summary})
    print(path)


if __name__ == '__main__':
    main()
