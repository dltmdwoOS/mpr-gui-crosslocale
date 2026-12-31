"""Fixed thresholds and original rankings only. Always evaluate a separate reference AFTER editing."""
from tables24 import *
from compile24 import universe,maps
from followup_rel_4lang.method_dev.heldout_followup import ranking_dev as r,ranking_cross as c,phase_c as pc
import sys
NAMES=['labse','bge_m3','e5','relative','rrf','csls','ratio','csls_relative','ratio_relative',
       'rescue_labse','rescue_relative','rescue_ce_name','rescue_ce_context','rescue_csls']
PHASE={'proposed':'labse','ratio80':'ratio80','relative_matched':'relative','absolute_matched':'absolute_matched'}
CROSS=r.ROOT.with_name('ranking_cross_v1')
def plans():
    frozen=read(CROSS/'summary.json')
    report=read(M/'reports/ranking_dev/results.json')
    ratios=read(M/'reports/phase_c/results.json')
    data,ordered=r.inputs()
    # Read archived rescue thresholds and exact, ordered cross-encoder scores only.
    banks={name:r.bank(name)for name in r.MODELS}
    arms,_=r.rank_all(data,banks)
    assert (CROSS/'cross_scores.json').exists()
    c.add_cross(arms,data,banks['labse'],CROSS)
    raw=arms.pop('csls_gap')
    for name in ('labse','relative',*c.TAGS,'csls'):
        alt=raw if name=='csls'else arms[name]
        thresholds=frozen['rescue_cuts'][name]
        arms['rescue_'+name]={k:r.rescue(arms['labse'][k],alt[k],thresholds[x['fold']])for k,x in data.items()}
    cuts=dict(frozen['cuts'])
    arms['ratio80']=arms['relative'];arms['absolute_matched']=arms['labse']
    assert PHASE.keys()==ratios['cuts'].keys()
    for name,tag in PHASE.items():
        assert cuts.setdefault(tag,ratios['cuts'][name])==ratios['cuts'][name]
    assert NAMES==frozen['arms']and set(cuts)==set(NAMES+['ratio80','absolute_matched'])
    out={}
    for name,ls in cuts.items():
        out[name]=[r.edit(v,arms[name][k],ls[v['fold']])for k,v in data.items()]
        if name in NAMES and name!='labse':
            fr=CROSS/(name+'.jsonl.gz')
            assert filehash(fr)==frozen['input_sha256'][name]
            if name in report['arms']:
                assert filehash(r.ROOT/fr.name)==report['input_sha256'][name]
                assert list(objs(fr))==list(objs(r.ROOT/fr.name))
            for row,(new,_),ori in zip(objs(fr),out[name],ordered,strict=True):
                assert row==dict(ori,question_raw=new+ori['question_raw'][len(ori['question_raw'])-len(row['question_raw'])+len(new):])
    for i,(k,row)in enumerate(data.items()):
        assert row['frozen']==r.p.render(r.p.fields(dict(row,question_stem=out['labse'][i][0])))
    return data,ordered,arms,out,frozen,ratios
def outcomes(u,ordered,ids,data,out):
    # With a matching whole-batch result the cached prediction is exact. Otherwise
    # report bounds only and never count single-row substitutions as new inference.
    estimates=[];table=[]
    for model in pc.MODELS:
        records=pc.READ(r.OUT/model/'development/outcomes.jsonl.gz')
        assert [s['meta']for s in records]==ordered
        idx={k:[z['question_raw']for z in pc.READ(r.OLD/'development'/(k+'.jsonl.gz'))]
             for k in ('proposed','original','margin_000','margin_005','margin_015','margin_020')if k in records[0]['arms']}
        before=np.array([s['arms']['proposed'][0] for s in records],dtype=object)
        for name,changes in out.items():
            new=[r.p.render(r.p.fields(dict(data[k],question_stem=a)))for k,(a,_) in zip(ids,changes,strict=True)]
            if name=='labse':assert new==idx['proposed']
            hits=[];batches=[]
            for i,v in enumerate(new):
                at=i//4*4
                match=next((a for a,x in idx.items()if new[at:at+4]==x[at:at+4]),None)
                fallback=next((a for a,x in idx.items()if v==x[i]),None)
                hits.append(fallback);batches.append(match)
            for version in (1,2):
                keep=flags(u,ids,lambda a:version==1 or a['keep'])
                gold=pa.gold(u,ids,'gold'+str(version))
                for view,source in [('row_simulation',hits),('whole_batch',batches)]:
                    known=keep&np.array([bool(s)for s in source])
                    guessed=np.array([rec['arms'][s][0]if s else 'unobserved'for rec,s in zip(records,source)],dtype=object)
                    x=(before==gold).astype(int)
                    y=(guessed==gold).astype(int)
                    z=int(sum(y[known]-x[known]));miss=int(sum(keep&~known))
                    minimum=z-int(sum(x[keep&~known]))
                    estimates.append(dict(model=model,sample='v'+str(version),trial=name,view=view,n=sum(keep),known=sum(known),
                                  not_recovered=miss,net_on_known=z,net_low=minimum,net_high=minimum+miss,
                                  proxy_source='archived phase B estimates only'))
                    if miss==0 and name!='labse':
                        a=[k for k,b in zip(ids,keep)if b]
                        vals=np.stack([x,y],axis=1)[keep]
                        table.extend(pa.data(a,vals,'v'+str(version),'ranking_exploratory_'+view,model,['V1',name],
                                       lambda x:{name+'_V1':x[:,1]-x[:,0]},comparison='policy_'+name,source='simulation/'+view))
    writecsv(D/'ranking_bounds.csv',estimates);write('ranking_estimates',table)
