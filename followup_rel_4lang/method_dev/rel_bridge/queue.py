"""Ordered input groups, output lineage and parsing. Independent of GPU libraries."""
import gzip
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing

from followup_rel_4lang.grounding_eval import run_qwen3_prompt_pilot as pilot
from mpr_crosslocale.inference.answer_parser import parse_label
from .protocol import ORDER, protocol, score
from .models import WORK, IV, read, sha
from .prepare import POINT, FIVE, SCOPE


def rows_for(stage):
    source = 'pilot' if stage in ORDER else stage
    path = WORK / (source + '.json.gz')
    assert sha(path) == read(WORK/'plan.json')['stage_hashes'][source]
    with gzip.open(path,'rt') as f:
        rows = json.load(f)
    assert len({r['id'] for r in rows}) == len(rows)
    if stage in ORDER[1:]:
        for r in rows:
            r['texts']={'element_only':r['texts']['element_only']}
    return rows


def plan_batches(stage, rows):
    """Return fresh batches, aliases within a run, and validated Phase B labels."""
    jobs, aliases, existing = [], {}, {}
    if stage == 'ground':
        jobs = [[(i,k) for k in POINT] for i in range(len(rows))]
    elif stage == 'pilot':
        # Two screenshots per batch, the two original prompt variants per screenshot.
        jobs = [[(i,k) for i in (j,j+1) for k in pilot.ARMS] for j in range(0,len(rows),2)]
    elif stage in ORDER[1:]:
        jobs = [[(i,'element_only') for i in range(j,j+4)] for j in range(0,len(rows),4)]
    elif stage == 'factorial':
        unique = []
        for i,r in enumerate(rows):
            seen = {}
            for a in FIVE:
                text = r['texts'][a]
                if text in seen:
                    aliases[i,a] = seen[text]
                else:
                    seen[text] = (i,a)
                    unique.append((i,a))
        # Interleave arms using input identity only. Never rank by outcome, gold or edit effect.
        unique.sort(key=lambda t: hashlib.sha256((rows[t[0]]['id']+'|'+t[1]+'|42').encode()).digest())
        jobs = [unique[j:j+4] for j in range(0,len(unique),4)]
    elif stage == 'scope':
        known = {}
        for arm in SCOPE:
            for j in range(0,len(rows),4):
                batch = [(i,arm) for i in range(j,j+4)]
                key = tuple((rows[i]['id'],rows[i]['sha256'],rows[i]['texts'][arm]) for i,a in batch)
                if arm in SCOPE[:2]:
                    for i,a in batch:
                        v=rows[i]['prior'][IV][a]
                        existing[i,a] = dict(label=v[0],first=v[1],origin='Phase B')
                    if key in known:
                        assert all(existing[x]==existing[y] for x,y in zip(batch,known[key],strict=True))
                elif key in known:
                    aliases.update(zip(batch,known[key],strict=True))
                else:
                    jobs.append(batch)
                known.setdefault(key,batch)
    else:
        raise ValueError(stage)
    fresh = {k for group in jobs for k in group}
    assert sum(map(len,jobs)) == len(fresh) == (48 if stage in ORDER[1:] else read(WORK/'plan.json')['jobs'][stage])
    assert set(aliases.values()) <= (fresh | existing.keys())
    assert len(fresh)+len(aliases)+len(existing)==sum(len(r['texts']) for r in rows)
    assert fresh | aliases.keys() | existing.keys() == {(i,k) for i,r in enumerate(rows) for k in r['texts']}
    return jobs, aliases, existing


def digest(rows, batch):
    payload = [(rows[i]['id'],a,rows[i]['sha256'],rows[i]['texts'][a]) for i,a in batch]
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False).encode()).hexdigest()


def reassemble(stage, rows, output):
    jobs, aliases, result = plan_batches(stage, rows)
    coord_type=protocol(stage) if stage in (*ORDER,'ground') else None
    with closing(sqlite3.connect((output/'predictions.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        batches = db.execute('SELECT n,key,answers FROM batches ORDER BY n')
        for j,(batch,(n,key,data)) in enumerate(zip(jobs,batches,strict=True)):
            assert j==n and digest(rows,batch)==key
            for (i,a),rec in zip(batch,json.loads(data),strict=True):
                if coord_type:
                    rec.update(score(coord_type,rec['raw'],rows[i]))
                else:
                    rec['label']=parse_label(rec['raw'])
                result[i,a]=rec
    for (i,a),(j,b) in aliases.items():
        assert i==j and rows[i]['texts'][a]==rows[j]['texts'][b]
        result[i,a] = dict(result[j,b], alias=b)
    return [{a:result[i,a] for a in r['texts']} for i,r in enumerate(rows)]


def pilot_check(answers):
    assert len(answers)==48
    scores = {}
    for a in answers[0]:
        outcomes=[r[a] for r in answers]
        points=Counter(tuple(x['point_1000']) for x in outcomes if x['valid_output'])
        scores[a]=dict(n=len(outcomes),valid=sum(points.values()),hit=sum(x['point_in_gt_box'] for x in outcomes),
                       distinct_points=len(points),most_common_count=max(points.values(),default=0))
    s=scores['element_only']
    scores['proceed'] = s['valid'] >= 0.9*s['n'] and s['distinct_points']>1
    return scores
