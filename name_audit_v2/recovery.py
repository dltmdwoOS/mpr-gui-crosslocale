"""Preserve controls for a rejected numerical calibration. Never open a scoring key."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import gzip
import csv
import json
from pathlib import Path

N=Path(__file__).resolve().parent
T=N/'reviewed/primary/trace'
X=N/'work/v24/panel'
EXTRA={'supplement112':'qwen3_vl_8b','four25':'qwen25_vl_7b',
       'extra_qwen3_vl_8b':'qwen3_vl_8b','extra_qwen3_vl_4b':'qwen3_vl_4b'}

def read(p):
    return json.loads(p.read_bytes())
def filehash(p):
    with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()

def export(model,edition='p01',suite='panel'):
    from panel_replay import prepare,readonly,closing,scan,calibration,validate
    if suite=='panel':z=prepare(model,X,N/'reviewed')
    else:
        assert EXTRA[suite]==model
        z=prepare(model,X.parent/suite,N/'reviewed'/suite,known=(model,))
    folder=z.target/model/edition
    gate=read(folder/'probe.json')
    assert not gate['pass_gate'] and not (folder/'complete.json').exists()
    dbfile=folder/'predictions.sqlite'
    with closing(readonly(dbfile))as db:
        assert calibration(db,z)==gate
        assert validate(db,'paired',z.groups)==z.meta['probe_groups']
        native={}
        for g,v,run in scan(db,z,'native',True):
            if g['inspect']:
                j,=g['slots']
                native[j]=v['rows'][0]
        checks=[]
        for g,v,run in scan(db,z,'paired'):
            for j in g['checks']:
                a=native.pop(j)
                idx=g['slots'].index(j)
                b=v['rows'][idx]
                part,=[p for p in v['parts'] if idx in p]
                gap=max(v['rows'][k]['length'] for k in part)-a['length']
                assert a['media']==v['media']
                assert all(a[k]==b[k] for k in ('ids','mask','prompt','length'))
                checks.append(dict(slot=j,run=run,screen_group=g['n'],native=a,trial=b,media=v['media'],
                                   padding=gap,size=len(part)))
        assert len(checks)==160 and not native
    obj=dict(model=model,edition=edition,contract_sha=filehash(folder/'contract.json'),sha256=filehash(dbfile),
             gate=gate,checks=checks,excluded_from_scores=True)
    suffix=model
    if suite!='panel':
        obj['suite']=suite
        suffix=suite
    path=T/f'rejected_{suffix}_{edition}.json'
    text=json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n'
    if path.exists():assert path.read_text()==text
    else:path.write_text(text)
    verify(path)

def extra_slots(suite):
    assert suite in EXTRA
    d=N/'reviewed/resume'/suite
    info=read(d/'files.json')
    assert info['suite']==suite
    ref=info['table']['screens.jsonl']
    key=ref['stored']
    assert len(key)==64 and set(key)<=set('0123456789abcdef')
    raw=gzip.decompress((d/(key+'.gz')).read_bytes())
    assert hashlib.sha256(raw).hexdigest()==key==ref['content']==read(N/'reviewed'/suite/'schedule.json')['ordered_sha']
    slots={}
    for r in map(json.loads,raw.splitlines()):
        for j in r['checks']:
            assert j in r['slots'] and j not in slots
            slots[j]=r['n']
    assert len(slots)==160
    return slots

def verify(path):
    obj=read(path)
    if 'suite' in obj:
        assert EXTRA[obj['suite']]==obj['model']
        slots=extra_slots(obj['suite'])
    else:
        with (T/'probe_design.csv').open(newline='') as f:
            slots={int(x['slot']):int(x['screen_group'])for x in csv.DictReader(f)}
    assert obj['excluded_from_scores'] and not obj['gate']['pass_gate']
    assert len(obj['checks'])==len(slots)==160
    c=Counter()
    different=[]
    for row in obj['checks']:
        assert slots.pop(row['slot'])==row['screen_group']
        a=row['native'];b=row['trial']
        assert a['media']==row['media'] and len(a['media'])==64
        assert all(a[k]==b[k] for k in ('ids','mask','prompt','length'))
        assert len(b['logp'])==4 and 'ABCD'[b['logp'].index(max(b['logp']))]==b['first']
        c['n']+=1
        for f in ('label','first','raw'):c[f]+=int(a[f]==b[f])
        if any(a[f]!=b[f] for f in ('label','first','raw')):different.append(row['slot'])
    assert c==obj['gate']['native_paired'] and different==obj['gate']['different']
    assert min(c['label'],c['first'])<157
    print(obj['model'],obj['edition'],'excluded from scoring',dict(c))

def choose(model,suite='panel'):
    assert suite=='panel' or EXTRA[suite]==model
    folder=X.parent/suite/model
    if not (folder/'p01/probe.json').exists()or read(folder/'p01/probe.json')['pass_gate']:
        return 'p01'
    if (folder/'p02/probe.json').exists()and not read(folder/'p02/probe.json')['pass_gate']:
        if model=='internvl25_8b' and suite=='panel':
            # This edition computes the complete language input on every call.
            # A different prefix batch size cannot be substituted for it.
            path=folder/'p03'
            if (path/'contract.json').is_file():
                cfg=read(path/'contract.json')
                assert cfg['version']=='native_full_internvl25_v1'
                assert cfg['language_cache_between_questions'] is False and cfg['upper_batch']==1
                assert cfg['source']['native_panel.py']==filehash(N/'native_panel.py')
            if (path/'probe.json').is_file() and not read(path/'probe.json')['pass_gate']:
                raise RuntimeError('Native full-question control failed. No result may be scored.')
            return 'p03'
        raise RuntimeError('Second probe rejected, preserve both and use a native run.')
    return 'p02'

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('model',nargs='?')
    ap.add_argument('--verify',action='store_true')
    ap.add_argument('--choice',action='store_true')
    ap.add_argument('--edition',choices=('p01','p02'),default='p01')
    args=ap.parse_args()
    if args.verify:
        files=sorted(T.glob('rejected_*_p??.json'));assert files
        for file in files:verify(file)
    else:
        assert args.model in read(N/'models.json')
        if args.choice:print(choose(args.model))
        else:export(args.model,args.edition)