def run():
    data,original,arms,out,old,control=plans()
    u=universe(True)
    m1,_,_,m2=maps()
    ids=list(data)
    counts=defaultdict(Counter);table=[];affected=[];lang=defaultdict(Counter)
    for version,ms in [(1,m1),(2,m2)]:
        score=[];kept=[]
        for i,(k,row) in enumerate(data.items()):
            z=u[k]
            if version==2 and not z['keep']:continue
            kept.append(k)
            tag='v'+str(version)
            m=ms[z['index']];text=row[Q];truth=z[tag]['R'][Q]
            assert z[tag]['O'][Q]==text
            need={p:r.w.norm(t)for p,t in r.expected(row,m).items()if t and r.w.norm(t)!=r.w.norm(text[slice(*p)])}
            base,chosen=out['labse'][i]
            observed=[]
            for name,plan in out.items():
                new,cur=plan[i]
                if name.startswith('rescue_'):assert chosen.items()<=cur.items()
                hit=new==truth
                observed.append(int(hit))
                co=counts[version,name]
                co.update(n=1,edited=int(new!=text),edits=len(cur),required=len(need),exact=int(hit),
                          exact_changed=int(hit and truth!=text),aligned=sum(need.get(pos)==r.w.norm(t) for pos,t in cur.items()),
                          gains=int(hit and base!=truth),losses=int(not hit and base==truth),delta_inputs=int(new!=base))
                lang[version,name,row['gui_language']].update(n=1,exact=int(hit))
                for pos,target in need.items():
                    if pos not in arms['labse'][k] or target not in row['inventory']:continue
                    top=int(r.w.norm(arms[name][k][pos].winner)==target)
                    prev=int(r.w.norm(arms['labse'][k][pos].winner)==target)
                    co.update(eligible=1,top1=top,promoted=int(top>prev),demoted=int(top<prev))
            score.append(observed)
        fn=lambda x:{n+'_LaBSE':x[:,j]-x[:,0]for j,n in enumerate(out)if j}
        table+=pa.data(kept,np.asarray(score),tag,'ranking_Rstem','editor',list(out),fn,
                       metric='exact_Rstem',source='frozen folds and weights')
        if version==1:
            for n in NAMES:
                for key,value in old['counts'][n].items():
                    if key in ['precision','recall']:continue
                    assert counts[1,n][key]==value,(n,key,counts[1,n],value)
            for tag_,name in PHASE.items():
                for key,label in [('required','required'),('edited','edited'),('edits','applied'),('aligned','correct'),('exact','exact')]:
                    assert counts[1,name][key]==control['alignment'][tag_][label]
    writecsv(D/'ranking_proxy.csv',[dict(sample='v'+str(v),arm=n,**co,
              precision=co['aligned']/co['edits'],recall=co['aligned']/co['required'],top1_rate=co['top1']/co['eligible'])
              for (v,n),co in counts.items()])
    writecsv(D/'ranking_gui.csv',[dict(sample='v'+str(v),arm=n,gui=g,**co) for (v,n,g),co in sorted(lang.items())])
    write('ranking',table)
    outcomes(u,original,ids,data,out)
    for v in (1,2):print(now(),'checked',v,counts[v,'labse'])
if __name__=='__main__':run()
