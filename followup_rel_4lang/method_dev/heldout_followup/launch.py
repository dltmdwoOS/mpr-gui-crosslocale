"""One-command B200 execution for a matched P1 and a Qwen/Gemma P2 comparison."""
import argparse
from contextlib import contextmanager, nullcontext
import fcntl
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time
from types import SimpleNamespace
from urllib.parse import urlparse
from urllib.request import urlopen

from . import archive as a
from .editor import QWEN, write_jsonl
from .gemma_cuda import GEMMA_CUDA
from .pilot import prepare, read_bundle
from .repair import verify_contract

HOME_DIR = Path('/home/jovyan/seungjae')
CACHE = HOME_DIR / '.cache'
HF_ROOT = CACHE / 'huggingface'
HF_CACHE = HF_ROOT / 'hub'
MODULE = 'followup_rel_4lang.method_dev.heldout_followup.'
T_PATH = {'heldout': a.PREP + '/package/solve_addon_H/followup_rel_6lang/method6/source/heldout_T.jsonl.gz',
          'main': a.BASE + '/model_expansion_20261116/vast4090b_frja/addon/followup_rel_6lang/b2_frja/'
          'expA6_all6_inputs/T_gemma_conditions.jsonl.gz'}
MAIN_O = a.FIXED + '/package/solve_addon_L/followup_rel_6lang/method6/source/rstem6_conditions.jsonl.gz'
MODEL_PATTERNS = ['*.safetensors', '*.json', '*.model', '*.txt', '*.jinja', '*.tiktoken']


def setup_environment():
    os.environ.pop('TRANSFORMERS_CACHE', None)
    os.environ.update(XDG_CACHE_HOME=str(CACHE), HF_HOME=str(HF_ROOT), HF_HUB_CACHE=str(HF_CACHE),
                      HUGGINGFACE_HUB_CACHE=str(HF_CACHE),
                      TORCH_HOME=str(CACHE / 'torch'), PIP_CACHE_DIR=str(CACHE / 'pip'),
                      OMP_NUM_THREADS='3', MKL_NUM_THREADS='3', OPENBLAS_NUM_THREADS='3',
                      TOKENIZERS_PARALLELISM='false', PYTHONDONTWRITEBYTECODE='1', HF_HUB_DISABLE_XET='1')


