"""Seven-model paired replay: common keys and fixed historical protocols, no numerical mixing.
Sufficient inputs for independent CPU replay use slot keys and parsed + raw outputs.
"""
from tables24 import *
import panel_replay as pp,permutation24 as perm,history_stats as hist,sys
from historical import MODELS
from build import dup
from panel_plan import ARMS
from plan24 import TARGET
from topup import FINAL
from solver import parse_label,readonly
from contextlib import closing
from types import SimpleNamespace
from compile24 import universe
def names(s):
    return dict(ARMS,follow=['O','T','R'],retry=['O','T','R','T_retry'])[s]
def frozen(partial=False):
    u=universe(True) if partial else meta()
    folder=(Y/'partial_panel') if partial else TARGET
    dest=Y/'partial'if partial else PROOF
    table=list(objs(folder/'requests.jsonl'))
    retry={k:(s,x,y) for k,s,x,y in objs(folder/'retry.jsonl')}
    spare={k:v for k,v in objs(folder/'linux.jsonl')}
    add={(k,t,a):x for k,t,a,x in objs(folder/'choice.jsonl')}
    out=defaultdict(dict)
    for a,b in zip(objs(folder/'aliases.jsonl'),objs(folder/'layers.jsonl'),strict=True):
        k,t,j,pre,post=a
        assert a[:3]==b[:3] and j not in out[k,t]
        _,_,_,p23,edge=b
        ln=spare.get(k,pre)if j=='T'else pre
        out[k,t][j]=[pre,post,p23,edge,ln,add.get((k,t,j),post)]
    assert sum(map(len,out.values()))==98152
    rows=[]
    for (k,t),cols in sorted(out.items()):
        r=u[k]
        assert set(cols)==set(ARMS[t])
        slots=[cols[j] for j in ARMS[t]]
        def addrow(t,x,extra=None):
            for v in x:
                for j in v:
                    if j is not None:assert table[j][1]==r['sha']
            rows.append([k,t,list(map(list,zip(*x))),extra])
        addrow(t,slots)
        if t=='OT':
            addrow('follow',slots+[out[k,'rel']['R']])
        if t=='expa':
            tag,a,b=retry[k]
            assert tag=='main'
            addrow('retry',slots+[[a,b,None,None,None,b]])
    rowsz(dest/'slots.jsonl.gz',rows)
    signals=[]
    for k,(s,a,b) in sorted(retry.items()):
        # Write only condition identifiers. No text or outcome was used for inclusion.
        signals.append([k,s,a,b])
    rowsz(dest/'retry_slots.jsonl.gz',signals)
    assert len(ARMS)==4
    rowsz(dest/'inputs.jsonl.gz',([v[0],v[1],sha(v[2])]for v in table))
    print(now(),'slots',len(table),len(rows),flush=True)
    return u
def rawfile(m):return PROOF/(m+'_panel.jsonl.gz')
def export(m,edition='p01',z=None):
    if z is None:z=pp.prepare(m,TARGET,OUT)
    base=z.target/z.m/edition
    answer=pp.unpack(z,base)
    complete=read(base/'complete.json')
    assert complete['n']==len(answer)
    archive=[]
    control=[]
    by={}
    for i,y in answer.items():assert y['label']==parse_label(y['raw'])
    # Keep per-group and per-batch evidence. Per-slot token hashes stay in SQLite,
    # the public digest detects a mismatch without redistributing private paths.
    with closing(readonly(base/'predictions.sqlite')) as db:
        for job,info,run in pp.scan(db,z,'paired',True):
            receipt=[]
            for v,part in enumerate(info['parts']):
                seq=[job['slots'][j]for j in part]
                for j in seq:
                    assert j not in by
                    by[j]=(job['n'],v)
                receipt.append(seq)
            checks=sha(pack([[v['ids'],v['mask'],v['prompt']]for v in info['rows']]))
            archive.append([job['n'],job['digest'],run,info['prefix'],checks,receipt])
        for job,info,run in pp.scan(db,z,'native',True):
            for j,x in zip(job['slots'],info['rows'],strict=True):
                control.append([job['n'],run,job['inspect'],j,x['label'],x['first'],x['raw'],x['prompt']])
    assert set(by)==set(answer)==set(range(len(z.table)))
    rowsz(PROOF/(m+'_batch.jsonl.gz'),archive)
    rowsz(PROOF/(m+'_control.jsonl.gz'),control)
    rowsz(rawfile(m),([i,o['label'],o['first'],o['raw'],o['generation'],*by[i]]for i,o in sorted(answer.items())))
    save(PROOF/(m+'_receipt.json'),dict(complete,contract=read(base/'contract.json'),edition=edition,units=len(archive),
                    native=len(control),batches=sum(len(x[-1])for x in archive),label_digest=filehash(rawfile(m))))
def read_matrix(dest=PROOF):
    data=defaultdict(dict)
    for k,t,x,_ in objs(dest/'slots.jsonl.gz'):
        assert k not in data[t]
        data[t][k]=x
    return data
