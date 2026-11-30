import json
import sqlite3

import numpy as np
import pytest

from followup_rel_4lang.method_dev.stem_only.pipeline import journal, load_inputs, pending, records, save
from followup_rel_4lang.method_dev.stem_only.worker import extract_referents, inventory_labels, locate, rewrite


def test_top1_applies_despite_small_gap_and_preserves_choices():
    row = {'question_stem': 'What is beside “Repeat”?', 'options': dict(zip('ABCD', ('Repeat', 'Cancel', 'Save', 'Today')))}
    bank = {'Repeat': np.array([1.0, 0.0]), 'Annuler': np.array([0.49, 0.0]), 'Récurrence': np.array([0.50, 0.0])}
    value = rewrite(row, ['Repeat'], inventory_labels(['Annuler', 'Récurrence']), bank)
    assert value['question_stem'] == 'What is beside “Récurrence”?'
    assert value['question'] == 'What is beside “Récurrence”? A: Repeat B: Cancel C: Save D: Today'
    assert [edit['field'] for edit in value['edits']] == ['question_stem']


def test_ambiguous_and_numeric_names_are_not_replaced():
    assert locate('Search or Search?', 'Search') is None
    assert locate('Search or “Search”?', 'Search') == (11, 17)
    row = {'question_stem': 'Select USB2', 'options': dict.fromkeys('ABCD', 'Choice')}
    bank = {'USB2': np.array([1.0]), 'USB3': np.array([1.0])}
    value = rewrite(row, ['USB2'], inventory_labels(['USB3']), bank)
    assert value['question_stem'] == row['question_stem']
    assert value['abstentions'] == {'numeric_or_identifier_change': 1}


def test_json_retry_keeps_source_spelling():
    source = {'source_language': 'ja', 'question_stem': '「一般」の隣には何がありますか？'}
    calls = []

    def generate(user):
        calls.append(user)
        raw = 'not json' if len(calls) == 1 else '{"referents":["一般","設定"]}'
        return {'raw_output': raw}

    result = extract_referents(source, generate, 'Format retry')
    assert json.loads(calls[0]) == source
    assert calls[1] == calls[0] + '\nFormat retry'
    assert result['referents'] == ['一般']
    assert result['rejected_names'] == 1


def test_batches_commit_atomically_and_resume(tmp_path):
    with journal(tmp_path) as db:
        save(db, 'solve_input', {'p1': {'question': 'Q1'}, 'p2': {'question': 'Q2'}})
        save(db, 'solve', {'p1': {'prediction': 'A'}})
        with pytest.raises(sqlite3.IntegrityError):
            save(db, 'solve', {'p2': {'prediction': 'B'}, 'p1': {'prediction': 'C'}})
        assert list(records(db, 'solve')) == ['p1']
        assert list(pending(db, 'solve')) == ['p2']


def test_input_adapter_accepts_six_language_rows_without_gold(tmp_path):
    (tmp_path / 'gui.png').write_bytes(b'screenshot')
    inp = tmp_path / 'input.jsonl'
    inp.write_text(json.dumps({
        'pair_id': 'p', 'source_language': 'fr', 'gui_language': 'ja',
        'question_stem': 'Où se trouve Général ?', 'options': dict.fromkeys('ABCD', 'Option'),
        'image_path': 'gui.png',
    }), encoding='utf-8')
    rows = load_inputs(inp, tmp_path, ('en', 'fr', 'ja', 'ru', 'th', 'zh'))
    assert rows['p']['gold_answer'] is None
    assert rows['p']['image_path'] == str(tmp_path / 'gui.png')
