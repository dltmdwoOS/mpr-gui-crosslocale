"""Verify a completed MPR-GUI editing run and build a relocatable evaluation ZIP."""

import argparse
from collections import Counter
from contextlib import closing
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
from zipfile import ZIP_STORED, ZipFile

from mpr_crosslocale.methods.selective_alignment.rewriter import apply_edits

from .pipeline import ROOT, atomic_text, compact, digest, file_sha, read_json, records
from .release import load_release

QUESTIONS = 'evaluation/localized_questions.jsonl.gz'


def audited_rows(run, release, manifest, summary):
    originals, _ = load_release(release)
    if manifest['inputs_sha256'] != digest(originals):
        raise ValueError('The source questions or images differ from the completed run')
    if any(file_sha(ROOT / name) != sha for name, sha in manifest['code'].items()):
        raise ValueError('The editing code differs from the completed run')
    images = {Path(row['image_path']): row['image_sha256'] for row in originals.values()}
    uri = (run / 'journal.sqlite').as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        journals = {stage: records(db, stage) for stage in ('ocr', 'ocr_input', 'extract', 'extract_input', 'match')}
    ocr, extracted, edits = (journals[stage] for stage in ('ocr', 'extract', 'match'))
    if (edits.keys() != originals.keys() or ocr.keys() != journals['ocr_input'].keys()
            or extracted.keys() != journals['extract_input'].keys()
            or len(ocr) != summary['ocr_inputs'] or len(extracted) != summary['extraction_inputs']
            or sum(r['parse_failed'] for r in extracted.values()) != summary['extraction_parse_failures']):
        raise ValueError('The completed stage journals do not match the summary')
    seen, counts = set(), Counter()
    with gzip.open(run / 'localized_questions.jsonl.gz', 'rt', encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            pair = row['pair_id']
            source, edit = originals[pair], edits[pair]
            if pair in seen or any(row[k] != v for k, v in source.items() if k != 'question_stem'):
                raise ValueError(f'Duplicate row or changed original metadata at {pair}')
            seen.add(pair)
            stem = source['question_stem']
            patches = edit['edits']
            if (row['edits'] != patches or row['abstentions'] != edit['abstentions']
                    or row['original_stem'] != stem or row['question_stem'] != edit['question_stem']):
                raise ValueError(f'Published edit differs from the journal at {pair}')
            if source['skip_reason']:
                if patches or edit['abstentions'] or row['question_stem'] != stem:
                    raise ValueError(f'A passthrough row was edited at {pair}')
                counts[source['skip_reason']] += 1
            else:
                ocr_id = digest([source['image_sha256'], source['gui_language']])
                text_id = digest({k: source[k] for k in ('source_language', 'question_stem')})
                names = extracted[text_id]['referents']
                inventory = ocr[ocr_id]['visible_strings']
                if any(p['field'] != 'question_stem' or p['text'] not in names or p['replacement'] not in inventory
                       for p in patches):
                    raise ValueError(f'Edit is outside the extracted names or screenshot inventory at {pair}')
                if apply_edits(source, patches)['question_stem'] != row['question_stem']:
                    raise ValueError(f'Applied edits do not reconstruct the stem at {pair}')
            raw = source['question_raw']
            expected = raw.replace(stem, row['question_stem'], 1) if patches else raw
            if row['question'] != expected:
                raise ValueError(f'Reconstructed question differs at {pair}')
            counts['changed_stems'] += bool(patches)
            counts['rows'] += 1
            row['image_path'] = Path(row['image_path']).relative_to(release).as_posix()
            yield row
    if (seen != originals.keys() or counts['rows'] != summary['pairs']
            or counts['changed_stems'] != summary['changed_stems']
            or any(counts[key] != n for key, n in summary['passthrough_by_reason'].items())):
        raise ValueError('Published rows do not match the completed run')


def package(run, release, destination):
    manifest = read_json(run / 'manifest.json')
    summary = read_json(run / 'summary.json')
    if manifest['config'].get('match_margin') != 0.1 or 'solver' in manifest['config']:
        raise ValueError('Expected the completed edit-only release with a 0.10 margin')
    if destination.exists():
        raise FileExistsError(destination)
    temporary = destination.with_suffix(destination.suffix + '.partial')
    if temporary.exists():
        raise FileExistsError(temporary)
    images = {}
    with ZipFile(temporary, mode='x', compression=ZIP_STORED) as bundle:
        with bundle.open(QUESTIONS, 'w') as entry, gzip.GzipFile(fileobj=entry, mode='wb', mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding='utf-8') as stream:
                for row in audited_rows(run, release, manifest, summary):
                    images[row['image_path']] = row['image_sha256']
                    stream.write(compact(row) + '\n')
        if len(images) != summary['ocr_inputs']:
            raise ValueError('The image list differs from the completed run')
        for name in sorted(images):
            bundle.write(release / name, name)
        bundle.writestr('evaluation/image_checksums.sha256',
                        ''.join(f'{sha}  {name}\n' for name, sha in sorted(images.items())))
        for name, path in [('manifest.json', run / 'manifest.json'), ('summary.json', run / 'summary.json'),
                           ('source_lock.json', ROOT / '01_code/data/manifests/source_lock.json')]:
            bundle.write(path, 'evaluation/' + name)
    with ZipFile(temporary) as bundle:
        for name in bundle.namelist():
            with bundle.open(name) as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if name in images and actual != images[name]:
                raise ValueError(f'Packed screenshot checksum differs at {name}')
    sha = file_sha(temporary)
    temporary.replace(destination)
    atomic_text(destination.with_suffix(destination.suffix + '.sha256'), f'{sha}  {destination.name}\n')
    print(f'Verified {summary["pairs"]} questions and {len(images)} screenshots in {destination}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--release-root', type=Path, required=True)
    parser.add_argument('--zip', type=Path, required=True)
    args = parser.parse_args()
    package(args.run.resolve(), args.release_root.resolve(), args.zip.resolve())


if __name__ == '__main__':
    main()
