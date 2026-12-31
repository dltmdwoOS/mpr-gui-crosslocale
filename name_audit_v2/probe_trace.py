"""Independently reconcile native/prefix controls, inherited aliases and actual token identities."""
from collections import Counter,defaultdict
from pathlib import Path
import argparse,csv,hashlib,json,sqlite3,gzip,math

N=Path(__file__).resolve().parent
P=N/'reviewed/predictions'
OUT=N/'reviewed/primary/trace'
X=N/'work/v24/panel'
DESIGN=OUT/'probe_design.csv'

def lines(p):
    with (gzip.open if p.suffix=='.gz'else open)(p,'rt',encoding='utf-8') as f:
        yield from map(json.loads,f)
def save(p,rows):
    with p.open('w',encoding='utf-8',newline='')as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def load(p):
    with p.open(encoding='utf-8',newline='')as f:return list(csv.DictReader(f))
def digest(p):
    with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def prepare():
    slots={}
    for group in lines(X/'screens.jsonl'):
        for pos in group['checks']:
            assert pos not in slots
            slots[pos]=dict(slot=pos,screen_group=group['n'],image_sha=group['sha'])
    assert len(slots)==160
    seen=set();changed=set()
    aliases=defaultdict(set)
    for key,_,_,before,after in lines(X/'aliases.jsonl'):
        seen.add(before)
        if after is not None and before!=after:changed.update([before,after])
        for k in (before,after):
            if k in slots:aliases[k].add(key)
    cells=Counter()
    for j,(identity,h,_,_,_,representative,_)in enumerate(lines(X/'requests.jsonl')):
        if j not in slots:continue
        row=slots[j]
        assert h==row['image_sha'] and representative in aliases[j]
        split=[p.rsplit('::',2)for p in aliases[j]]
        gui=representative.rsplit('::',1)[1]
        aligned=sorted(p+'::'+l+'::'+g for p,l,g in split if l==g)
        if j<16:
            assert aligned and j not in changed
            case='matched_alias'
            rep=aligned[0]
        else:
            case=('before' if j in seen else 'after') if j in changed else 'unchanged'
            cells[gui,case]+=1
            rep=representative
            assert rep.rsplit('::',2)[1]!=gui
        row.update(cell=case,chosen_key=rep,representative=representative,
          gui_count=len({g for p,l,g in split}),matched_aliases=len(aligned),
          distinct_keys=len(aliases[j]),input_sha=identity)
    assert len(cells)==18 and set(cells.values())=={8}
    save(DESIGN,[slots[i]for i in sorted(slots)])
    print('160 unique inputs checked, 18 strata of 8 and 16 with a matched alias')
