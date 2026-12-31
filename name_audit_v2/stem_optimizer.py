"""Sensitivity to optimization of the original 4-language stem/option mixed models.

Both solvers and all five data versions are included. Never replace an archived fit.
Only the glmerControl optimizer and its matching control names differ in the temporary copy.
"""
import argparse
import csv
import math
import os
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fit_replay import D, J, N, SOURCES, detailed, js, sha, split, tg

DEST = D / 'stem_optimizer.csv'
SOURCE = SOURCES['stem']
BEFORE = 'optimizer = "bobyqa", optCtrl = list(maxfun = 2e5)'
AFTER = 'optimizer = "nloptwrap", optCtrl = list(maxeval = 2e5, xtol_abs = 1e-8, ftol_abs = 1e-8)'
SAMPLES = ('historical', 'paired_v1', 'common_v1', 'common_v2', 'v2')
MODELS = ('internvl35', 'qwen3')
TERMS = ('stem_gui', 'opts_gui', 'stem_gui:opts_gui')
# Observe the full model and each of the three likelihood-ratio submodels separately.
# This suffix runs only after the official estimates and tests have been written.
DIAGNOSTICS = """
for (tag in c("m_full","m_add","m_nostem","m_noopts")) {
  obj <- get(tag)
  lines <- c(as.character(isSingular(obj)), as.character(obj@optinfo$conv$opt),
             as.character(obj@optinfo$conv$lme4$messages))
  writeLines(lines, file.path(out, paste0(tag, ".status")))
}
"""


def records():
    data = [r for r in js(J)['controls'] if r['study'] == 'stem']
    tasks = {(r['tag'], r['v']): r for r in data}
    original = [r for r in split((D/'control_glmm.csv').read_bytes())
                if r['experiment'] == 'stem' and r['method'] == 'Wald']
    reference = {(r['archive'], r['version'], r['name']): r for r in original}
    assert len(tasks) == len(data) == 10 and len(reference) == len(original) == 30
    for m in MODELS:
        for v in SAMPLES:
            spec = tasks[m, v]
            refs = {term: reference[m, v, term] for term in TERMS}
            assert all(r['input_sha'] == spec['input'] and r['specification'] == 'item + pair random intercepts'
                       for r in refs.values())
            yield spec, refs


def fit(cmd, folder, task, reference):
    src = SOURCE.read_text(encoding='utf-8')
    assert src.count(BEFORE) == 1 and sha(SOURCE) == task['source']
    script = folder/'sensitivity.R'
    script.write_text(src.replace(BEFORE, AFTER) + DIAGNOSTICS, encoding='utf-8')
    source = folder/'frame.csv'
    source.write_bytes(detailed(task))
    env = dict(os.environ, OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1',
               R_DATATABLE_NUM_THREADS='1', TMPDIR=str(folder))
    output = folder/'out'
    clock = time.monotonic()
    print(datetime.now(ZoneInfo('Asia/Seoul')).isoformat(timespec='seconds'),
          task['tag'], task['v'], task['pairs'], flush=True)
    result = subprocess.run([cmd, '--vanilla', script, source, output], check=True, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    diagnostics = (output/'glmm_diagnostics_correct.txt').read_text(encoding='utf-8')
    assert 'random effects: item + pair random intercepts' in diagnostics
    assert 'nobs: ' + str(4*task['pairs']) in diagnostics
    messages = ' '.join(diagnostics.split('convergence messages:')[1].split())
    issues = {}
    for name in ('m_full', 'm_add', 'm_nostem', 'm_noopts'):
        singular, code, *note = (output/(name+'.status')).read_text(encoding='utf-8').splitlines()
        if singular != 'FALSE' or code != '0' or note:
            issues[name] = ' '.join(['singular='+singular, 'exit='+code] + ' '.join(note).split())
    stderr = ' '.join(result.stderr.split())
    assert not any(s in stderr for s in ('/home/', '/tmp/', '/mnt/'))
    assert bool(messages or 'singular: TRUE' in diagnostics) == ('m_full' in issues)
    flag = 'review' if issues or stderr else 'ok'
    print('elapsed', round(time.monotonic()-clock, 2), flag, flush=True)
    for row in split((output/'glmm_terms_correct.csv').read_bytes()):
        ref = reference[row['term']]
        yield dict(archive=task['tag'], version=task['v'], term=row['term'], n_pairs=task['pairs'],
                   input_sha=task['input'], original=task['source'], sensitivity=sha(script),
                   original_flag=ref['full_fit_flag'], original_logOR=ref['logOR'],
                   original_lo=ref['lo'], original_hi=ref['hi'], optimizer='nloptwrap', flag=flag,
                   warning=messages, model_notes=' | '.join(k+' '+v for k,v in issues.items()),
                   stderr=stderr, stderr_sha256=tg(result.stderr.encode()), logOR=row['log_or'],
                   OR=row['or'], lo=row['or_lo'], hi=row['or_hi'],
                   delta=float(row['log_or']) - float(ref['logOR']))


def check(rows):
    index = {(z['archive'], z['version'], z['term']): z for z in rows}
    assert len(rows) == len(index) == 30
    for task, reference in records():
        for k, ref in reference.items():
            r = index[task['tag'], task['v'], k]
            assert r['input_sha'] == ref['input_sha'] and r['original'] == task['source']
            assert r['original_flag'] == ref['full_fit_flag'] and r['optimizer'] == 'nloptwrap'
            assert (r['flag']=='review') == bool(r['model_notes'] or r['stderr'])
            assert int(r['n_pairs']) == task['pairs']
            for field in ('logOR', 'lo', 'hi'):
                assert r['original_' + field] == ref[field]
            assert 0 < float(r['lo']) <= float(r['OR']) <= float(r['hi'])
            assert math.isclose(math.exp(float(r['logOR'])), float(r['OR']), rel_tol=1e-10)
            assert abs(float(r['logOR']) - float(ref['logOR']) - float(r['delta'])) < 1e-9
    assert len({r['sensitivity'] for r in rows}) == 1
    print('Checked ten stem/option models', sorted({(r['archive'], r['version'], r['flag'])
           for r in rows if r['flag'] != 'ok' or r['original_flag'] != 'ok'}))


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refit', action='store_true')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--rscript', default='Rscript')
    a = ap.parse_args()
    assert __debug__ and (not a.write or a.refit)
    if not a.refit:
        check(split(DEST.read_bytes()))
        return
    work = N / 'work'
    work.mkdir(exist_ok=True)
    rows = []
    for task, refs in records():
        with tempfile.TemporaryDirectory(dir=work, prefix='optimizer.') as tmp:
            rows.extend(fit(a.rscript, Path(tmp).resolve(), task, refs))
    check(rows)
    if a.write:
        path = DEST.with_suffix('.part')
        with path.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, list(rows[0]), lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)
        path.replace(DEST)
    else:
        expected = split(DEST.read_bytes())
        check(expected)
        for x, y in zip(rows, expected, strict=True):
            assert all(x[k] == y[k] for k in ('archive', 'version', 'term', 'sensitivity', 'flag'))
            assert all(abs(float(x[k]) - float(y[k])) < .0005 for k in ('logOR', 'lo', 'hi'))


if __name__ == '__main__':
    run()
