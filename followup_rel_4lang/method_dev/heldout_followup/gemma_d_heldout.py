"""Replay the validated Gemma D protocol on all held-out pairs and score stem fidelity."""
import argparse
from collections import Counter
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import gzip
import json
import os
from pathlib import Path
import sqlite3
import sys
import traceback

from followup_rel_4lang.method_dev.editor_matrix import LIMITS

from . import archive as a
from .archived_alignment import count_match, reference_rows
from .diagnostics import mappings
from .editor import by_source, source_key, write_jsonl
from .embedding_match import inventory_labels
from .embedding_study import DEFAULT as EMBEDDING, PREVIOUS, Transcript, cached_gemma, digest, load
from .gemma_cuda import GEMMA_CUDA, GemmaCudaEditor
from .launch import CACHE, check_runtime, setup_environment
from .pilot import read_bundle
from .redesign import baseline_edits, exclusive, index_edits
from .redesign_edit import EXTRACT, MATCH, MAX_TOKENS, edit, extract, mock_backend
from .redesign_replay import Replay, replay_d, unwrap
from .redesign_score import P1, render
from .statistics import stats
from .stem_stage_audit import lm_trace, stage_comparison

DEFAULT = a.ARTIFACTS / 'gemma_d_heldout_v1'
EXTENSION = PREVIOUS / 'extension_gemma'
REPLAY = a.ARTIFACTS / 'redesign_gemma_replay_v1/gemma_edits.jsonl.gz'


def reuse_sources(rows, inv):
    original = load(PREVIOUS / 'manifest.json')
    later = load(EMBEDDING / 'manifest.json')
    prompts = load(PREVIOUS / 'prompts.json')
    if (original['archive'], original['mock'], prompts['extract'], prompts['match'],
        original['token_caps'], GEMMA_CUDA in original['editors'], load(PREVIOUS / '2_decision.json')['selected']) != (
            a.ARCHIVE, False, EXTRACT, MATCH, MAX_TOKENS, True, 'D'):
        raise ValueError('The 36-item Gemma D run has a different prompt or model contract')
    if (later['archive'], later['mock'], later['extract_prompt'], later['gemma'],
        later['extract_max_output_tokens']) != (a.ARCHIVE, False, EXTRACT, GEMMA_CUDA, MAX_TOKENS['study_extract']):
        raise ValueError('The cached extraction has a different prompt or model contract')
    here = Path(__file__).parent
    for name in ('redesign_edit.py', 'gemma_cuda.py'):
        actual = digest(here / name)
        if original['code'][name] != actual or later['code'][name] != actual:
            raise ValueError(f'The validated implementation differs at {name}')
    extension, _ = read_bundle(PREVIOUS / 'extension.json.gz')
    extension_rows = a.index(extension['rows'], lambda r: r['pair_id'])
    if any(row != rows[key] for key, row in extension_rows.items()):
        raise ValueError('The original Gemma D edit inputs differ from the held-out archive')
    if any(val != inv[val['image_sha256']] for val in extension['inventories']):
        raise ValueError('The original Gemma D OCR inventory differs from the held-out archive')
    old_records = load(EXTENSION / 'extractions.json')
    new_records = load(EMBEDDING / 'extractions.json')
    sources = by_source(rows.values())
    if old_records.keys() & new_records.keys() or (old_records.keys() | new_records.keys()) != sources.keys():
        raise ValueError('Source extraction caches do not partition all held-out stems')
    records = old_records | new_records
    audit = Counter()
    for key, row in sources.items():
        result = extract(row, Replay(records[key], audit))
        if result['referents'] != records[key]['referents']:
            raise ValueError(f'Saved extraction no longer reproduces at {key}')
    reused = index_edits(REPLAY, extension_rows)
    replayed = replay_d(EXTENSION, extension_rows, inv, Counter())
    if replayed != reused:
        raise ValueError('The 36-item Gemma D replay differs from its recorded edits')
    panels = {name: set(later['panels'][name]['pair_ids']) for name in ('calibration', 'evaluation')}
    panels['extension'] = set(extension_rows)
    if (sum(map(len, panels.values())) != len(rows) or set.union(*panels.values()) != rows.keys()):
        raise ValueError('The panels do not partition the held-out archive')
    return records, reused, panels


def wrapped(backend):
    def call(stage, role, system, user):
        result = backend(stage, role, system, user)
        return {**result, 'raw_output': unwrap(result['raw_output'])}
    return call