def export(model,live=False):
    loc=X/model
    if live:edition='p01'
    else:
        rc=json.loads((P/(model+'_receipt.json')).read_text())
        edition=rc['edition']
        assert digest(loc/edition/'predictions.sqlite')==rc['sha']
    db=sqlite3.connect((loc/edition/'predictions.sqlite').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        rows=[];ix=0
        with (loc/edition/'probe.json').open() as f:gate=json.load(f)
        assert gate['pass_gate']
        # The SQLite ordinal is a batch number. The gate counts individual rows.
        old=json.loads((loc/'historic_checks.json').read_text())['controls']
        offset=len(old)
        assert sum(len(t['slots'])for t in old)==gate['original_native']['n']
        native=[]
        for n,record in db.execute("select n,answers from units where stage='native' and n>=? order by n",(offset,)):
            assert n==len(native)+offset
            single,=json.loads(record)['rows']
            native.append(single)
        for g in lines(X/'screens.jsonl'):
            if not g['checks']:continue
            item=db.execute("select answers,digest from units where stage='paired' and n=?",(g['n'],)).fetchone()
            v=json.loads(item[0])
            assert g['digest']==item[1]
            for j in g['checks']:
                ref=native[ix];ix+=1
                a=g['slots'].index(j);trial=v['rows'][a]
                for k in ('length','prompt','mask','ids'):assert ref[k]==trial[k]
                assert ref['media']==v['media'] and len(ref['media'])==64
                batch,=[b for b in v['parts']if a in b]
                gap=max(v['rows'][i]['length']for i in batch)-ref['length']
                pr=trial['logp']
                assert len(pr)==4 and all(map(math.isfinite,pr))and trial['first']=='ABCD'[pr.index(max(pr))]
                top=sorted(pr,reverse=True)
                rows.append(dict(slot=j,native_index=offset+ix-1,model=model,
                      ids_sha=ref['ids'],mask_sha=ref['mask'],pixels_sha=ref['media'],prompt_sha=ref['prompt'],
                      prefix=v['prefix'],tokens=ref['length'],suffix_batch=len(batch),padding=gap,
                      native_label=ref['label'],paired_label=trial['label'],native_first=ref['first'],paired_first=trial['first'],
                      raw_match=int(ref['raw']==trial['raw']),logp_top2_gap=round(top[0]-top[1],6)))
    finally:db.close()
    assert ix==len(native)==160
    for a in ['label','first']:
        assert sum(r['native_'+a]==r['paired_'+a] for r in rows)==gate['native_paired'][a]
    assert sum(r['raw_match']for r in rows)==gate['native_paired']['raw']
    if live:
        print('probe concluded, no output written')
    else:
        save(OUT/('probe_'+model+'.csv'),sorted(rows,key=lambda x:x['slot']))
        verify(model)
def verify(m):
    design={int(d['slot']):d for d in load(DESIGN)}
    test=load(OUT/('probe_'+m+'.csv'))
    control={j:(y or '',z,raw,prompt)for _,_,used,j,y,z,raw,prompt in lines(P/(m+'_control.jsonl.gz'))if used}
    found={j:(y or '',z,raw,group)for j,y,z,raw,_,group,_ in lines(P/(m+'_panel.jsonl.gz'))if j in design}
    assert set(control)==set(found)==set(design)
    assert len(test)==len(design)==160 and len({d['slot']for d in test})==160
    mismatched=[]
    for row in test:
        j=int(row['slot'])
        y,z,raw,prompt=control[j]
        a,b,text,group=found[j]
        assert str(group)==design[j]['screen_group']
        assert [row[k]for k in ('native_label','native_first','paired_label','paired_first','prompt_sha')]==[y,z,a,b,prompt]
        assert int(row['raw_match'])==int(text==raw)
        assert int(row['tokens'])>int(row['prefix']) and float(row['logp_top2_gap'])>=0
        if (a,b,text)!=(y,z,raw):mismatched.append(j)
    receipt=json.loads((P/(m+'_receipt.json')).read_text())
    gate=receipt['gate']
    if receipt['edition']=='p03':
        cfg=receipt['contract']
        assert m=='internvl25_8b' and cfg['version']=='native_full_internvl25_v1'
        assert cfg['language_cache_between_questions'] is False and cfg['upper_batch']==1
        assert cfg['source']['native_panel.py']==digest(N/'native_panel.py')
        assert all(t['suffix_batch']=='1' and t['padding']=='0' for t in test)
        assert receipt['batches']==receipt['n']
        slots=[part for *_,parts in lines(P/(m+'_batch.jsonl.gz')) for part in parts]
        assert len(slots)==receipt['n'] and all(len(part)==1 for part in slots)
        assert sorted(part[0] for part in slots)==list(range(receipt['n']))
    assert sorted(gate['different'])==sorted(mismatched)
    print(m,len(test),'matched token and image fingerprints, any difference',len(mismatched))

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--design',action='store_true')
    cli.add_argument('--live',action='store_true',help='inspect already sealed calibration rows without writing results')
    cli.add_argument('--verify',action='store_true')
    cli.add_argument('model',nargs='?')
    a=cli.parse_args()
    if a.design:prepare()
    elif a.verify:
        for name in json.loads((N/'models.json').read_text()):verify(name)
    else:export(a.model,a.live)
