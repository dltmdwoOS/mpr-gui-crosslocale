"""Inspect one P1 replay and one P2 editing case with an optional local CUDA editor."""
import argparse
import gzip
import json
import os
from pathlib import Path
import time

from followup_rel_4lang.method_dev import editor_matrix as matrix, stem_refinement_2x2 as refinement
from followup_rel_4lang.method_dev.editor_matrix_backend import TextEditor

from . import archive as a
from .editor import QWEN, edit_row, editor_rules, local_snapshot, qwen_backend, source_key
from .pilot import read_bundle
from .repair import atom_state, read_extraction, replay, verify_contract


SURROGATE = {'model_id': 'Qwen/Qwen2.5-VL-3B-Instruct',
             'revision': '66285546d2b821cf421d4f5eb2576359d3770cd3'}
P1_CASE = 'rel::5/record_14.jpg::fr::zh'


class SmokeQwen25Editor(TextEditor):
    """Use the shared TextEditor generation path with its matching VL loader."""

    def ensure_loaded(self):
        if self.loaded:
            return 0
        import torch
        from transformers import AutoProcessor, Qwen2_5_VLForConditionalGeneration, set_seed

        free, _ = torch.cuda.mem_get_info()
        if free < self.config['min_free_gpu_gib'] * 2**30:
            raise RuntimeError('Insufficient free CUDA memory for the text editing smoke test')
        started = time.perf_counter()
        set_seed(self.config['seed'])
        torch.set_num_threads(3)
        model_path = self.config['models']['editor_vlm']['path']
        self.processor = AutoProcessor.from_pretrained(model_path, local_files_only=True, use_fast=True)
        self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
            model_path, local_files_only=True, dtype=torch.bfloat16,
            device_map='cuda:0', attn_implementation='sdpa').eval()
        torch.cuda.synchronize()
        self.loaded = 'editor_vlm'
        return (time.perf_counter() - started) * 1000


def smoke_editor(args, cache):
    if args.qwen_snapshot:
        return qwen_backend(args.qwen_snapshot, cache), QWEN, 'pinned_qwen_checkpoint_cuda_smoke'
    path = local_snapshot(args.surrogate_snapshot, SURROGATE)
    config = {'seed': 42, 'max_input_tokens': 4096, 'output_tokens': matrix.LIMITS,
              'min_free_gpu_gib': 12, 'models': {'editor_vlm': {**SURROGATE, 'path': str(path)}}}
    return SmokeQwen25Editor(config, a.ROOT, cache, 'V'), SURROGATE, 'surrogate_cuda_smoke'


def check_edits(row, inv, refs, backend):
    tested = {}
    for scope in ('S', 'H'):
        result = edit_row(row, inv, refs, backend, scope)
        if scope == 'S' and result['options'] != row['options']:
            raise ValueError('S changed options')
        tested[scope] = {k: result[k] for k in ('question_stem', 'options', 'status', 'component_status', 'edits')}
    return tested


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True, help='The frozen P2 main-pilot bundle')
    parser.add_argument('--out', type=Path, required=True)
    checkpoints = parser.add_mutually_exclusive_group()
    checkpoints.add_argument('--qwen-snapshot', type=Path)
    checkpoints.add_argument('--surrogate-snapshot', type=Path)
    args = parser.parse_args()
    verify_contract()
    originals = a.inputs('heldout')
    row = originals[P1_CASE]
    frozen = read_extraction('heldout')[source_key(row)]
    strict = replay(row, frozen, False)
    repaired = replay(row, frozen, True)
    if atom_state(strict) != atom_state(frozen) or strict['status'] != 'failed' or repaired['status'] != 'success':
        raise ValueError('The selected P1 extraction did not reproduce the expected repair')
    bundle, bundle_hash = read_bundle(args.bundle)
    if bundle['name'] != 'main-pilot':
        raise ValueError('A main-pilot bundle is required to exercise editing')
    dev = next(r for r in bundle['rows'] if (r['source_language'], r['gui_language']) == ('en', 'zh'))
    inv_dev = a.index(bundle['inventories'], lambda r: r['image_sha256'])[dev['image_sha256']]
    out = a.output_dir(args.out)
    with gzip.open(out / 'p2_one_pair.json.gz', 'wt', encoding='utf-8') as stream:
        json.dump({'archive': a.ARCHIVE, 'name': 'main-pilot', 'rows': [dev], 'inventories': [inv_dev]},
                  stream, ensure_ascii=False, separators=(',', ':'))
    report = {'archive': a.ARCHIVE, 'mode': 'archived_qwen_replay_only',
              'p1': {'pair_id': row['pair_id'], 'original_stem': row['question_stem'],
                     'original_options': row['options'], 'stored_raw_output': frozen['attempts'][0]['raw_output'],
                     'strict_status': strict['status'], 'strict_errors': strict['errors'],
                     'repaired_status': repaired['status'], 'repaired_spans': repaired['referents']},
              'p2': {'bundle_sha256': bundle_hash, 'bundle_pairs': len(bundle['rows']),
                     'pair_id': dev['pair_id'], 'original_stem': dev['question_stem'],
                     'original_options': dev['options'], 'inventory_count': len(inv_dev['visible_strings'])}}
    a.write_json(out / 'summary.json', report)
    if args.qwen_snapshot or args.surrogate_snapshot:
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        backend, model, mode = smoke_editor(args, out / 'cache')
        inv_held = a.inventories('heldout')[row['image_sha256']]
        with editor_rules(repair=True):
            report['p1']['cuda_edits_with_archived_repaired_spans'] = check_edits(
                row, inv_held, repaired['referents'], backend)
            extracted = refinement.extract(dev, backend)
            report['p2']['cuda_extraction'] = {k: extracted[k] for k in ('status', 'referents', 'errors')}
            report['p2']['cuda_edits'] = check_edits(dev, inv_dev, extracted['referents'], backend)
        report.update(mode=mode, editor=model, hardware=backend.hardware, software=backend.software,
                      cuda_calls=[{k: c[k] for k in ('stage', 'raw_output', 'input_tokens', 'output_tokens',
                                                    'visual_forward_calls', 'vision_tokens', 'output_limit_reached',
                                                    'runtime_ms', 'peak_reserved_bytes')} for c in backend.calls])
        a.write_json(out / 'summary.json', report)
    print(out / 'summary.json')


if __name__ == '__main__':
    main()
