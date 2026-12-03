"""Generate only missing development inventories for EasyOCR or PP-OCRv6."""
import argparse
from contextlib import closing
import gzip
from importlib import metadata
import json
import os
from pathlib import Path
import sqlite3

from followup_rel_4lang.method_dev.ocr_inventory import reader_factory, transcribe

from . import archive as a
from .component_benchmark import BASELINE, DEFAULT, archived_easyocr
from .embedding_study import load
from .launch import CACHE, HF_CACHE, HOME_DIR, ensure_images, image_manifest, setup_environment
from .redesign import exclusive

OCR_CONFIG = a.ARTIFACTS.parent / 'configs/gpu_ocr_screen_v1.json'
V6 = {
    'det': ('PP-OCRv6_medium_det', '8e0f56fb2ef86b461d99cfc7ac5c137738985f61'),
    'rec': ('PP-OCRv6_medium_rec', 'e5a92bcbc5cc1b494628e458d267778f0704fd7c'),
}
FILES = ('inference.json', 'inference.pdiparams', 'inference.yml')


def easy_settings(device):
    config = load(OCR_CONFIG)['backends']['easyocr_cuda']
    config.update(threads=3, device=device)
    config['languages'].update(ja=['ja', 'en'], fr=['fr', 'en'])
    return config


def v6_reader(device, download):
    if device.startswith('cuda'):
        import torch

        torch.set_num_threads(3)
        if not torch.cuda.is_available():
            raise RuntimeError('PP-OCRv6 CUDA was requested but is unavailable')
    from paddleocr import PaddleOCR
    from huggingface_hub import snapshot_download

    snapshots = {}
    for key, (model, revision) in V6.items():
        path = Path(snapshot_download(repo_id='PaddlePaddle/' + model, revision=revision, allow_patterns=FILES,
                                      cache_dir=HF_CACHE, local_files_only=not download, max_workers=3))
        if not all((path / name).is_file() for name in FILES):
            raise ValueError(f'Incomplete model snapshot: {path}')
        snapshots[key] = str(path)
    engine = PaddleOCR(text_detection_model_name=V6['det'][0], text_detection_model_dir=snapshots['det'],
                       text_recognition_model_name=V6['rec'][0], text_recognition_model_dir=snapshots['rec'],
                       use_doc_orientation_classify=False, use_doc_unwarping=False,
                       use_textline_orientation=False, text_rec_score_thresh=0.0,
                       cpu_threads=3, device=device.replace('cuda', 'gpu'))

    def recognize(path):
        result, = engine.predict(path)
        return zip(result['rec_polys'], result['rec_texts'], result['rec_scores'], strict=True)

    return recognize


def run(out, args):
    rows = a.inputs('main')
    images = {r['image_sha256']: {k: r[k] for k in ('image_sha256', 'gui_language', 'image_path')}
              for r in rows.values()}
    easy = args.backend == 'easyocr'
    if easy:
        initial = archived_easyocr(images)
        config = easy_settings(args.device)
    else:
        base = a.inventories('main')
        initial = {k: r | {'query_content_exposed': False, 'engine': BASELINE}
                   for k, r in base.items() if r['gui_language'] in ('ru', 'th')}
        config = V6
    todo = set(images) - initial.keys()
    print(f'{len(images)} images; {len(initial)} retained; {len(todo)} new OCR images', flush=True)
    if args.plan:
        print({lang: sum(images[k]['gui_language'] == lang for k in todo)
               for lang in sorted({x['gui_language'] for x in images.values()})})
        return

    versions = ('easyocr', 'torch') if easy else ('paddleocr',)
    if easy and metadata.version('easyocr') != config['package_version']:
        raise ValueError('EasyOCR version differs from the four-language archive')
    contract = {'archive': a.ARCHIVE, 'configuration': config, 'device': args.device, 'backend': args.backend,
                'versions': {name: metadata.version(name) for name in versions}, 'new_images': sorted(todo)}
    contract = json.loads(json.dumps(contract))
    guard = out / 'manifest.json'
    if guard.is_file() and load(guard) != contract:
        raise ValueError('OCR contract differs. Use a new --out path.')
    a.write_json(guard, contract)
    final = out / 'inventories.jsonl.gz'
    if final.is_file():
        with a.local_rows(final) as stream:
            previous = a.index(a.json_lines(stream), lambda r: r['image_sha256'])
        if previous.keys() != images.keys():
            raise ValueError('The completed inventory does not cover the development images')
        if all(r['status'] != 'failed' for r in previous.values()):
            print(final)
            return
        print('Retrying failed OCR images from the previous run', flush=True)

    with closing(sqlite3.connect(out / 'ocr.sqlite', timeout=10)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS images (id TEXT PRIMARY KEY, value TEXT NOT NULL)')
        stored = {k: json.loads(v) for k, v in db.execute('SELECT id,value FROM images')}
        if not stored.keys() <= todo:
            raise ValueError('Unexpected images in the OCR journal')
        done = {k for k, r in stored.items() if r['status'] != 'failed'}
        todo -= done
        completed = len(initial) + len(done)
        paths = image_manifest((images[k] for k in todo), a.ROOT)
        if not args.download and any(not p.is_file() for p in paths):
            raise ValueError('Some input images are absent. Using --download allows fetching the pinned images.')
        ensure_images(paths)
        recognize = v6_reader(args.device, args.download) if todo and not easy else None
        for lang in sorted({images[k]['gui_language'] for k in todo}):
            if easy:
                engine = reader_factory(lang, config, config['model_dir'], download=args.download)

                def recognize(path):
                    return engine.readtext(path, **config['readtext'])

            for k in sorted(todo):
                if images[k]['gui_language'] != lang:
                    continue
                row = {**images[k], **transcribe(recognize, str(a.ROOT / images[k]['image_path'])),
                       'engine': args.backend, 'execution_mode': args.device}
                with db:
                    db.execute('INSERT OR REPLACE INTO images VALUES (?,?)', (k, json.dumps(row, ensure_ascii=False)))
                stored[k] = row
                if row['status'] == 'failed':
                    raise RuntimeError(f'OCR failed at {row["image_path"]}: {row["errors"]}')
                completed += 1
                if completed % 50 == 0 or completed == len(images):
                    print(f'{completed}/{len(images)} images', flush=True)
        combined = initial | stored
        if combined.keys() != images.keys() or any(r['status'] == 'failed' for r in combined.values()):
            raise ValueError('Missing or failed inventory records')
        temporary = final.with_suffix('.partial.gz')
        with gzip.open(temporary, 'wt', encoding='utf-8') as stream:
            for k in sorted(images):
                stream.write(json.dumps(combined[k], ensure_ascii=False) + '\n')
        temporary.replace(final)
    print(final)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('backend', choices=('easyocr', 'ppocrv6'))
    p.add_argument('--plan', action='store_true')
    p.add_argument('--device', choices=('cpu', 'cuda:0'), default='cuda:0')
    p.add_argument('--download', action='store_true', help='Allow pinned model/image downloads')
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    setup_environment()
    os.environ.update(HF_HUB_OFFLINE='0' if args.download else '1',
                      PADDLE_PDX_CACHE_HOME=str(CACHE / 'paddlex'),
                      PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK='True')
    out = (args.out or DEFAULT / args.backend).resolve()
    if not out.is_relative_to(HOME_DIR):
        p.error('Use a personal workspace output directory')
    with exclusive(out / '.run.lock'):
        run(out, args)


if __name__ == '__main__':
    main()