def launch_child(module, args, solver_src=None, log=None):
    paths = [str(a.ROOT / '01_code/src')]
    if solver_src:
        paths.insert(0, str(solver_src))
    env = {**os.environ, 'PYTHONPATH': os.pathsep.join(paths), 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1'}
    subprocess.run([sys.executable, '-m', MODULE + module, *map(str, args)], cwd=a.ROOT, env=env, check=True,
                   stdout=log, stderr=subprocess.STDOUT if log is not None else None)


def check_runtime():
    # Exit this short process before loading any of the experiment models.
    subprocess.run([sys.executable, '-c', """
import torch, numpy, qwen_vl_utils, accelerate, huggingface_hub
from transformers import Gemma3ForConditionalGeneration, Qwen3VLForConditionalGeneration
if not torch.cuda.is_available():
    raise RuntimeError('CUDA is unavailable')
free, _ = torch.cuda.mem_get_info()
if free < 32 * 2**30:
    raise RuntimeError(f'Gemma BF16 needs 32 GiB free, observed {free / 2**30:.1f} GiB')
print(torch.cuda.get_device_name(0), f'{free / 2**30:.1f} GiB free', flush=True)
"""], cwd=a.ROOT, check=True)


def corpus(split, limit):
    rows = a.inputs(split)
    if limit is None:
        return rows
    selected = set(sorted({r['parallel_id'] for r in rows.values()})[:limit])
    return {k: row for k, row in rows.items() if row['parallel_id'] in selected}


def write_bundle(path, split, rows):
    if path.exists():
        saved, _ = read_bundle(path)
        if saved['rows'] != list(rows.values()):
            raise ValueError(f'Existing bundle is from another selection: {path}')
        return
    inv = a.inventories(split)
    value = {'archive': a.ARCHIVE, 'name': 'main-all' if split == 'main' else 'heldout',
             'rows': list(rows.values()), 'inventories': [inv[k] for k in sorted({r['image_sha256'] for r in rows.values()})]}
    temporary = path.with_suffix('.partial.gz')
    with gzip.open(temporary, 'wt', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, separators=(',', ':'))
    temporary.replace(path)


def controls(dest, split, base):
    path = (a.PREP + '/heldout_labels_PRIVATE.jsonl') if split == 'heldout' else MAIN_O
    with a.rows_from_git(path) as stream:
        labels = a.index((r for r in stream if r.get('condition', 'O') == 'O' and r['pair_id'] in base),
                         lambda r: r['pair_id'])
    with a.rows_from_git(T_PATH[split]) as stream:
        translated = a.index((r for r in stream if r['pair_id'] in base), lambda r: r['pair_id'])
    if labels.keys() != base.keys() or translated.keys() != base.keys():
        raise ValueError(f'Missing O/T coverage for {split}')
    tmp = dest.with_suffix('.partial.gz')
    with gzip.open(tmp, 'wt', encoding='utf-8') as file:
        for key, row in base.items():
            tr, gold = translated[key], labels[key]['gold_answer']
            original_text = row['question_stem'] + ' ' + ' '.join(f'{k}: {row["options"][k]}' for k in 'ABCD')
            if (gold not in 'ABCD' or len(gold) != 1 or tr['gold_answer'] != gold or
                    tr['image_sha256'] != row['image_sha256'] or tr['parallel_id'] != row['parallel_id'] or
                    (split == 'main' and labels[key]['question'] != original_text)):
                raise ValueError(f'Frozen O/T identity mismatch at {key}')
            write_jsonl(file, {'pair_id': key, 'gold_answer': gold, 'O': original_text, 'T': tr['question']})
    tmp.replace(dest)


def image_manifest(rows, data_root):
    source = a.git_json(a.REL6_BUNDLE)
    manifest = {r['path']: r for r in source['images']}
    images = {}
    for row in rows:
        relative = row['image_path']
        target = (data_root / relative).resolve()
        meta = manifest.get(relative.split('/', 1)[1])
        if not target.is_relative_to(data_root) or not meta or row['image_sha256'] != meta['sha256']:
            raise ValueError(f'Image path/hash is not locked: {relative}')
        images[target] = meta
    return images


def ensure_images(images):
    for path, meta in images.items():
        if not path.is_file():
            location = urlparse(meta['url'])
            if location.scheme != 'https' or location.netloc != 'huggingface.co':
                raise ValueError(f'Unexpected URL in the pinned image manifest: {path.name}')
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(path.suffix + '.mpr-part')
            for attempt in range(3):
                try:
                    with urlopen(meta['url'], timeout=60) as response, temp.open('wb') as file:
                        shutil.copyfileobj(response, file)
                    with temp.open('rb') as file:
                        if a.sha256_stream(file) != meta['sha256']:
                            raise ValueError(f'Downloaded image hash differs: {path.name}')
                    temp.replace(path)
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
        else:
            with path.open('rb') as file:
                if a.sha256_stream(file) != meta['sha256']:
                    raise ValueError(f'Existing image hash differs: {path}')


def complete_snapshot(path):
    if not (path / 'config.json').is_file() or not any((path / k).is_file() for k in ('tokenizer.json', 'tokenizer.model')):
        return False
    if (path / 'model.safetensors').is_file():
        return True
    index = path / 'model.safetensors.index.json'
    if not index.is_file():
        return False
    files = set(json.loads(index.read_text(encoding='utf-8'))['weight_map'].values())
    return bool(files) and all((path / name).is_file() for name in files)


@contextmanager
def staged_model(spec, stage_root, space_needed_gib, *, patterns=MODEL_PATTERNS, required=(), headroom_gib=8):
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    def complete(path):
        return complete_snapshot(path) and all((path / name).is_file() for name in required)

    kwargs = {'repo_id': spec['model_id'], 'revision': spec['revision'], 'allow_patterns': patterns,
              'cache_dir': HF_CACHE,
              'max_workers': 3}
    try:
        cached = Path(snapshot_download(**kwargs, local_files_only=True))
    except LocalEntryNotFoundError:
        cached = None
    if cached is not None and complete(cached):
        yield cached
        return
    # Older experiment paths remain readable for completed snapshots. New writes use one Hub cache.
    model_folder = 'models--' + spec['model_id'].replace('/', '--')
    legacy = stage_root / model_folder / 'snapshots' / spec['revision']
    owner = stage_root / 'owner.json'
    if (legacy.resolve().is_relative_to(CACHE) and owner.is_file() and
            json.loads(owner.read_text(encoding='utf-8')) ==
            {'uid': os.getuid(), 'model': spec['model_id'], 'revision': spec['revision']} and complete(legacy)):
        yield legacy
        return
    HF_CACHE.mkdir(parents=True, exist_ok=True)
    incomplete = sum(p.stat().st_size for p in (HF_CACHE / model_folder / 'blobs').glob('*.incomplete'))
    if shutil.disk_usage(HF_CACHE).free + incomplete < (space_needed_gib + headroom_gib) * 2**30:
        raise RuntimeError(f'Not enough workspace storage for {spec["model_id"]} '
                           f'({space_needed_gib + headroom_gib:g} GiB required)')
    print('Downloading to the personal Hub cache', spec['model_id'], spec['revision'], flush=True)
    snapshot = Path(snapshot_download(**kwargs))
    if not complete(snapshot):
        raise ValueError(f'Snapshot remains incomplete: {spec["model_id"]}')
    yield snapshot


def prepare_solver_source(dest):
    if not dest.is_dir():
        dest.mkdir(parents=True)
        content = a.git('archive', '666440011f538cd9336794c9965429de640843c3', '01_code/src')
        with tarfile.open(fileobj=io.BytesIO(content)) as archive:
            archive.extractall(dest, filter='data')
    return dest


def editing_run(backend, work, snapshot, cache, mock):
    for job in work:
        folder = job['out']
        args = ['edit', '--bundle', job['bundle'], '--backend', 'mock' if mock else backend,
                '--out', folder, '--cache', cache]
        if snapshot:
            args.extend(('--snapshot', snapshot))
        if job.get('strict'):
            args.append('--strict-occurrence')
        if job.get('extraction_only'):
            args.append('--extraction-only')
        launch_child('pilot', args)


def editor_job(bundle, out, strict=False, extraction_only=False):
    return {'bundle': bundle, 'out': out, 'strict': strict, 'extraction_only': extraction_only}


def make_groups(out, p1, p2, compare_heldout):
    qwen, gemma, heldout_gemma, comparisons, groups = [], [], [], [], []
    def add(name, bundle, ot, editors, contrasts, strict=False):
        groups.append({'name': name, 'bundle': str(bundle), 'controls': str(ot),
                       'editors': {k: str(v) for k, v in editors.items()}, 'comparisons': contrasts})
        comparisons.append((bundle, tuple(editors.values()), out / 'editor_metrics' / name, strict))

    def contrasts(arm, baseline):
        return [[f'{arm}_{scope}', f'{baseline}_{scope}'] for scope in 'SH'] + [
            [f'{arm}_{scope}', control] for scope in 'SH' for control in ('O', 'T')]

    for split in ('heldout', 'main'):
        folder = out / 'p1' / split
        bundle, ot = folder / 'input.json.gz', folder / 'controls.jsonl.gz'
        write_bundle(bundle, split, p1[split])
        controls(ot, split, p1[split])
        q0, q1 = folder / 'strict', folder / 'repaired'
        qwen.extend((editor_job(bundle, q0, strict=True), editor_job(bundle, q1)))
        add('p1_' + split, bundle, ot, {'Q0': q0, 'Q1': q1},
            contrasts('Q1', 'Q0'), strict=True)
        if split == 'heldout' and compare_heldout:
            g = out / 'p2' / 'heldout' / 'gemma'
            heldout_gemma.append(editor_job(bundle, g))
            add('p2_heldout', bundle, ot, {'Q1': q1, 'G1': g}, contrasts('G1', 'Q1'))
    bundle, stress = p2 / 'pilot.json.gz', p2 / 'stress.json.gz'
    q, g = out / 'p2' / 'qwen', out / 'p2' / 'gemma'
    p2_rows, _ = read_bundle(bundle)
    ot = p2 / 'controls.jsonl.gz'
    controls(ot, 'main', {r['pair_id']: r for r in p2_rows['rows']})
    qwen.extend((editor_job(bundle, q), editor_job(stress, q / 'stress', extraction_only=True)))
    gemma.extend((editor_job(bundle, g), editor_job(stress, g / 'stress', extraction_only=True)))
    add('p2_development', bundle, ot, {'Q1': q, 'G1': g}, contrasts('G1', 'Q1'))
    comparisons.append((stress, (q / 'stress', g / 'stress'), out / 'editor_metrics' / 'p2_stress', False))
    return qwen, gemma, heldout_gemma, comparisons, groups


def editor_metrics(comparisons):
    for bundle, runs, dest, strict in comparisons:
        if (dest / 'comparison.json').exists():
            continue
        metrics = ['compare', '--bundle', bundle, '--runs', *runs, '--out', dest]
        launch_child('pilot', [*metrics, '--include-strict'] if strict else metrics)


def execute(args, p1, images, identity):
    out = args.out
    lock = out / 'experiment.json'
    if lock.exists() and json.loads(lock.read_text(encoding='utf-8')) != identity:
        raise ValueError('Output belongs to a different experiment. Use a new --out.')
    if not lock.exists() and any(p.name != '.run.lock' for p in out.iterdir()):
        raise ValueError('Use an empty output directory to start a new experiment.')
    a.write_json(lock, identity)
    if (out / 'COMPLETE.json').exists():
        print(f'Completed results at {out}')
        return
    if not args.mock:
        check_runtime()
        from huggingface_hub import get_hf_file_metadata, hf_hub_url
        from huggingface_hub.errors import GatedRepoError
        try:
            get_hf_file_metadata(hf_hub_url(GEMMA_CUDA['model_id'], 'config.json', revision=GEMMA_CUDA['revision']))
        except GatedRepoError as exc:
            raise RuntimeError('Accept the Gemma license on Hugging Face and authenticate with hf auth login') from exc
    bundle_dir = out / 'bundles' / 'p2'
    if not (bundle_dir / 'protocol.json').is_file():
        if bundle_dir.exists():
            raise ValueError(f'Incomplete bundle preparation at {bundle_dir}')
        prepare(SimpleNamespace(items=args.p2_items, out=bundle_dir))
    for split in p1:
        (out / 'p1' / split).mkdir(parents=True, exist_ok=True)
    qwen_jobs, gemma_jobs, heldout_gemma, comparisons, groups = make_groups(out, p1, bundle_dir, args.p2_heldout)
    groups_file = out / 'solver_groups.json'
    a.write_json(groups_file, groups)
    if not args.mock:
        ensure_images(images)
    stage_base = CACHE / 'mpr-p1p2-stages' / a.text_hash(str(out))[:20]
    pilot_metrics = [report for report in comparisons if report[2].name in ('p2_development', 'p2_stress')]
    for backend, jobs, spec, weight_gib in [('qwen', qwen_jobs, QWEN, 17), ('gemma-cuda', gemma_jobs, GEMMA_CUDA, 25)]:
        extra = heldout_gemma if backend == 'gemma-cuda' else []
        if all((job['out'] / 'complete.json').exists() for job in jobs + extra):
            continue
        cache = out / 'editor_cache' / backend
        weights = nullcontext(None) if args.mock else staged_model(spec, stage_base / backend, weight_gib)
        with weights as snapshot:
            editing_run(backend, jobs, snapshot, cache, args.mock)
            if backend == 'gemma-cuda':
                editor_metrics(pilot_metrics)
            editing_run(backend, extra, snapshot, cache, args.mock)
    editor_metrics(comparisons)
    solver_args = ['--groups', groups_file, '--out', out / 'solver', '--solver', args.solver, '--data-root', args.data_root]
    solver_src = prepare_solver_source(out / 'solver_source')
    if args.mock:
        launch_child('matched_solver', [*solver_args, '--mock'], solver_src)
    else:
        with staged_model(identity['solver'], stage_base / args.solver, 18 if args.solver.endswith('_8b') else 10) as snap:
            launch_child('matched_solver', [*solver_args, '--snapshot', snap], solver_src)
    a.write_json(out / 'COMPLETE.json', {'editor_metrics': 'editor_metrics/', 'solver_metrics': 'solver/', 'plan': identity})
    print(f'Completed results at {out}', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--data-root', type=Path, default=a.ROOT)
    p.add_argument('--solver', choices=('qwen3_vl_8b', 'qwen3_vl_4b'), default='qwen3_vl_8b')
    p.add_argument('--p1-items', type=int, help='Optional bounded diagnostic item count per split')
    p.add_argument('--p2-items', type=int, default=24)
    p.add_argument('--p2-heldout', action='store_true', help='Also execute the post-hoc P2 heldout comparison')
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--plan', action='store_true', help='Report counts offline without writing files')
    mode.add_argument('--mock', action='store_true', help='CPU pipeline check without downloads')
    mode.add_argument('--run', action='store_true', help='Execute stages and download missing pinned assets')
    args = p.parse_args()
    if not 1 <= args.p2_items <= 158 or (args.p1_items is not None and not 1 <= args.p1_items <= 158):
        p.error('Item counts must be between 1 and 158')
    if args.mock and (args.p1_items is None or args.p1_items > 3 or args.p2_items > 3):
        p.error('For the bounded CPU mock, specify --p1-items and --p2-items of at most 3')
    args.out, args.data_root = args.out.resolve(), args.data_root.resolve()
    if not args.out.is_relative_to(HOME_DIR) or not args.data_root.is_relative_to(HOME_DIR):
        p.error('Output and image paths must be inside the personal workspace')
    setup_environment()
    if args.run:
        os.environ.update(HF_HUB_OFFLINE='0', TRANSFORMERS_OFFLINE='0')
    verify_contract()
    p1 = {split: corpus(split, args.p1_items) for split in ('heldout', 'main')}
    from .diagnostics import mappings
    from .pilot import select_items
    all_main = a.inputs('main')
    picked, _ = select_items(all_main, a.inventories('main'), mappings(), args.p2_items)
    pilot_rows = [r for r in all_main.values() if r['parallel_id'] in picked]
    images = image_manifest([*p1['heldout'].values(), *p1['main'].values(), *pilot_rows], args.data_root)
    solver = a.git_json(a.held_path(args.solver, 'L') + '/run_contract.json')['model_config']
    identity = {'archive': a.ARCHIVE, 'mode': 'mock' if args.mock else 'matched-cuda',
                'qwen_editor': QWEN, 'gemma_editor': GEMMA_CUDA, 'solver': solver,
                'p1_items_per_split': args.p1_items, 'p1_pairs': {k: len(v) for k, v in p1.items()},
                'p2_items': sorted(picked), 'p2_pairs': len(pilot_rows), 'p2_heldout': args.p2_heldout,
                'data_root': str(args.data_root), 'driver_sha256': {
                    name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                    for name in ('launch.py', 'archive.py', 'editor.py', 'gemma_cuda.py', 'gemma_mlx.py', 'pilot.py',
                                 'matched_solver.py', 'statistics.py', 'diagnostics.py')}}
    if args.plan:
        missing = [m['bytes'] for path, m in images.items() if not path.is_file()]
        print(json.dumps({**identity, 'missing_images': len(missing), 'missing_image_bytes': sum(missing),
                          'solver_max_rows_before_batch_reuse': 6 * (sum(map(len, p1.values())) + len(pilot_rows) +
                                                                      (len(p1['heldout']) if args.p2_heldout else 0))}, indent=2))
        return
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / '.run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        execute(args, p1, images, identity)


if __name__ == '__main__':
    main()