def report_progress(out, phase, rows, done, panels, references, baseline, stage_counts):
    groups = {'all': set(rows), 'unseen_by_Gemma_D': set(rows) - panels['extension'], **panels}
    result = {}
    for group, wanted in groups.items():
        finished = sorted(wanted & done.keys())
        changed = [k for k in finished if references[k]['O'] != references[k]['R_stem']]
        conditions = {'archived_S': baseline['archived_S'], 'P1_S': baseline['P1_S'], 'Gemma_D': done}
        counts = {name: {
            'exact_rstem_all': sum(values[k] == references[k]['R_stem'] for k in finished),
            'exact_rstem_where_changed': sum(values[k] == references[k]['R_stem'] for k in changed),
            'changed_where_Rstem_same': sum(values[k] != references[k]['O']
                                             for k in finished if references[k]['R_stem'] == references[k]['O'])}
            for name, values in conditions.items()}
        result[group] = {'planned': len(wanted), 'completed': len(finished), 'R_stem_changed': len(changed),
                         'counts': counts}
        if phase == 'complete':
            for name, keys in (('paired_all', finished), ('paired_where_changed', changed)):
                items = {k: rows[k]['parallel_id'] for k in keys}
                scores = {k: [int(values[k] == references[k]['R_stem']) for values in conditions.values()] for k in keys}
                result[group][name] = stats(items, scores, {'Gemma_D_minus_archived_S': (2, 0),
                                                          'Gemma_D_minus_P1_S': (2, 1)})
    summary = {'phase': phase, 'columns': ['archived_S', 'P1_S', 'Gemma_D'], 'panels': result,
               'Gemma_D_stage_counts_on_completed_pairs': stage_counts}
    a.write_json(out / 'progress.json', summary)
    if phase == 'complete':
        a.write_json(out / 'COMPLETE.json', summary)
    print(f'{phase}: {len(done)}/{len(rows)} edited pairs', flush=True)


