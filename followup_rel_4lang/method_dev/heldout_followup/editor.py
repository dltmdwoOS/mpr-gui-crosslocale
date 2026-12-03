"""Shared editor controls for the six-language follow-up."""
from contextlib import contextmanager
import json
from pathlib import Path
from unittest.mock import patch

from mpr_crosslocale.methods.selective_alignment import schemas
from mpr_crosslocale.methods.selective_alignment.referent_extractor import resolve_referents
from followup_rel_4lang.method_dev import editor_matrix as matrix, stem_refinement_2x2 as refinement

from . import archive as a

LANGUAGES = ('en', 'zh', 'th', 'ru', 'fr', 'ja')
QWEN = {'model_id': 'Qwen/Qwen3-8B', 'revision': '47719a242beab8f9aecc40ce3928b034dd5dd559', 'family': 'text'}
GEMMA = {'model_id': 'mlx-community/gemma-3-12b-it-4bit', 'revision': '86cc6a8dedbc456dd0e4af01a9d09f396f77e558'}
VALIDATOR = 'unique-substring-occurrence-v1'


def resolve_normalized(row, raw):
    data = json.loads(raw)
    if isinstance(data, dict) and isinstance(data.get('referents'), list):
        src = schemas.fields(row)
        for entry in data['referents']:
            if not isinstance(entry, dict) or not isinstance(entry.get('field'), str):
                continue
            field, text, occurrence = entry['field'], entry.get('text'), entry.get('occurrence')
            if (field in src and isinstance(text, str) and text and type(occurrence) is int and
                    occurrence > 0 and src[field].count(text) == 1):
                entry['occurrence'] = 0
        raw = json.dumps(data, ensure_ascii=False)
    return resolve_referents(row, raw)


def validate_six(row):
    # Delegate to the original validator, substituting only the two language values it cannot accept.
    schemas.validate_input({**row, **{k: 'en' if row.get(k) in ('fr', 'ja') else row.get(k)
                                    for k in ('source_language', 'gui_language') if k in row}})
    return row


@contextmanager
def editor_rules(*, repair):
    with (patch.object(refinement, 'validate_input', validate_six),
          patch.object(matrix, 'validate_input', validate_six),
          patch.object(matrix.pipeline, 'validate_input', validate_six),
          patch.object(refinement, 'resolve_referents', resolve_normalized if repair else resolve_referents)):
        yield


def source_key(row):
    return schemas.digest(matrix.prompts.extraction_payload(row, stem_only=True))


def by_source(rows):
    result = {}
    for row in rows:
        result.setdefault(source_key(row), row)
    return result


def edit_row(row, inv, refs, backend, scope):
    validate_six(row)
    if inv['image_sha256'] != row['image_sha256'] or inv['gui_language'] != row['gui_language']:
        raise ValueError(f"Inventory does not match {row['pair_id']}")
    result = matrix.rewrite(row, inv, refs, backend, 'D', scope)
    output = result.pop('output')
    return {**row, 'question_stem': output['question_stem'], 'options': {k: output[k] for k in 'ABCD'},
            **result}


def local_snapshot(path, spec):
    path = Path(path).resolve()
    if path.name != spec['revision'] or not (path / 'config.json').is_file():
        raise ValueError(f'Use an existing local snapshot directory ending in {spec["revision"]}')
    return path


def qwen_backend(snapshot, cache):
    from followup_rel_4lang.method_dev.editor_matrix_backend import TextEditor

    config = {'seed': 42, 'min_free_gpu_gib': 18, 'max_input_tokens': 4096, 'output_tokens': matrix.LIMITS,
              'models': {'text': {**QWEN, 'path': str(local_snapshot(snapshot, QWEN))}}}
    return TextEditor(config, a.ROOT, cache, 'L')


def write_jsonl(handle, value):
    handle.write(json.dumps(value, ensure_ascii=False, separators=(',', ':')) + '\n')