def trials(m):
    y=[]
    assert filehash(rawfile(m))==read(PROOF/(m+'_receipt.json'))['label_digest']
    for i,a,b,raw,token,n,j in objs(rawfile(m)):
        assert a==parse_label(raw) and len(y)==i and b in 'ABCD'
        y.append([a,b])
    return np.array(y+[[None,None]],dtype=object)
def group(u,t,model,metric,slot,answers,kind,arm,effect,old,new,study,log,ids,extra=True,historic=None,src='paired_B200'):
    rows=[]
    c=old&new
    assert c.any()
    z=np.asarray(slot,dtype=object)
    assert z.shape==(len(ids),6,len(arm))
    ix=np.where(z==None,len(answers)-1,z).astype(np.int32)
    valid=(ix!=len(answers)-1).all(2)
    labels=answers[ix]
    gold1=v1_original(u,ids)
    gold2=v2_label(u,ids)
    x=pa.score(labels[:,0],gold1)
    y=pa.score(labels[:,1],gold2)
    bad=(pa.invalid(labels[:,0]),pa.invalid(labels[:,1]))
    assert valid[old,0].all()and valid[new,1].all()
    conditions=dict(omit_addendum=flags(u,ids,lambda r:r['index']not in (11,239,344)))
    if study in ['expa','follow','retry']:
        conditions.update(symmetric=flags(u,ids,lambda r:not r['dup2']),
               strict_normalized=flags(u,ids,lambda r:not r['dup_norm2']),
               existing_filter=flags(u,ids,lambda r:r['eligible1']))
    if study=='stem':conditions.update(existing_filter=flags(u,ids,lambda r:r['eligible1']))
    rows+=pa.audit_sets(u,ids,x,y,old,new,t,model,arm,effect,bad,metric,kind,
                      extra=extra,source=src,masks=conditions if extra else None)
    def emit(name,a,mask,comparison='all',wrong=None,diff=False,equal=None,knd=kind):
        addmask(rows,ids,a,mask,t,model,arm,effect,wrong,metric,name,comparison,knd,equal,src,diff)
    # Estimate changes in labels and correctness separately even for unchanged inputs.
    changed=ix[:,0]!=ix[:,1]
    for j,code in enumerate(arm):
        cf=c&changed[:,j]
        if historical_for(arm,study,j) and historic is not None:
            file,col=historical_for(arm,study,j)
            present=np.array([k in historic[file] for k in ids])&old
            idx=ARMS[file].index(col)
            a=np.asarray([historic[file][k][int(metric!='generation')][idx]if k in historic[file]else None for k in ids],dtype=object)
            row=dict(archived=int(sum(present)),same_label=int(sum(present&(a==labels[:,0,j]))),
                same_correct=int(sum(present&((a==gold1)==x[:,j]))),
                archive_n_correct=int(sum(present&(a==gold1))),new_before_n_correct=int(sum(present&x[:,j].astype(bool))))
        else:row=dict(archived='',same_label='',same_correct='',archive_n_correct='',new_before_n_correct='')
        log.append(dict(model=model,experiment=t,metric=metric,arm=code,common=int(sum(c)),input_change=int(sum(cf)),
            flips=int(sum(c&(labels[:,0,j]!=labels[:,1,j]))),wins=int(sum(c&(x[:,j]<y[:,j]))),
            losses=int(sum(c&(x[:,j]>y[:,j]))),**row))
        assert not (c & ~changed[:,j] & (labels[:,0,j]!=labels[:,1,j])).any()
    if not extra:return rows
    # Separate input edits from corrected keys and sample removal. All are paired.
    unlocked=pa.score(labels[:,1],gold1)
    emit('names_before_rekey',unlocked,c,wrong=bad[1])
    emit('input_change',unlocked-x,c,diff=True)
    emit('rekey_only',y-unlocked,c,diff=True)
    emit('added',y,new&~old,wrong=bad[1])
    emit('removed',x,old&~new,wrong=bad[0])
    if study!='retry':
        for step,v in [('version23',2),('edge',3),('linux_before',4)]:
            emit(step,pa.score(labels[:,v],gold1),c&valid[:,v],wrong=pa.invalid(labels[:,v]))
        for step,i,j in [('backend_only',0,4),('controlled_input',4,1),('unquoted_extension',3,1),
                         ('boundary_extension',2,3)]:
            emit(step,pa.score(labels[:,j],gold1)-pa.score(labels[:,i],gold1),
                 c&valid[:,i]&valid[:,j],diff=True)
        # Include restored option permutations only where the answer identity is common
        # in the canonical order. C and F use the GUI-local order; all others use q.
        extra_choice=flags(u,ids,lambda r:perm.applies(r))&old&~new&valid[:,5]
        if extra_choice.any():
            with_choice=y.copy()
            wrong=bad[1].copy()
            for ix0 in np.where(extra_choice)[0]:
                k=ids[ix0]
                p,q,g=keys(k)
                j=u[k]['index']
                answer=perm.to_canonical(j,q,u[k]['gold2'])
                for h,col in enumerate(arm):
                    val=labels[ix0,5,h]
                    with_choice[ix0,h]=int(perm.to_canonical(j,g if col in ['C','F']else q,val)==answer)
                    wrong[ix0,h]=val is None
            emit('v2',with_choice,new|extra_choice,'include_choice_mapping',wrong)
    cuts={'no_pending':flags(u,ids,lambda r:not r['pending']),
        'input_change':changed.any(1),'no_input_change':~changed.any(1),
        'outside':flags(u,ids,lambda r:r['category']=='outside'),
        'seed100':flags(u,ids,lambda r:r['category']=='seed100'),
        'extra212':flags(u,ids,lambda r:r['category']=='extra212')}
    if study in ('expa','follow'):
        diff=flags(u,ids,lambda r:not r['dup1'] and not r['dup2'])
        cuts['symmetric_common']=diff
        emit('v1',x,old&flags(u,ids,lambda r:not r['dup1']),'symmetric',bad[0])
        for k in ['shape','answer_edit']:
            for value in sorted({u[idx][k]for idx in ids}):
                sel=flags(u,ids,lambda r:r[k]==value)
                emit('v2',y,new&sel,k+'_'+value,bad[1])
        for k,flag in [('all',np.ones(len(new),bool)),('symmetric_common',diff)]:
            for label,v,w,s in [('v1',x,bad[0],old),('v2',y,bad[1],new)]:
                if k!='all':continue
                emit(label,v,flag&s,'alt_weight',w,equal=kind!='otr')
    for key,mask in cuts.items():
        a=c&mask
        emit('common_v1',x,a,key,bad[0])
        emit('common_v2',y,a,key,bad[1])
        emit('change',y-x,a,key,diff=True)
    if study not in ('OT','retry'):
        for key,mask in partition(ids).items():
            emit('v2',y,new&mask,key,bad[1])
    return rows
