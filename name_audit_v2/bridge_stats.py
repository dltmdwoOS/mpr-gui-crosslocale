"""Matched five-arm B200 experiment. Decompose admission, layout, translation replay,
name-only and answer-key effects; never extrapolate absent labels to a new item.
"""
from tables24 import *
from build import FIVE,cross,kinds
from followup_rel_4lang.method_dev.rel_bridge import analyze as an
import bridge24,solver,permutation24 as pr,sys
def file(model,edition):return PROOF/(model+'_bridge'+str(edition)+'.jsonl.gz')
def source(model):
    a=an.rows_for('factorial')
    p=an.results(model,'factorial',a)
    assert len(a)==len(p)==4174
    return {r['id']:x for r,x in zip(a,p,strict=True)}
def labels(f):
    return [f[k]['label'] for k in FIVE],[f[k]['first']for k in FIVE]
def validate_v1(u,model,original):
    ids=sorted(original)
    assert ids==sorted(k for k,r in u.items()if r['split']=='follow'and r['primary1'])
    for j,metric in enumerate(['label','first']):
        a=[labels(original[k])[j]for k in ids]
        y=pa.score(a,v1_original(u,ids))
        rep=SUMMARY['factorial'][model][metric]
        tab=pa.data(ids,y,'v1','source',model,FIVE,pa.source_effects,pa.invalid(a))
        chk(tab,rep['all'])
        assert all((pa.invalid(a)[:,i]).sum()==rep['all']['unparsed'][arm]for i,arm in enumerate(FIVE))
        for key,arr in rep['all']['equal_item_pp'].items():
            row=next(r for r in pa.data(ids,y,'v1','source',model,FIVE,pa.source_effects,equal=True)if r['statistic']==key)
            assert np.allclose(arr,[row[n]for n in ('estimate','lo','hi')],atol=1.1e-7,rtol=0)
def freeze(model,edition):
    folder=X/'final'/model
    complete=read(folder/'complete.json')
    assert complete['status']=='DONE' and complete['sha256']==filehash(folder/'v2.sqlite')
    assert complete['plan']==filehash(folder/'plan.json')
    prior=solver.snap(X/'final',model)
    restored=solver.restore(prior,folder)
    original=source(model)
    first={r['id']:r for r in objs(X/'final/pairs.jsonl.gz')if r['split']=='follow'}
    u=first
    universe=set(original)
    if edition==24:
        plan=bridge24.plan(model)
        out=bridge24.restore(plan)
        u=plan.allr
        universe=plan.universe
    assert all((k in universe)==(r['primary1']or r['primary2'])for k,r in u.items())
    validate_v1(u,model,original)
    records=[]
    # Physical proofs are linked to the immutable SQL receipts via run, unit and prompt hash.
    refs={}
    def savepred(key,r):
        val=[r['raw'],r['first'],r.get('label'),r['prompt_sha256'],r['source'],r['batch']]
        assert refs.setdefault(key,val)==val
    for k in sorted(universe):
        r=u[k]
        vs={}
        if k in original:vs['arch']=labels(original[k])
        if first[k]['primary2']:
            ans={a:restored['v2',(k,a)] for a in FIVE}
            vs['v23']=labels(ans)
            for a,v in ans.items():savepred(('b23',k,a),v)
            if edition==23:
                for group,table in [('slot',prior.before_ref),('linux',prior.linux_ref)]:
                    if (k,'O')not in table:continue
                    temp={a:restored[table[k,a]]for a in FIVE}
                    for a,v in temp.items():savepred((group,k,a),v)
                    vs[group]=labels(temp)
                vs['post']=vs['v23']
        if edition==24:
            for group,name in [('slot','v1'),('linux','linux'),('post','v2'),('edge','edge'),('choice','choice')]:
                if (name,k,'O')not in out:continue
                ans={a:out[name,k,a]for a in FIVE if (name,k,a)in out}
                if len(ans)<len(FIVE):
                    assert not r['primary2'] or name in ('edge','linux')
                    continue
                vs[group]=labels(ans)
                for a,v in ans.items():
                    savepred(plan.pointers[name,k,a],v)
        gold=r['gold2']
        oldshape,oldans=kinds(r['v1']['R'],r['v1']['T'],r['gold1'])
        changed={a:int(cross(r['v1'])[a]!=cross(r['v2'])[a]) for a in FIVE}
        text={name:cross(t) for name,t in [
            ('arch',r['v1']),('slot',r['v1']),
            ('linux',dict(r['v1'],T=r.get('linux_T0',r['v1']['T']))),('post',r['v2'])]}
        stage_edits={a+b:[int(text[a][arm]!=text[b][arm])for arm in FIVE]
                    for a,b in [('arch','slot'),('slot','linux'),('linux','post'),('post','post')]}
        if r['primary2']:
            assert 'slot'in vs and 'post'in vs
            assert all(vs['slot'][j][i]==vs['post'][j][i]for j in (0,1) for i,a in enumerate(FIVE) if not changed[a])
            assert all(vs['post'][j][i]==vs['post'][j][l] for j in (0,1)for i,a in enumerate(FIVE)
                         for l,b in enumerate(FIVE)if cross(r['v2'])[a]==cross(r['v2'])[b])
        tags={col:r[col]for col in ('id','index','category','keep','pending','primary1','primary2','dup1','dup2',
                                    'gold1','gold2','shape','answer_edit','translation')}
        if 'choice'in vs:
            assert pr.applies(r) and r['v2']['T'] and not r['keep']
            assert pr.to_canonical(r['index'],keys(k)[1],gold) is not None
        tags.update(v=vs,oldshape=oldshape,old_answer=oldans,dup_norm2=r.get('dup_norm2'),changed=changed,stage_edits=stage_edits)
        records.append(tags)
    rowsz(file(model,edition),records)
    rowsz(PROOF/f'{model}_bridge{edition}_raw.jsonl.gz',([*key,*z]for key,z in sorted(refs.items())))
    if edition==24:
        # Link every logical condition back to a physical label. Pass IDs alone
        # cannot recover which arm was the representative of a merged alias.
        def links():
            for row in records:
                k=row['id']
                for group,v in row['v'].items():
                    if group=='arch':
                        yield [k,group,[[original[k][a]['raw'],original[k][a]['first']]for a in FIVE]]
                    elif group=='v23':yield [k,group,[['b23',a]for a in FIVE]]
                    else:
                        ver={'slot':'v1','post':'v2'}.get(group,group)
                        keys=[plan.pointers[ver,k,a]for a in FIVE]
                        assert all(i==k for _,i,_ in keys)
                        yield [k,group,[[s,a] for s,_,a in keys]]
        rowsz(PROOF/f'{model}_bridge24_backref.jsonl.gz',links())
    return records
