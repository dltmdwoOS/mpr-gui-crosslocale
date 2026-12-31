"""Audit the Phase B ordered-batch cache and recover both labels for the screen controls.

The published donor-screen tables contain only correctness. The archived four-slot records
are required to rekey. Never convert False into a guessed letter.
"""
from tables24 import *
from followup_rel_4lang.method_dev.heldout_followup import phase_b as b
from mpr_crosslocale.inference.answer_parser import parse_label
import sys
B=M/'artifacts/rel_phase_b_v1'
OLD=M/'artifacts/rel_additional_v1_recovered'
SCR=M/'artifacts/review_v1'
REPORT=M/'reports/phase_b'
SPLITS={'development':'dev','heldout':'follow'}
def rel_id(r):
    k='::'.join(r[a]for a in ('parallel_id','source_language','gui_language'))
    assert r['pair_id']=='cross_locale::{}::q={}::gui={}'.format(*keys(k))
    return k
def replay(m,split,u):
    cases=jsonz(REPORT/(m+'_'+split+'.json.gz'))
    c=read(OLD/m/'contract.json')
    assert c['ready_sha256']==filehash(OLD/'ready.json') and c['batch_size']==4
    seed={}
    if m==QW and split=='heldout':
        base={n:list(objs(OLD/'heldout'/(n+'.jsonl.gz'))) for n in b.p.oi.BASELINES}
        seed,reason=b.prev.seed_instruct(base,c['hardware'],c['software'],False)
        assert reason==c['reuse'] and c['reuse_sha256']==b.p.digest(b.prev.seed_as_json(seed))
    orig,known,prior=b.restore(m,split,seed)
    assert orig==list(objs(OLD/split/'original.jsonl.gz'))
    assert len(orig)==len(cases['rows'])==len({rel_id(r)for r in orig}) and len(orig)%4==0
    keys0=[rel_id(r)for r in orig]
    native=read(OLD/m/split/'summary.json')['new_rows']
    ready=read(OLD/'ready.json')
    more=read(B/'plan.json')
    for i,(r,k,entry)in enumerate(zip(orig,keys0,cases['rows'],strict=True)):
        a=u[k]
        assert a['sha']==r['image_sha256'] and a['split']==SPLITS[split] and r['question_raw']==join(a['v1']['O'])==join(a['v2']['O'])
        assert a['gold1']==r['gold_answer']==entry[4] and a['dep']==entry[3] and k=='::'.join(entry[:3])
    counts=[];screen={};modes={}
    correct=jsonz(M/'reports/review'/m/'correct.json.gz')if split=='heldout'else None
    arm_order=cases['arms']+(['other_family','same_family']if split=='heldout'else [])
    first={}
    for j,name in enumerate(arm_order):
        donated=name.endswith('_family')
        w=SCR/m if donated else B/m/split
        who=SCR if donated else B if name.startswith('b_')else OLD/split
        path=who/((split+'_'+name[2:]if name.startswith('b_')else name)+'.jsonl.gz')
        rows=list(objs(path))
        if name.startswith('b_'):assert filehash(path)==more['manifest'][path.name]
        elif not donated:assert filehash(path)==ready['manifests'][split][name]
        assert all(dict(a,question_raw=v['question_raw'])==v for a,v in zip(orig,rows,strict=True))
        order=b.prev.batch_keys(rows)
        if name in prior:
            vals=prior[name]
            fresh=native[name]
        else:
            todo=[r for i,seq in enumerate(order)if seq not in known for r in rows[i*4:i*4+4]]
            ps=b.prev.score.read_predictions(w,name,todo,4)
            fresh=len(todo)
            assert len(ps)==fresh
            if not donated:assert fresh==more['counts'][m+'/'+split][name]
            vals={}
            for seq in order:
                if not seq in known:known[seq]=[ps[z]for z,_ in seq]
                vals.update((row['pair_id'],row)for row in known[seq])
        assert len(vals)==len(orig)
        nedit=0;noflip=0;unparsed=0
        screen[name]=[]
        for i,(r,k,o,entry) in enumerate(zip(rows,keys0,orig,cases['rows'],strict=True)):
            pred=vals[r['pair_id']]
            scored=[parse_label(pred['response']),pred['scored_label'],pred['prompt_tokens']]
            changed=(o['question_raw']!=r['question_raw'])
            nedit+=changed
            unparsed+=scored[0]is None
            if not donated:
                assert scored==entry[5][j]
                assert first.setdefault((i,r['question_raw']),j)==entry[6][j]
                assert changed==(entry[6][j]!=0)
            if correct and name in ('original','proposed','other_family','same_family'):
                assert int(scored[0]==u[k]['gold1'])==correct[r['pair_id']][name]
            if name=='original':modes[k]=scored[0]
            noflip+=(not changed and modes[k]!=scored[0])
            if donated:screen[name].append([*scored,int(changed)])
        logical=len(keys0)
        counts.append(dict(model=m,split=split,arm=name,n=logical,raw_this_run=fresh,
             previous_batch=logical-fresh,n_changed=nedit,unparsed=unparsed,same_text_label_change=noflip,
             hash=filehash(path),ordered_batch_hash=sha(pack(order)),n_rekey=sum(u[k]['gold1']!=u[k]['gold2']and u[k]['keep']for k in keys0)))
    if correct:
        # Screen labels as originally generated. No change to donor identities or OCR.
        rowsz(PROOF/(m+'_screen.jsonl.gz'),([k,screen['same_family'][i],screen['other_family'][i]]for i,k in enumerate(keys0)))
    print(now(),m,split,len(keys0),len(counts),sum(t['raw_this_run']for t in counts),flush=True)
    return counts
def run():
    u=meta(True)
    entries=[]
    for m,s in itertools.product((QW,IV),SPLITS):entries.extend(replay(m,s,u))
    writecsv(D/'phaseB_batch_audit.csv',entries)
if __name__=='__main__':run()