def historical_for(arm,study,j):
    name=arm[j]
    if name=='T_retry':return None
    if study=='follow':return ('rel','R')if name=='R' else ('OT',name)
    if study=='retry':return ('expa',name)
    return (study,name)
def cohorts():
    return [('rel_D','rel','dependent',pa.orcf,'orcf'),('rel_I','rel','independent',pa.orcf,'orcf'),
            ('expa','expa',None,pa.otr,'otr'),('stem','stem',None,pa.stem,'stem'),
            ('follow','follow',None,pa.otr,'paired'),
            ('OT','OT',None,lambda x:{'T_O':x[:,1]-x[:,0]},'paired'),
            ('OTR_retry','retry',None,hist.retry_diff,'paired')]
def sample(u,t,cat,ids):
    if t=='rel':
        target=flags(u,ids,lambda r:r['dep']==cat)
        return (flags(u,ids,lambda r:r['eligible1'])&target,flags(u,ids,lambda r:r['eligible2'])&target)
    if t in ('expa','follow','retry'):
        return flags(u,ids,lambda r:r['primary1']),flags(u,ids,lambda r:r['primary2'])
    return np.ones(len(ids),bool),flags(u,ids,lambda r:r['keep'])&flags(u,ids,lambda r:t!='OT' or r['translation']!='failed_first_generation')
def analyze_model(m,u,db,ans,history=None,full=True,only=False):
    results=[]
    log=[]
    for name,t,cat,func,kind in cohorts():
        if only and t!='rel':continue
        ids=sorted(k for k in db[t]if not cat or u[k]['dep']==cat)
        old,new=sample(u,t,cat,ids)
        assert sum(old)==dict(rel=(3576 if cat=='dependent' else 716) if only else (8922 if cat=='dependent'else 1792),
                    expa=4736,stem=4740,follow=4174,OT=6200,retry=4736)[t]
        slots=[db[t][k]for k in ids]
        for j,metric in enumerate(['generation','first_label']):
            results+=group(u,name,m,metric,slots,ans[:,j],kind,names(t),func,old,new,t,log,extra=full and not j,
                    ids=ids,historic=history)
        if t not in ('OT','retry') and not only:
            v=np.asarray([hist.suff(k)for k in ids])
            if not v.any():continue
            results+=group(u,name+'_4lang',m,'generation',slots,ans[:,0],kind,names(t),func,old&v,new&v,
                              t,log,extra=False,ids=ids,historic=history)
        if full:print(now(),name,m,len(results),flush=True)
    return results,log
def run(m,replay=False,edition='p01'):
    if not replay:export(m,edition)
    u=meta(True)
    rows,log=analyze_model(m,u,read_matrix(),trials(m),hist.records(m))
    write('panel_'+m,rows)
    writecsv(D/(m+'_shifts.csv'),log)
    return rows
if __name__=='__main__':
    if '--freeze'in sys.argv:frozen()
    else:
        from recovery import choose
        replay='--replay'in sys.argv
        run(sys.argv[1],replay,'p01' if replay else choose(sys.argv[1]))
