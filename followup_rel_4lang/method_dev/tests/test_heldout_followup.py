import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from followup_rel_4lang.method_dev import stem_refinement_2x2 as refinement
from followup_rel_4lang.method_dev.heldout_followup.diagnostics import coverage
from followup_rel_4lang.method_dev.heldout_followup.editor import editor_rules, resolve_normalized
from followup_rel_4lang.method_dev.heldout_followup.gemma_mlx import GemmaTextEditor
from followup_rel_4lang.method_dev.heldout_followup.repair import NewPrompt, replay
from followup_rel_4lang.method_dev.heldout_followup.solve_delta import solve


def row(stem):
    return {'pair_id': 'test', 'parallel_id': 'test', 'source_language': 'fr', 'gui_language': 'ja',
            'image_path': 'test.png', 'image_sha256': 'abc', 'question_stem': stem,
            'options': dict(zip('ABCD', ['Alpha', 'Beta', 'Gamma', 'Delta'])), 'option_order': list('ABCD')}


def extraction(*items):
    return json.dumps({'referents': [{'field': 'question_stem', 'text': text, 'occurrence': occ}
                                     for text, occ in items]})


class HeldoutFollowupTests(unittest.TestCase):
    def test_occurrence_fix_leaves_repeated_positions_strict(self):
        value = row('First · Second · Second')
        refs = resolve_normalized(value, extraction(('First', 2), ('Second', 1)))
        self.assertEqual([r['occurrence'] for r in refs], [0, 1])
        self.assertEqual([r['start'] for r in refs], [0, 17])
        with self.assertRaises(ValueError):
            resolve_normalized(value, extraction(('Second', 2)))
        with self.assertRaises(ValueError):
            resolve_normalized(value, extraction(('missing', 2)))

    def test_replay_does_not_reuse_different_repair_prompt(self):
        value = row('First · Second')
        replies = iter((extraction(('First', 2), ('First', 1)), extraction(('First', 0))))
        with editor_rules(repair=False):
            record = refinement.extract(value, lambda stage, role, system, user: {
                'raw_output': next(replies), 'stage': stage, 'role': role,
                'system_prompt': system, 'user_prompt': user})
        self.assertEqual(replay(value, record, False)['referents'], record['referents'])
        with self.assertRaises(NewPrompt):
            replay(value, record, True)

    def test_ocr_coverage_distinguishes_matches_and_partial(self):
        self.assertEqual(coverage('Search', {'Search'}), 'exact')
        self.assertEqual(coverage('Ｓｅａｒｃｈ', {'Search'}), 'normalized')
        self.assertEqual(coverage('Advanced Search', {'Search'}), 'partial')
        self.assertEqual(coverage('Search', {'Export'}), 'absent')

    def test_archive_delta_retains_prediction_for_unchanged_batch_neighbor(self):
        pairs = ('changed', 'unchanged')
        batch = [{'pair_id': pair, 'parallel_id': pair, 'input_id': pair, 'condition': 'M_S',
                  'question': 'old', 'gold_answer': 'A', 'parsed_generated_label': 'B',
                  'parse_success': True, 'correct': False} for pair in pairs]

        def predict(chunk):
            self.assertEqual([r['question'] for _, r in chunk], ['new', 'old'])
            for key, row in chunk:
                yield key, row, {'status': 'success', 'batch_id': 'one', 'parsed_generated_label': 'A',
                                 'parse_success': True, 'inference_runtime_ms': 0}

        root = Path(__file__).resolve().parents[1] / 'artifacts'
        with TemporaryDirectory(dir=root) as scratch:
            out = Path(scratch)
            originals = {key: {'image_path': 'test.png'} for key in pairs}
            solve(out, originals, {'one': batch}, {'one': batch}, {('changed', 'M_S'): 'new'},
                  {'mock': True, 'reuse_archive': True}, lambda: predict)
            summary = json.loads((out / 'summary.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['rerun_rows'], 2)
        self.assertEqual(summary['counts']['M_S_new_correct'], 1)

    def test_gemma_reuses_calls_preserves_raw_output_and_enforces_text(self):
        class Tokenizer:
            def apply_chat_template(self, messages, **kwargs):
                assert messages == [{'role': 'user', 'content': 'instruction\n\ninput'}]
                return [12, 13]

        def generate(model, tokenizer, prompt, max_tokens, sampler):
            self.assertEqual((prompt, max_tokens, sampler), ([12, 13], 768, 0))
            yield SimpleNamespace(text='{\"referents\":', generation_tokens=1, finish_reason=None)
            yield SimpleNamespace(text='[]}', generation_tokens=2, finish_reason='stop')

        # No imports of MLX or model loading on the test machine.
        fake = {'mlx_lm': SimpleNamespace(load=lambda *a, **k: (object(), Tokenizer()), stream_generate=generate),
                'mlx_lm.sample_utils': SimpleNamespace(make_sampler=lambda temp: temp)}
        root = Path(__file__).resolve().parents[1] / 'artifacts'
        with TemporaryDirectory(dir=root) as scratch, patch.dict(sys.modules, fake):
            backend = object.__new__(GemmaTextEditor)
            backend.model, backend.software, backend.snapshot = None, {}, Path(scratch)
            backend.cache = Path(scratch)
            output = backend('extract_stem', 'text', 'instruction', 'input')
            self.assertEqual(output['raw_output'], '{"referents":[]}')
            self.assertTrue(backend('extract_stem', 'text', 'instruction', 'input')['cache_hit'])
            with self.assertRaises(ValueError):
                backend('extract_stem', 'text', 'instruction', 'input', image='x')
