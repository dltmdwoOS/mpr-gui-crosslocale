"""Run the full six-language inventory comparison followed by the embedding comparison."""
import argparse
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback

from . import archive as a
from .component_benchmark import BASELINE, DEFAULT, SPECS
from .component_ocr import FILES, V6
from .embedding_study import DEFAULT as EMBEDDING, PREVIOUS, Transcript, load
from .launch import CACHE, HF_CACHE, HOME_DIR, MODULE, image_manifest, setup_environment
from .redesign import exclusive
from .redesign_score import P1

V6_PYTHON = CACHE / 'venvs/mpr-ocr-v6/bin/mpr-python'
OCR_ARMS = {'easyocr_6lang': 'easyocr', 'ppocrv6_v5_th_ru': 'ppocrv6'}


def child(python, module, args, log):
    subprocess.run([str(python), '-u', '-m', MODULE + module, *map(str, args)], cwd=a.ROOT,
                   env={**os.environ, 'PYTHONPATH': str(a.ROOT / '01_code/src')}, check=True,
                   stdout=log, stderr=subprocess.STDOUT)


def missing_weight_budget():
    def missing(model, revision, files):
        snapshot = HF_CACHE / ('models--' + model.replace('/', '--')) / 'snapshots' / revision
        return any(not (snapshot / name).is_file() for name in files)

    needed = 0.
    weights = {
        'labse': (1.78, ('model.safetensors', '2_Dense/model.safetensors', 'tokenizer.json')),
        'e5': (1.06, ('model.safetensors', 'tokenizer.json')),
        'bge_m3': (2.14, ('pytorch_model.bin', 'tokenizer.json')),
    }
    for name, (size, files) in weights.items():
        spec = SPECS[name]
        if missing(spec['model_id'], spec['revision'], files):
            needed += size
    for kind, (name, revision) in V6.items():
        if missing('PaddlePaddle/' + name, revision, FILES):
            needed += .06 if kind == 'det' else .08
    return needed


def completed_comparison(out):
    complete = out / 'COMPLETE.json'
    if not complete.is_file():
        return False
    ocr = out / 'ocr_coverage.json'
    counts = load(ocr)['models']
    if not any(counts[arm]['inventory']['counts'].get('failed', 0) for arm in (BASELINE, *OCR_ARMS)):
        return True
    preserved = {complete: out / 'COMPLETE_with_failed_ocr.json',
                 ocr: out / 'ocr_coverage_with_failed_inputs.json'}
    if any(p.exists() for p in preserved.values()):
        raise ValueError('A previously preserved OCR failure report already exists')
    for source, destination in preserved.items():
        source.rename(destination)
    print('Preserved the previous reports and invalidated completion due to OCR input failures.', flush=True)
    return False


