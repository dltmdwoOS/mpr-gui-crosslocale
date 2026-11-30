"""Adapt the six single-image MPR-GUI evaluation dimensions to stem editing."""

from collections import Counter
from pathlib import Path

from mpr_crosslocale.data.build_manifest import build_manifest
from mpr_crosslocale.data.cross_locale_sampling import build_cross_locale_plan, build_language_pairs
from mpr_crosslocale.data.validate_release import DIMENSION_FILES, LANGUAGES

from .pipeline import LETTERS, file_sha, read_json

CORE = ('wf', 'wi', 'au', 'ap', 'ael', 'rel')


def load_release(root):
    root = root.resolve()
    expected = {f'{DIMENSION_FILES[dim]}_{lang}.jsonl' for dim in CORE for lang in LANGUAGES}
    missing = sorted(expected - {p.name for p in (root / 'qas').glob('*.jsonl')})
    if missing:
        raise ValueError(f'Core release QA files missing under {root}: {", ".join(missing)}')
    sources = [r for r in build_manifest(root) if r['dimension'] in CORE]
    if len({(r['parallel_id'], r['language']) for r in sources}) != len(sources):
        raise ValueError('Duplicate item-language records in the release')
    plan = build_cross_locale_plan(sources, build_language_pairs(None, None), set(CORE), None,
                                   'semantic_items', seed=0)
    if plan.missing:
        raise ValueError(f'The core release has {len(plan.missing)} missing language pairs')
    lock_path = root / 'CORE_IMAGES_SHA256.json'
    image_lock = read_json(lock_path) if lock_path.is_file() else None
    hashes, rows = {}, {}
    image_root = root / 'images'
    for row in plan.rows:
        if len(row['image_paths']) != 1:
            raise ValueError(f'Expected one screenshot for {row["input_id"]}')
        path = Path(row['image_paths'][0]).resolve()
        if not path.is_relative_to(image_root) or not path.is_file():
            raise FileNotFoundError(f'Expected a screenshot under {image_root}: {path}')
        if path not in hashes:
            sha = file_sha(path)
            if image_lock is not None and image_lock.get(path.relative_to(image_root).as_posix()) != sha:
                raise ValueError(f'Release screenshot checksum differs at {path}')
            hashes[path] = sha
        stem, options = row['question_stem'], row['options']
        valid = stem and set(options) == set(LETTERS) and all(options.values())
        skip_reason = 'same_language' if row['matched'] else None if valid else 'unsupported_mcq'
        rows[row['input_id']] = {
            'parallel_id': row['parallel_id'], 'dimension': row['dimension'],
            'source_language': row['question_language'], 'gui_language': row['gui_language'],
            'question_stem': stem, 'question_raw': row['question_raw'], 'options': options,
            'option_order': row['option_order'], 'gold_answer': row['gold_label'],
            'image_path': str(path), 'image_sha256': hashes[path], 'skip_reason': skip_reason,
        }
    scope = {'semantic_items': plan.n_semantic_items,
             'pairs_by_dimension': dict(Counter(r['dimension'] for r in rows.values())),
             'passthrough_by_reason': dict(Counter(r['skip_reason'] for r in rows.values() if r['skip_reason']))}
    return rows, scope