def settings(r,edition):
    return dict(
        symmetric=not r['dup2'],no_thai='th'not in keys(r['id'])[1:],no_pending=not r['pending'],
        changed=any(r['changed'].values()),clean_names=not any(r['changed'].values()),
        no_seed=r['category']!='seed100',outside=r['category']=='outside',
        seed100=r['category']=='seed100',extra212=r['category']=='extra212',
        **({'strict_normalized':not r['dup_norm2'],'omit_addendum':r['index']not in (11,239,344)}if edition==24 else {}),
        **{s:r['shape']==s for s in ('same','stem','options','both')},
        **{s:r['answer_edit']==s for s in ('none','wrong_only','correct_only','correct_and_wrong')})
def compute(model,edition,rows,ledger):
    exp='source_B200_'+str(edition)
    proved='paired_slots_'+str(edition)
    result=[]
    u={x['id']:x for x in rows}
    ids=sorted(u)
    assert len(ids)==len(rows)
    active=np.array([k in u and u[k]['primary2']for k in ids])
    origin=flags(u,ids,lambda r:r['primary1'])
    common=active&origin
    present=lambda v:flags(u,ids,lambda r:v in r['v'])
    assert (present('arch')==origin).all() and sum(origin)==4174
    masks=defaultdict(list)
    for k in ids:
        for key,val in settings(u[k],edition).items():masks[key].append(val)
    selections={s:np.array(v) for s,v in masks.items()}
    choices=present('choice')&origin
    for j,metric in enumerate(['generation','first_label']):
        vars=sorted({g for r in rows for g in r['v']})
        labels={s:np.asarray([u[k]['v'][s][j] if s in u[k]['v'] else [None]*5 for k in ids],dtype=object)for s in vars}
        y1=v1_original(u,ids)
        y2=v2_label(u,ids)
        def scores(s,y):return pa.score(labels[s],y)
        def emit(name,s,y,mask,comparison='all',eq=False):
            assert not (mask & ~present(s)).any()
            addmask(result,ids,scores(s,y),mask,exp,model,FIVE,pa.source_effects,pa.invalid(labels[s]),metric,
                    name,comparison,equal=eq,source='original'if s=='arch'else proved)
        def change(name,x,mask,comparison='all',eq=False):
            addmask(result,ids,x,mask,exp,model,FIVE,pa.source_effects,None,metric,name,comparison,equal=eq,source=proved,diff=True)
        seq=[('arch',y1),('slot',y1),('linux',y1),('post',y1),('post',y2)]
        changes=['batch_only','backend_only','correct_names','rekey_only']
        for eq in [False,True]:
            for name,s,y,mask in [('v1','arch',y1,origin),('common_v1','arch',y1,common),
                     ('same_slots_before','slot',y1,common),('linux_before','linux',y1,common&present('linux')),
                     ('names_before_rekey','post',y1,common),('common_v2','post',y2,common),('v2','post',y2,active)]:
                emit(name,s,y,mask,eq=eq)
            for name,(a,ay),(b,by)in zip(changes,seq,seq[1:]):
                change(name,scores(b,by)-scores(a,ay),common&present(a)&present(b),eq=eq)
            combined=scores('post',y2)-scores('arch',y1)
            assert np.array_equal(combined,sum(scores(b,by)-scores(a,ay)for (a,ay),(b,by)in zip(seq,seq[1:])))
            change('change',combined,common,eq=eq)
            change('same_slot_input_change',scores('post',y1)-scores('slot',y1),common,eq=eq)
            for key in ['symmetric','no_pending','same','stem','options','both','wrong_only','correct_only','correct_and_wrong','none']:
                emit('v2','post',y2,active&selections[key],key,eq)
            emit('v1','arch',y1,origin&flags(u,ids,lambda r:not r['dup1']),'symmetric',eq)
            if edition==24:
                for s in ('v23','edge'):
                    emit(s,s,y2,common&present(s),'old_layer',eq)
                c=common&present('edge')&present('v23')
                change('boundary_extension',scores('edge',y2)-scores('v23',y2),c,eq=eq)
                change('unquoted_extension',scores('post',y2)-scores('edge',y2),common&present('edge'),eq=eq)
                if choices.any():
                    alt=np.where(choices[:,None],labels['choice'],labels['post'])
                    addmask(result,ids,pa.score(alt,y2),active|choices,exp,model,FIVE,pa.source_effects,
                         pa.invalid(alt),metric,'v2','include_choice_mapping',equal=eq,source=proved)
        if not j:
            for key,mask in {**selections,**partition(ids)}.items():
                if key in ['symmetric','no_pending','same','stem','options','both','wrong_only','correct_only','correct_and_wrong','none']:continue
                emit('v2','post',y2,active&mask,key)
            for key,mask in [('symmetric_common',flags(u,ids,lambda r:not r['dup1']and not r['dup2'])),
                             ('clean_common',selections['no_pending']),('changed_common',selections['changed'])]:
                emit('common_v1','arch',y1,common&mask,key)
                emit('common_v2','post',y2,common&mask,key)
                change('change',combined,common&mask,key)
            # Changes in the cluster mixture are described as endpoints. No pairing of disjoint items.
            emit('removed','arch',y1,origin&~active)
            emit('added','post',y2,active&~origin)
        assert not pa.source_effects(scores('post',y2)[active&~selections['both']])['interaction'].any()
        for name,(a,ay),(b,by)in zip(changes,seq,seq[1:]):
            mask=common&present(a)&present(b)
            for i,arm in enumerate(FIVE):
                different=(labels[a][:,i]!=labels[b][:,i])
                score_diff=scores(b,by)[:,i]-scores(a,ay)[:,i]
                ledger.append(dict(model=model,metric=metric,stage=name,arm=arm,n=int(sum(mask)),
                        label_changes=int(sum(different&mask)),wins=int(sum((score_diff>0)&mask)),
                        losses=int(sum((score_diff<0)&mask)),text_changes=int(sum(u[k]['stage_edits'][a+b][i]for k,x in zip(ids,mask)if x))))
        legacy=SUMMARY['factorial'][model][['label','first'][j]]
        tab=[r for r in result if r['metric']==metric and r['weighting']=='pair']
        chk(tab,legacy['all'])
        chk(tab,legacy.get('symmetric_exclusion',legacy['all']),compare='symmetric')
    return result
def run(model,edition,replay=False):
    assert edition in (23,24)
    rows=list(objs(file(model,edition))) if replay else freeze(model,edition)
    log=[]
    val=compute(model,edition,rows,log)
    name=f'bridge{edition}_{model}'
    write(name,val)
    writecsv(D/(name+'_changes.csv'),log)
    for r in val:
        if r['sample'] in ('v1','common_v1','v2')and r['comparison']=='all'and r['statistic']=='RR_TT'and r['metric']=='generation'and r['weighting']=='pair':
            print(now(),model,edition,r['sample'],r['n'],r['estimate'],r['lo'],r['hi'])
if __name__=='__main__':
    if '--baseline'in sys.argv:
        u=meta(True)
        for m in (QW,IV):
            validate_v1(u,m,source(m))
            print(now(),'verified',m)
    else:run(sys.argv[1],int(sys.argv[2]),'--replay'in sys.argv)