def run(out, plan_only, log):
    rows = a.inputs('main')
    images = image_manifest(rows.values(), a.ROOT)
    missing_images = sum(not p.is_file() for p in images)
    missing_hf = missing_weight_budget()
    free = shutil.disk_usage(HF_CACHE).free / 2**30
    print(f'Hub cache {HF_CACHE}. Free {free:.1f} GiB; pinned HF downloads at most {missing_hf:.2f} GiB.', flush=True)
    print(f'{len(rows)} development pairs, {len(images) - missing_images}/{len(images)} images available.', flush=True)
    if not V6_PYTHON.is_file():
        raise FileNotFoundError(f'Install the dedicated PP-OCRv6 environment at {V6_PYTHON.parent.parent}')
    offline = {**os.environ, 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
               'PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK': 'True'}
    subprocess.run([sys.executable, '-c',
                    'import easyocr, scipy; print("EasyOCR", easyocr.__version__, "SciPy", scipy.__version__)'],
                   check=True, env=offline, stdout=log, stderr=subprocess.STDOUT)
    print(f'PaddleOCR v6 environment {V6_PYTHON}', flush=True)
    subprocess.run([str(V6_PYTHON), '-c',
                    'import torch; from paddleocr import PaddleOCR; '
                    'from importlib.metadata import version; '
                    'print("PaddleOCR", version("paddleocr"), "PaddleX", version("paddlex"))'],
                   check=True, env=offline, stdout=log, stderr=subprocess.STDOUT)
    if plan_only:
        for arm, backend in OCR_ARMS.items():
            child(V6_PYTHON if backend == 'ppocrv6' else sys.executable, 'component_ocr',
                  [backend, '--plan', '--out', out / arm], log)
        return
    if completed_comparison(out):
        print(f'Already complete: {out / "COMPLETE.json"}', flush=True)
        return
    # Include EasyOCR model files, a temporary archive and the benchmark's small vector outputs.
    if free < missing_hf + .75:
        raise RuntimeError('Insufficient free space for the remaining model files and experiment outputs')

    definitions = []
    with ExitStack() as locks:
        for path in (EMBEDDING, PREVIOUS, P1):
            locks.enter_context(exclusive(path / '.run.lock', wait=True))
        for arm, backend in OCR_ARMS.items():
            print(f'OCR {arm}', flush=True)
            child(V6_PYTHON if backend == 'ppocrv6' else sys.executable, 'component_ocr',
                  [backend, '--download', '--out', out / arm], log)
            definitions.extend(('--inventory', f'{arm}={out / arm / "inventories.jsonl.gz"}'))

    print('Comparing full six-language OCR inventories', flush=True)
    child(sys.executable, 'component_benchmark', ['ocr', '--out', out, *definitions], log)
    ocr = load(out / 'ocr_coverage.json')
    eligible = (BASELINE, *OCR_ARMS)
    for arm in eligible:
        item = ocr['models'][arm]
        if (item['inventory']['images'] != len(images) or item['paired']['n_pairs'] != ocr['required']
                or item['inventory']['counts'].get('failed', 0)):
            raise ValueError(f'Incomplete six-language coverage in {arm}')
    scores = {k: ocr['models'][k]['paired']['correct'][0] for k in eligible}
    best_ocr = max(eligible, key=scores.get)
    print(f'OCR coverage selection {best_ocr}: {scores[best_ocr]}/{ocr["required"]}', flush=True)

    results = {}
    for arm in dict.fromkeys((BASELINE, best_ocr)):
        output = out / f'embedding_{arm}_{"_".join(SPECS)}.json'
        if not output.is_file():
            print(f'Embedding benchmark on {arm}', flush=True)
            child(sys.executable, 'component_benchmark',
                  ['embedding', '--download', '--out', out, '--use-inventory', arm, *definitions], log)
        ranking = load(output)
        counts = {name: rank['by_gui_language']['all']['top1'] for name, rank in ranking['ranking'].items()}
        best_encoder = max(SPECS, key=counts.get)
        results[arm] = {'encoder': best_encoder, 'top1_counts': counts,
                        'available': ranking['paired_conditional_top1']['n_pairs'],
                        'file': str(output)}
    a.write_json(out / 'COMPLETE.json', {'archive': a.ARCHIVE, 'ocr': best_ocr, 'ocr_hits': scores,
                 'required': ocr['required'], 'embedding': results})
    print(out / 'COMPLETE.json', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--plan', action='store_true')
    group.add_argument('--run', action='store_true')
    p.add_argument('--out', type=Path, default=DEFAULT)
    args = p.parse_args()
    setup_environment()
    os.environ['PYTHONNOUSERSITE'] = '1'
    out = args.out.resolve()
    if not out.is_relative_to(HOME_DIR):
        p.error('Use a personal workspace output directory')
    with exclusive(out / '.run.lock'), (out / 'run.log').open('a', encoding='utf-8', buffering=1) as log:
        with redirect_stdout(Transcript(sys.stdout, log)), redirect_stderr(Transcript(sys.stderr, log)):
            try:
                run(out, args.plan, log)
            except (Exception, KeyboardInterrupt):
                traceback.print_exc()
                return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
