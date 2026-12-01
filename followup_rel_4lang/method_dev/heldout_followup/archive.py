"""Read pinned experiment artifacts directly from Git without a second checkout."""
from contextlib import contextmanager
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
ARCHIVE = 'e312f66fd906d40cb456f36c24887cb3caa161d9'
BASE = 'followup_20261115_20261128'
FIXED = BASE + '/method_6lang_fixedL_20261125'
PREP = FIXED + '/heldout_prep'
EDIT = FIXED + '/results/heldout/edit_x/edit_L'
DATA = BASE + '/followup_rel_6lang/data/rel_all_366'
REL6_BUNDLE = BASE + '/model_expansion_20261116/qwen3_8b_frja/addon/followup_rel_6lang/bundle_manifest.json'
ARTIFACTS = ROOT / 'followup_rel_4lang/method_dev/artifacts'
SOLVERS = ('qwen3_vl_8b', 'qwen3_vl_4b', 'uitars_15_7b', 'internvl35_8b',
           'internvl35_4b', 'internvl25_8b', 'minicpm_v45')


def output_dir(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False)
    return path


def write_json(path, value):
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def json_lines(stream):
    return (json.loads(line) for line in stream if line.strip())


def index(rows, key):
    result = {}
    for row in rows:
        k = key(row)
        if k in result:
            raise ValueError(f'Duplicate row: {k!r}')
        result[k] = row
    return result


def git(*args):
    return subprocess.check_output(('git', '-C', str(ROOT), *args))


def git_json(path, ref=ARCHIVE):
    return json.loads(git('show', f'{ref}:{path}'))


@contextmanager
def git_stream(path, ref=ARCHIVE):
    with subprocess.Popen(('git', '-C', str(ROOT), 'show', f'{ref}:{path}'), stdout=subprocess.PIPE) as proc:
        try:
            yield proc.stdout
        except BaseException:
            proc.terminate()
            raise
        else:
            proc.stdout.close()
            if proc.wait() != 0:
                raise RuntimeError(f'Cannot read {ref}:{path}')


@contextmanager
def rows_from_git(path, ref=ARCHIVE):
    with git_stream(path, ref) as stream:
        if path.endswith('.gz'):
            with gzip.GzipFile(fileobj=stream) as reader:
                yield json_lines(reader)
        else:
            yield json_lines(stream)


def local_rows(path):
    return gzip.open(path, 'rt', encoding='utf-8') if path.suffix == '.gz' else path.open(encoding='utf-8')


def sha256_stream(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def locked_input_hash(path):
    with git_stream(path) as stream, gzip.GzipFile(fileobj=stream) as content:
        return sha256_stream(content)


def held_path(model, arm):
    return f'{FIXED}/results/heldout/{model}/x/followup_rel_6lang/results/heldout_{model}/{arm}/full'


def inputs(split):
    path = PREP + '/heldout_inputs.jsonl.gz' if split == 'heldout' else FIXED + '/package/method6_inputs.jsonl.gz'
    with rows_from_git(path) as rows:
        result = index(rows, lambda r: r['pair_id'])
    if len(result) != (6200 if split == 'heldout' else 4740):
        raise ValueError(f'Unexpected number of {split} pairs')
    return result


def inventories(split):
    path = EDIT.rsplit('/', 1)[0] + '/logs/inventories_heldout.jsonl.gz'
    if split == 'main':
        path = FIXED + '/package/inventories6_B.jsonl.gz'
    with rows_from_git(path) as rows:
        return index(({k: r[k] for k in ('image_sha256', 'gui_language', 'visible_strings', 'status')}
                      for r in rows), lambda r: r['image_sha256'])


def text_hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()
