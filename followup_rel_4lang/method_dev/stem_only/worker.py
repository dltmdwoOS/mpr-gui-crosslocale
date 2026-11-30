"""Isolated model stages and the deterministic stem matcher."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import time
from types import SimpleNamespace

from .pipeline import LETTERS, compact, journal, ocr_config, pending, read_json, records, require_versions, save

QUOTES = (('"', '"'), ("'", "'"), ('“', '”'), ('‘', '’'), ('«', '»'), ('「', '」'), ('『', '』'))
NUMBER = re.compile(r'\d+(?:[.,]\d+)?')
IDENTIFIER = re.compile(r'\b(?=[A-Za-z0-9]*[A-Za-z])(?=[A-Za-z0-9]*[0-9])[A-Za-z0-9]+\b')


def locate(stem, name):
    if not isinstance(name, str) or not name.strip():
        return None
    start = stem.find(name)
    if start < 0:
        return None
    if stem.find(name, start + 1) >= 0:
        quoted = {m.start() + len(left) for left, right in QUOTES
                  for m in re.finditer(re.escape(left + name + right), stem)}
        if len(quoted) != 1:
            return None
        start = quoted.pop()
    return start, start + len(name)


def extract_referents(source, generate, retry):
    # Keep the validated original prompt's raw JSON parsing and one format retry.
    payload = compact(source)
    calls = []
    for user in (payload, payload + '\n' + retry):
        response = generate(user)
        calls.append(response)
        try:
            value = json.loads(response['raw_output'])
        except ValueError:
            continue
        if isinstance(value, dict) and set(value) == {'referents'} and isinstance(value['referents'], list):
            names = value['referents']
            accepted = list(dict.fromkeys(n for n in names if locate(source['question_stem'], n) is not None))
            return {'referents': accepted, 'parse_failed': False, 'rejected_names': len(names) - len(accepted),
                    'calls': calls}
    return {'referents': [], 'parse_failed': True, 'rejected_names': 0, 'calls': calls}


def ocr(db, config, model_dir):
    from ..gpu_ocr_inventory import CudaReader, weights

    jobs = pending(db, 'ocr')
    if not jobs:
        return
    languages = sorted({row['gui_language'] for row in jobs.values()})
    ocr_spec = ocr_config(config, model_dir, languages)
    weights(ocr_spec)
    count = 0
    for language in languages:
        reader = CudaReader(language, ocr_spec)
        for key, job in jobs.items():
            if job['gui_language'] != language:
                continue
            result = reader.inventory(job['image_path'])
            if result['status'] == 'failed':
                raise RuntimeError(f'OCR failed for {job["image_sha256"]}: {result["errors"]}')
            save(db, 'ocr', {key: result})
            count += 1
            if count % 50 == 0 or count == len(jobs):
                print(f'OCR {count}/{len(jobs)}')
        del reader


def extract(db, config, snapshot):
    import torch
    from transformers import AutoProcessor, Gemma3ForConditionalGeneration, set_seed

    jobs = pending(db, 'extract')
    if not jobs:
        return
    spec = config['extractor']
    torch.set_num_threads(3)
    set_seed(42)
    proc = AutoProcessor.from_pretrained(snapshot, local_files_only=True)
    model = Gemma3ForConditionalGeneration.from_pretrained(
        snapshot, local_files_only=True, dtype=torch.bfloat16, device_map='cuda:0',
        attn_implementation=spec['attention']).eval()

    def generate(user):
        text = spec['prompt'] + '\n\n' + user
        messages = [{'role': 'user', 'content': [{'type': 'text', 'text': text}]}]
        inputs = proc.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                          return_dict=True, return_tensors='pt')
        size = inputs.input_ids.shape[-1]
        if set(inputs) - {'input_ids', 'attention_mask', 'token_type_ids'} or size > spec['max_input_tokens']:
            raise ValueError('Gemma input exceeded the text-only contract')
        inputs = inputs.to('cuda:0')
        started = time.perf_counter()
        with torch.inference_mode():
            output = model.generate(**inputs, **spec['generation'])
        generated = output[0, size:].tolist()
        return {'raw_output': proc.tokenizer.decode(generated, skip_special_tokens=True,
                                                    clean_up_tokenization_spaces=False).strip(),
                'input_tokens': size, 'output_tokens': len(generated),
                'runtime_ms': (time.perf_counter() - started) * 1000}

    for i, (key, job) in enumerate(jobs.items(), 1):
        save(db, 'extract', {key: extract_referents(job, generate, spec['retry'])})
        if i % 24 == 0 or i == len(jobs):
            print(f'Gemma {i}/{len(jobs)}')


def encode(texts, spec, snapshot):
    import torch
    import torch.nn.functional as functional
    from safetensors.torch import load_file
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(3)
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
    model = AutoModel.from_pretrained(snapshot, use_safetensors=True, local_files_only=True).eval()
    weights = load_file(snapshot / '2_Dense/model.safetensors')
    vectors = {}
    with torch.inference_mode():
        for start in range(0, len(texts), 32):
            names = texts[start:start + 32]
            batch = tokenizer(names, padding=True, truncation=True, max_length=spec['max_length'], return_tensors='pt')
            states = model(**batch).last_hidden_state[:, 0]
            pooled = torch.tanh(functional.linear(states, weights['linear.weight'], weights['linear.bias']))
            values = functional.normalize(pooled.float(), dim=1).numpy()
            vectors.update(zip(names, values, strict=True))
    return vectors


def norm(text):
    from ..two_stage_v2.legacy import canonicalize_visible_strings

    return next(iter(canonicalize_visible_strings([text])), '')


def inventory_labels(visible):
    result = {}
    for name in sorted(visible):
        if key := norm(name):
            result.setdefault(key, name)
    return result


def rewrite(row, names, labels, vectors, margin=None):
    import numpy as np
    from mpr_crosslocale.methods.selective_alignment.rewriter import apply_edits

    stem = row['question_stem']
    choices = sorted(labels.values())
    positions = {locate(stem, name) for name in names} - {None}
    matrix = np.stack([vectors[name] for name in choices]) if choices and positions else None
    selected, holds = {}, Counter()
    for start, end in sorted(positions):
        name = stem[start:end]
        if norm(name) in labels:
            holds['source_name_in_inventory'] += 1
        elif matrix is None:
            holds['no_candidates'] += 1
        else:
            scores = matrix @ vectors[name]
            # Sorted names and first argmax preserve the frozen tie ordering.
            winner = int(np.argmax(scores))
            if margin is not None and len(choices) > 1:
                gap = float(scores[winner]) - float(np.partition(scores, -2)[-2])
                if gap == 0 or gap < margin:
                    holds['ambiguous_candidate'] += 1
                    continue
            target = choices[winner]
            if NUMBER.findall(name) != NUMBER.findall(target) or IDENTIFIER.findall(name) != IDENTIFIER.findall(target):
                holds['numeric_or_identifier_change'] += 1
            else:
                selected[start, end] = target
    edits = []
    for (start, end), target in selected.items():
        if any(start < right and left < end for left, right in selected if (left, right) != (start, end)):
            holds['overlapping_spans'] += 1
            continue
        edits.append({'field': 'question_stem', 'start': start, 'end': end, 'text': stem[start:end],
                      'span_id': f'question_stem:{start}:{end}', 'replacement': target})
    localized = apply_edits(row, edits)['question_stem']
    question = localized + ' ' + ' '.join(f"{k}: {row['options'][k]}" for k in LETTERS)
    return {'question_stem': localized, 'question': question, 'edits': edits, 'abstentions': dict(holds)}


def localize(rows, pairs, inventories, extracted, config, embedding_snapshot):
    labels = {key: inventory_labels(record['visible_strings']) for key, record in inventories.items()}
    texts = set()
    for source, image in pairs.values():
        names = extracted[source]['referents']
        if names and labels[image]:
            texts.update(names)
            texts.update(labels[image].values())
    print(f'LaBSE encodes {len(texts)} unique strings', flush=True)
    if texts:
        require_versions(config['packages']['inference'])
    vectors = encode(sorted(texts), config['embedding'], embedding_snapshot()) if texts else {}
    return {pair: rewrite(rows[pair], extracted[source]['referents'], labels[image], vectors,
                          margin=config.get('match_margin'))
            for pair, (source, image) in pairs.items()}


def solve(db, config, snapshot):
    import torch
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    from mpr_crosslocale.inference.run_rel_followup import code_identity, predict_chunk

    spec = config['solver']
    if code_identity() != spec['code_sha256']:
        raise ValueError('The solver source differs from the frozen code checksums')
    jobs = pending(db, 'solve')
    if not jobs:
        return
    batch_size = spec['batch_size']
    original = list(records(db, 'solve_input'))
    completed = len(original) - len(jobs)
    if completed % batch_size or list(jobs) != original[completed:]:
        raise ValueError('Solver journal does not end at a saved batch boundary')
    torch.set_num_threads(3)
    model = spec['model']
    adapter = _build_model_adapter(SimpleNamespace(attn_implementation=None, device_map='cuda:0'),
                                   {**model, 'model_id': str(snapshot), 'revision': None})
    # Gold labels remain in the orchestrator. Keep the archived generation flags.
    args = SimpleNamespace(mock_model=False, no_score_labels=False, data_root=Path('/'), strict_batch_size=True)
    queued = [(key, {**row, 'gold_answer': None}) for key, row in jobs.items()]
    for start in range(0, len(queued), batch_size):
        batch = queued[start:start + batch_size]
        answers = list(predict_chunk(adapter, batch, args, model, spec['system_prompt']))
        if [key for key, _, _ in answers] != [key for key, _ in batch]:
            raise RuntimeError('Solver returned a different batch')
        values = {}
        for key, _, answer in answers:
            if answer['status'] != 'success':
                raise RuntimeError(f'Solver failed at {key}: {answer.get("error_message", "")}')
            values[key] = {'prediction': answer['parsed_generated_label'], 'raw_answer': answer['generated_text'],
                           'runtime_ms': answer['inference_runtime_ms']}
        save(db, 'solve', values)
        if start % (batch_size * 25) == 0 or start + batch_size >= len(queued):
            print(f'Solver {completed + start + len(batch)}/{len(original)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('ocr', 'extract', 'solve'))
    parser.add_argument('out', type=Path)
    parser.add_argument('resource', type=Path)
    args = parser.parse_args()
    config = read_json(args.out / 'manifest.json')['config']
    require_versions(config['packages']['ocr' if args.stage == 'ocr' else 'inference'])
    with journal(args.out) as db:
        {'ocr': ocr, 'extract': extract, 'solve': solve}[args.stage](db, config, args.resource)


if __name__ == '__main__':
    main()