def run(out, mode):
    rows = a.inputs('heldout')
    inv = a.inventories('heldout')
    extraction, reused, panels = reuse_sources(rows, inv)
    if mode == 'mock':
        # Include one item from the uncached panel and a complete reused 36-panel item.
        items = {rows[min(panels[name])]['parallel_id'] for name in ('evaluation', 'extension')}
        rows = {k: row for k, row in rows.items() if row['parallel_id'] in items}
        reused = {k: r for k, r in reused.items() if k in rows}
        panels = {name: ids & rows.keys() for name, ids in panels.items()}
    empty = {k for k, row in rows.items() if k not in reused and not extraction[source_key(row)]['referents']}
    pending = sorted(set(rows) - reused.keys() - empty, key=lambda k: (k not in panels['evaluation'], k))
    here = Path(__file__).parent
    files = (PREVIOUS / 'manifest.json', PREVIOUS / 'prompts.json', EXTENSION / 'extractions.json',
             EXTENSION / 'D.jsonl.gz', REPLAY, EMBEDDING / 'manifest.json', EMBEDDING / 'extractions.json')
    manifest = {'archive': a.ARCHIVE, 'prompts': {'extract': EXTRACT, 'match': MATCH}, 'caps': MAX_TOKENS,
                'editor': GEMMA_CUDA, 'mock': mode == 'mock', 'source_inputs_full': len(extraction),
                'pairs': len(rows), 'reused_pairs': len(reused), 'no_extracted_names': len(empty),
                'pending_matching_pair_ids': pending, 'evaluation_first': True,
                'input_sha256': {str(p.relative_to(a.ROOT)): digest(p) for p in files},
                'code_sha256': {name: digest(here / name) for name in (
                    'gemma_d_heldout.py', 'redesign_edit.py', 'redesign_replay.py', 'gemma_cuda.py', 'gemma_mlx.py',
                    'archived_alignment.py', 'stem_stage_audit.py', 'statistics.py')}}
    guard = out / 'manifest.json'
    if guard.is_file() and load(guard) != manifest:
        raise ValueError('Inputs or code changed. Resume from the original contract or use a new --out.')
    a.write_json(guard, manifest)
    print(f'{len(rows)} pairs, {len(reused)} saved edits, {len(empty)} with no names, {len(pending)} for Gemma matching',
          flush=True)
    if mode == 'plan' or (out / 'COMPLETE.json').is_file():
        return
    # Reference strings and archived predictions are used by the scorer only.
    full_rows = a.inputs('heldout') if mode == 'mock' else rows
    references = reference_rows(full_rows, 'heldout')
    reference_maps = mappings()
    with a.rows_from_git(a.EDIT + '/rewrite_L-D-S.jsonl.gz') as records:
        original = {r['pair_id']: r for r in records if r['pair_id'] in rows}
    baseline = {name: {k: render(r['question_stem'], r['options']) for k, r in records.items()}
                for name, records in (('archived_S', original), ('P1_S', baseline_edits(rows)))}
    if any(values.keys() != rows.keys() for values in baseline.values()):
        raise ValueError('Archived comparison does not cover the selected pairs')
    stage_counts, done = Counter(), {}

    def observe(key, record):
        row = rows[key]
        if record['options'] != row['options']:
            raise ValueError(f'Gemma D changed the choices at {key}')
        trace = lm_trace(row, record, extraction[source_key(row)], fixed=False)
        item = reference_maps[row['parallel_id']]
        target = references[key]
        c, _ = stage_comparison(row, item, inventory_labels(inv[row['image_sha256']]['visible_strings']),
                                target['stem'], trace)
        stage_counts.update(c)
        text = render(record['question_stem'], record['options'])
        if bool(c['exact_stem']) != bool(count_match(row, target, text)['rstem_exact']):
            raise ValueError(f'Full input does not match its stem-only comparison at {key}')
        done[key] = text

    def without_call(*args):
        raise ValueError('Unexpected model call for a cached no-op')

    for key, record in reused.items():
        observe(key, record)
    for key in empty:
        row = rows[key]
        observe(key, edit(row, inv[row['image_sha256']], without_call, 'D', extraction[source_key(row)]))
    with sqlite3.connect(out / 'edits.sqlite', timeout=10) as db:
        db.execute('CREATE TABLE IF NOT EXISTS edits (pair_id TEXT PRIMARY KEY, value TEXT NOT NULL)')
        expected = set(pending)
        for k, raw in db.execute('SELECT pair_id,value FROM edits'):
            if k not in expected:
                raise ValueError(f'Unplanned cached edit at {k}')
            observe(k, json.loads(raw))
        remaining = [k for k in pending if k not in done]
        report_progress(out, 'waiting_for_gpu' if mode == 'run' and remaining else 'editing',
                        rows, done, panels, references, baseline, stage_counts)
        LIMITS.update(MAX_TOKENS)
        if remaining:
            with ExitStack() as stack:
                if mode == 'run':
                    for path in (EMBEDDING, PREVIOUS, P1):
                        print(f'Waiting for GPU run lock at {path}', flush=True)
                        stack.enter_context(exclusive(path / '.run.lock', wait=True))
                    snapshot = cached_gemma(GEMMA_CUDA, out)
                    if snapshot is None:
                        raise ValueError('The existing pinned Gemma snapshot is unavailable.')
                    check_runtime()
                    backend = GemmaCudaEditor(snapshot, out / 'calls')
                else:
                    backend = mock_backend
                model = wrapped(backend)
                report_progress(out, 'editing', rows, done, panels, references, baseline, stage_counts)
                for n, key in enumerate(remaining, 1):
                    row = rows[key]
                    record = edit(row, inv[row['image_sha256']], model, 'D', extraction[source_key(row)])
                    observe(key, record)
                    with db:
                        db.execute('INSERT INTO edits VALUES (?,?)', (key, json.dumps(record, ensure_ascii=False)))
                    if n % 100 == 0 or n == len(remaining):
                        report_progress(out, 'editing', rows, done, panels, references, baseline, stage_counts)
        if done.keys() != rows.keys():
            raise ValueError('Incomplete held-out Gemma D results')
        detail = out / 'new_edits.jsonl.gz'
        tmp = detail.with_suffix('.partial.gz')
        with gzip.open(tmp, 'wt', encoding='utf-8') as stream:
            for _, value in db.execute('SELECT pair_id,value FROM edits ORDER BY pair_id'):
                write_jsonl(stream, json.loads(value))
        tmp.replace(detail)
    report_progress(out, 'complete', rows, done, panels, references, baseline, stage_counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    for mode in ('plan', 'run', 'mock'):
        actions.add_argument(f'--{mode}', dest='mode', action='store_const', const=mode)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    setup_environment()
    os.environ.update(HF_HUB_CACHE=str(CACHE / 'huggingface/hub'), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    out = (args.out or (DEFAULT.with_name(DEFAULT.name + '_mock') if args.mode == 'mock' else DEFAULT)).resolve()
    if not out.is_relative_to(a.ROOT):
        parser.error('Use an output directory in the repository')
    with exclusive(out / '.run.lock'), (out / 'run.log').open('a', encoding='utf-8', buffering=1) as log:
        with redirect_stdout(Transcript(sys.stdout, log)), redirect_stderr(Transcript(sys.stderr, log)):
            try:
                run(out, args.mode)
            except (Exception, KeyboardInterrupt):
                traceback.print_exc()
                return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
