"""Run the frozen screenshot-to-answer stem-only method on an MCQ JSONL file."""

import argparse
from collections import Counter
from contextlib import closing, contextmanager
import fcntl
import gzip
import hashlib
from importlib.metadata import version
import io
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
METHOD = ROOT / 'followup_rel_4lang/method_dev'
CONFIG = METHOD / 'configs/stem_only_v1.json'
CACHE = Path('/home/jovyan/seungjae/.cache')
WORKER = 'followup_rel_4lang.method_dev.stem_only.worker'
LETTERS = 'ABCD'
SOURCE_FIELDS = ('source_language', 'question_stem')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(compact(value).encode('utf-8')).hexdigest()


def file_sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def atomic_text(path, text):
    temp = path.with_suffix(path.suffix + '.partial')
    temp.write_text(text, encoding='utf-8')
    temp.replace(path)


def progress(message, log):
    print(message, flush=True)
    log.write(message + '\n')


def load_inputs(path, data_root, languages):
    by_path, rows = {}, {}
    open_file = gzip.open if path.suffix == '.gz' else open
    with open_file(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            pair = row['pair_id']
            if not isinstance(pair, str) or not pair.strip() or pair in rows:
                raise ValueError(f'Invalid or duplicate pair_id: {pair!r}')
            if any(row[key] not in languages for key in ('source_language', 'gui_language')):
                raise ValueError(f'Unsupported language at {pair}')
            if not isinstance(row['question_stem'], str) or not row['question_stem'].strip():
                raise ValueError(f'Empty question stem at {pair}')
            choices = row['options']
            if (not isinstance(choices, dict) or set(choices) != set(LETTERS)
                    or any(not isinstance(v, str) or not v.strip() for v in choices.values())):
                raise ValueError(f'Expected four nonempty options A–D at {pair}')
            gold = row.get('gold_answer')
            if gold is not None and gold not in tuple(LETTERS):
                raise ValueError(f'Invalid gold_answer at {pair}')
            image = (data_root / row['image_path']).resolve()
            if not image.is_relative_to(data_root) or not image.is_file():
                raise ValueError(f'Image must be a file under --data-root at {pair}')
            if image not in by_path:
                by_path[image] = file_sha(image)
            if row.get('image_sha256', by_path[image]) != by_path[image]:
                raise ValueError(f'Image checksum differs at {pair}')
            rows[pair] = {**{k: row[k] for k in (*SOURCE_FIELDS, 'gui_language')},
                          'options': {k: choices[k] for k in LETTERS}, 'image_path': str(image),
                          'image_sha256': by_path[image], 'gold_answer': gold}
    if not rows:
        raise ValueError('The input file contains no MCQs')
    return rows


@contextmanager
def journal(out):
    with closing(sqlite3.connect(out / 'journal.sqlite', timeout=20)) as db:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS records (stage TEXT, id TEXT, value TEXT, PRIMARY KEY(stage,id))')
        yield db


def records(db, stage):
    return {key: json.loads(value) for key, value in db.execute(
        'SELECT id,value FROM records WHERE stage=? ORDER BY rowid', (stage,))}


def save(db, stage, values):
    with db:
        db.executemany('INSERT INTO records VALUES (?,?,?)',
                       ((stage, key, compact(value)) for key, value in values.items()))


def pending(db, stage):
    jobs = records(db, stage + '_input')
    complete = records(db, stage)
    if not complete.keys() <= jobs.keys():
        raise ValueError(f'Unexpected saved records for {stage}')
    return {key: job for key, job in jobs.items() if key not in complete}


def require_versions(required):
    for package, target in required.items():
        installed = version(package)
        if installed != target:
            raise RuntimeError(f'{package} {target} required, found {installed}')


def environment(cache):
    return {'XDG_CACHE_HOME': str(cache), 'HF_HOME': str(cache / 'huggingface'),
            'HF_HUB_CACHE': str(cache / 'huggingface/hub'), 'TORCH_HOME': str(cache / 'torch'),
            'PIP_CACHE_DIR': str(cache / 'pip'), 'OMP_NUM_THREADS': '3', 'MKL_NUM_THREADS': '3',
            'OPENBLAS_NUM_THREADS': '3', 'NUMEXPR_NUM_THREADS': '3', 'TOKENIZERS_PARALLELISM': 'false',
            'HF_HUB_DISABLE_XET': '1', 'PYTHONDONTWRITEBYTECODE': '1'}


def snapshots_ready(path, spec):
    needed = ('config.json', 'tokenizer.json')
    if spec.get('pooling') == 'cls_dense_tanh':
        needed += ('2_Dense/model.safetensors',)
    else:
        needed += ('preprocessor_config.json',)
    if not all((path / name).is_file() for name in needed):
        return False
    if (path / 'model.safetensors').is_file():
        return True
    index = path / 'model.safetensors.index.json'
    if not index.is_file():
        return False
    files = set(read_json(index)['weight_map'].values())
    return bool(files) and all((path / name).is_file() for name in files)


def model_snapshot(spec, cache, download):
    hub = cache / 'huggingface/hub'
    path = hub / ('models--' + spec['model_id'].replace('/', '--')) / 'snapshots' / spec['revision']
    if snapshots_ready(path, spec):
        return path
    if not download:
        raise FileNotFoundError(f'Missing pinned snapshot at {path}. Use --download to fill the personal cache.')
    from huggingface_hub import snapshot_download

    path = Path(snapshot_download(repo_id=spec['model_id'], revision=spec['revision'], cache_dir=hub,
                                  max_workers=3, allow_patterns=['*.json', '*.safetensors', '*.txt',
                                                                  '*.model', '*.jinja'],
                                  ignore_patterns=['onnx/*', 'openvino/*']))
    if not snapshots_ready(path, spec):
        raise ValueError(f'Incomplete pinned snapshot at {path}')
    return path


def ocr_config(config, model_dir, languages):
    ocr = config['ocr']
    required = {ocr['detector'], *(ocr['recognizers'][lang] for lang in languages)}
    return {**ocr, 'model_dir': str(model_dir), 'models': {name: ocr['models'][name] for name in sorted(required)}}


def prepare_ocr(config, download):
    root = Path(config['model_dir'])
    for name, spec in config['models'].items():
        files = [(root / name / file, f"{spec['url']}/{file}", sha) for file, sha in spec['files'].items()]
        if 'dictionary_url' in spec:
            url = spec['dictionary_url']
            files.append((root / url.rsplit('/', 1)[-1], url, spec['dictionary_sha256']))
        for path, url, sha in files:
            if not path.is_file():
                if not download:
                    raise FileNotFoundError(f'Missing OCR weights at {path}. Use --download.')
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
                    candidate = Path(scratch) / path.name
                    with urlopen(url, timeout=60) as response, candidate.open('wb') as file:
                        shutil.copyfileobj(response, file)
                    if file_sha(candidate) != sha:
                        raise ValueError(f'Downloaded OCR checksum differs: {url}')
                    candidate.replace(path)
            if file_sha(path) != sha:
                raise ValueError(f'OCR checksum differs at {path}')


def solver_source(out, spec):
    dest = out / 'solver_source'
    if not dest.exists():
        archive = subprocess.check_output(['git', '-C', str(ROOT), 'archive', spec['source_commit'], '01_code/src'])
        with tempfile.TemporaryDirectory(dir=out) as scratch:
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(scratch, filter='data')
            Path(scratch, '01_code').rename(dest)
    return dest / 'src'


def run_worker(stage, out, lock_fd, executable, log, *, resource, source=None):
    paths = [str(ROOT), str(ROOT / '01_code/src')]
    if source is not None:
        paths.insert(0, str(source))
    child = {**os.environ, 'PYTHONPATH': os.pathsep.join(paths), 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1'}
    cmd = [str(executable), '-u', '-m', WORKER, stage, str(out), str(resource)]
    progress(f'Running {stage}', log)
    with subprocess.Popen(cmd, cwd=ROOT, env=child, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, pass_fds=(lock_fd,)) as proc:
        for line in proc.stdout:
            print(line, end='', flush=True)
            log.write(line)
        if code := proc.wait():
            raise RuntimeError(f'{stage} failed with exit status {code}. See {out / "run.log"}')


def publish(out, rows, images, sources, db, edit_only=False, scope=None):
    localization = records(db, 'match')
    predictions = {} if edit_only else records(db, 'solve')
    if rows.keys() != localization.keys() or (not edit_only and rows.keys() != predictions.keys()):
        raise ValueError('The result journal does not cover every MCQ')
    result = out / ('localized_questions.jsonl.gz' if edit_only else 'results.jsonl')
    temporary = result.with_suffix(result.suffix + '.partial')
    open_result = gzip.open if edit_only else open
    with open_result(temporary, 'wt', encoding='utf-8') as stream:
        for pair, row in rows.items():
            edited = localization[pair]
            if 'question_raw' in row and edited['edits']:
                stem = row['question_stem']
                if stem not in row['question_raw']:
                    raise ValueError(f'The edited stem is absent from the original question at {pair}')
                edited = {**edited, 'question': row['question_raw'].replace(stem, edited['question_stem'], 1)}
            elif 'question_raw' in row:
                edited = {**edited, 'question': row['question_raw']}
            stream.write(compact({'pair_id': pair, **row, 'original_stem': row['question_stem'],
                                  **edited, **predictions.get(pair, {})}) + '\n')
    temporary.replace(result)
    report = {**(scope or {}), 'pairs': len(rows), 'ocr_inputs': len(images), 'extraction_inputs': len(sources),
              'extraction_parse_failures': sum(r['parse_failed'] for r in records(db, 'extract').values()),
              'changed_stems': sum(bool(row['edits']) for row in localization.values())}
    if edit_only:
        holds = Counter()
        for row in localization.values():
            holds.update(row['abstentions'])
        report.update(unchanged_stems=len(rows) - report['changed_stems'], abstentions=dict(holds))
    else:
        labeled = {p: row['gold_answer'] for p, row in rows.items() if row['gold_answer'] is not None}
        correct = sum(predictions[p]['prediction'] == gold for p, gold in labeled.items())
        report.update(parsed_predictions=sum(r['prediction'] is not None for r in predictions.values()),
                      labeled_pairs=len(labeled), correct=correct, accuracy=correct / len(labeled) if labeled else None)
    atomic_text(out / 'summary.json', json.dumps(report, indent=2) + '\n')


def run(args, log, lock_fd):
    from .worker import localize

    config = read_json(CONFIG)
    if args.margin is not None:
        config['match_margin'] = args.margin
    if args.edit_only:
        config.pop('solver')
    out, cache = args.out.resolve(), args.cache.resolve()
    scope = None
    if args.release_root:
        from .release import load_release

        rows, scope = load_release(args.release_root)
    else:
        rows = load_inputs(args.input, args.data_root.resolve(), config['ocr']['recognizers'])
    sources, images, pair_jobs = {}, {}, {}
    for pair, row in rows.items():
        if row.get('skip_reason'):
            continue
        text = {k: row[k] for k in SOURCE_FIELDS}
        image = {k: row[k] for k in ('image_path', 'image_sha256', 'gui_language')}
        source_id = digest(text)
        image_id = digest([image['image_sha256'], image['gui_language']])
        sources[source_id] = text
        images.setdefault(image_id, image)
        pair_jobs[pair] = (source_id, image_id)
    if scope is not None:
        scope.update(eligible_mismatches=len(pair_jobs), match_margin=config.get('match_margin'))
    tally = {**(scope or {}), 'pairs': len(rows), 'ocr_inputs': len(images), 'extraction_inputs': len(sources)}
    progress(json.dumps(tally, ensure_ascii=False), log)
    if args.plan:
        return
    code = [Path(__file__), Path(__file__).with_name('worker.py'),
            METHOD / 'gpu_ocr_inventory.py', METHOD / 'ocr_inventory.py', METHOD / 'two_stage_v2/legacy.py',
            ROOT / '01_code/src/mpr_crosslocale/methods/selective_alignment/rewriter.py',
            ROOT / '01_code/src/mpr_crosslocale/methods/selective_alignment/schemas.py']
    if args.release_root:
        code += [Path(__file__).with_name('release.py')]
        code += [ROOT / '01_code/src/mpr_crosslocale/data' / name for name in
                 ('build_manifest.py', 'cross_locale_sampling.py', 'options.py')]
    manifest = {'config': config, 'inputs_sha256': digest(rows), 'code': {str(p.relative_to(ROOT)): file_sha(p) for p in code}}
    path = out / 'manifest.json'
    if path.exists() and read_json(path) != manifest:
        raise ValueError('Inputs or the frozen method changed. Use a new output directory.')
    atomic_text(path, json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    for key in ('HUGGINGFACE_HUB_CACHE', 'TRANSFORMERS_CACHE'):
        os.environ.pop(key, None)
    offline = '0' if args.download else '1'
    os.environ.update(environment(cache), HF_HUB_OFFLINE=offline, TRANSFORMERS_OFFLINE=offline)
    with journal(out) as db:
        for stage, jobs in (('ocr', images), ('extract', sources)):
            saved = records(db, stage + '_input')
            if saved and saved != jobs:
                raise ValueError(f'The saved {stage} input list differs')
            if not saved:
                save(db, stage + '_input', jobs)
        if jobs := pending(db, 'ocr'):
            model_dir = cache / config['ocr']['model_dir']
            prepare_ocr(ocr_config(config, model_dir, {r['gui_language'] for r in jobs.values()}), args.download)
            run_worker('ocr', out, lock_fd, args.ocr_python.absolute(), log, resource=model_dir)
        if pending(db, 'extract'):
            snapshot = model_snapshot(config['extractor'], cache, args.download)
            run_worker('extract', out, lock_fd, sys.executable, log, resource=snapshot)
        ocr, names = records(db, 'ocr'), records(db, 'extract')
        if ocr.keys() != images.keys() or names.keys() != sources.keys():
            raise ValueError('OCR or extraction did not cover the prepared inputs')
        edited = records(db, 'match')
        if not edited:
            progress(f'Localizing {len(pair_jobs)} language-mismatch pairs', log)
            edited = localize(rows, pair_jobs, ocr, names, config,
                              lambda: model_snapshot(config['embedding'], cache, args.download))
            edited.update({p: {'question_stem': row['question_stem'], 'question': row['question_raw'],
                               'edits': [], 'abstentions': {}}
                           for p, row in rows.items() if row.get('skip_reason')})
            save(db, 'match', edited)
        if edited.keys() != rows.keys():
            raise ValueError('The saved localized inputs have incomplete coverage')
        if args.edit_only:
            publish(out, rows, images, sources, db, edit_only=True, scope=scope)
            progress(f'Wrote {len(rows)} rows to {out / "localized_questions.jsonl.gz"}', log)
            return
        solve_jobs = {p: {'image_path': rows[p]['image_path'], 'question': edited[p]['question']} for p in rows}
        saved = records(db, 'solve_input')
        if saved and saved != solve_jobs:
            raise ValueError('The saved solver inputs differ')
        if not saved:
            save(db, 'solve_input', solve_jobs)
        if pending(db, 'solve'):
            spec = config['solver']
            snapshot = model_snapshot(spec['model'], cache, args.download)
            run_worker('solve', out, lock_fd, sys.executable, log, resource=snapshot,
                       source=solver_source(out, spec))
        publish(out, rows, images, sources, db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--input', type=Path, help='Original MCQ JSONL or JSONL.gz')
    source.add_argument('--release-root', type=Path, help='MPR-GUI release with images and qas directories')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--data-root', type=Path, default=ROOT, help='Root for screenshot paths')
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--ocr-python', type=Path, default=ROOT / '.venv-ocr-gpu/bin/python')
    parser.add_argument('--download', action='store_true', help='Fill missing pinned model files in the personal cache')
    parser.add_argument('--edit-only', action='store_true', help='Write the prepared MCQs without loading a solver')
    parser.add_argument('--margin', type=float, help='Required LaBSE score gap between the top two OCR candidates')
    parser.add_argument('--plan', action='store_true', help='Validate inputs and count work without loading models')
    args = parser.parse_args()
    if args.margin is not None and (not math.isfinite(args.margin) or not 0 <= args.margin <= 2):
        parser.error('--margin must be between 0 and 2')
    if args.release_root and not args.edit_only:
        parser.error('--release-root requires --edit-only')
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / '.run.lock').open('a') as lock, (args.out / 'run.log').open('a', buffering=1) as log:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, 'A run already owns this output directory.\n')
        run(args, log, lock.fileno())
    if not args.plan:
        print(args.out.resolve() / 'summary.json')


if __name__ == '__main__':
    main()
