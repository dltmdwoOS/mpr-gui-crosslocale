"""Replay frozen 6x6 V1. Reference labels are only unblinded after every decision is checked."""
from tables24 import *
from compile24 import maps,universe
from autos24 import REP,relid,E
from followup_rel_4lang.method_dev.stem_only import worker as w
from followup_rel_4lang.method_dev.heldout_followup.diagnostics import expected
from build import nor
def getbank():
    vectors={}
    for z in csvrows(E/'B3_vector_banks.csv'):
        p=(ROOT/z['file']).resolve()
        assert p.is_relative_to(ROOT.parent)and filehash(p)==z['sha256']
        with np.load(p,allow_pickle=False)as bank:
            assert int(z['n'])==len(bank['matrix'])
            vectors.update(zip(bank['texts'].tolist(),bank['matrix'],strict=True))
    return vectors
def hashed(obj):return sha(pack(obj))
def gettrace():return jsonz(REP/'rel/retrieval.json.gz')
def replay():
    trace=gettrace()
    vectors=getbank()
    missing=set();res={};arrays=0
    for x in objs(REP/'rel/localized_questions.jsonl.gz'):
        if x['dimension']!='rel' or x['source_language']==x['gui_language']:continue
        k=relid(x)
        s=x['original_stem']
        q=hashed(dict(source_language=x['source_language'],question_stem=s))
        g=hashed([x['image_sha256'],x['gui_language']])
        names=trace['sources'][q];labels=w.inventory_labels(trace['images'][g])
        y=w.rewrite(dict(question_stem=s,options=x['options']),names,labels,vectors,.1)
        assert all(y[a]==x[a]for a in (Q,'edits','abstentions'))
        assert k not in res
        choices=sorted(labels.values())
        part={}
        for name in names:
            pos=w.locate(s,name)
            if not pos:continue
            status='empty'
            if w.norm(name)in labels:status='visible'
            elif choices:
                actual=np.stack([vectors[t]for t in choices])@vectors[name]
                if name in trace['scores'].get(g,{}):
                    assert np.array_equal(actual,np.asarray(trace['scores'][g][name],dtype=np.float32))
                    arrays+=1
                order=np.argsort(-actual,kind='stable')
                top=choices[order[0]]
                rank={w.norm(choices[j]):i+1 for i,j in enumerate(order)}
                gap=float(actual[order[0]])-float(actual[order[1]])if len(order)>1 else 2.
                status='gap' if gap<.10 else 'possible'
                if status=='possible'and (w.NUMBER.findall(name)!=w.NUMBER.findall(top)or w.IDENTIFIER.findall(name)!=w.IDENTIFIER.findall(top)):status='identifier'
                part[pos]=(status,rank,gap)
                continue
            part[pos]=(status,{},None)
        if choices and any(n not in trace['scores'].get(g,{})for n in names):missing.add(x['pair_id'])
        edits={(e['start'],e['end']):w.norm(e['replacement'])for e in x['edits']}
        res[k]=(s,y[Q],part,edits,labels)
    assert len(res)==10980 and missing=={r['pair']for r in csvrows(E/'B3_recovered.csv')}
    print(now(),'verified frozen edits',len(res),'stored score arrays',arrays,'recovered',len(missing),flush=True)
    return res
def unit(k,z,ms,v,obs):
    s,new,part,edits,labels=obs
    p,q,g=keys(k)
    assert z[v]['O'][Q]==s
    truth=z[v]['R'][Q]
    need=expected({Q:s,'source_language':q,'gui_language':g,'pair_id':k},ms[z['index']])
    assert all(need.values())
    changed={pos:w.norm(t)for pos,t in need.items()if w.norm(t)!=w.norm(s[slice(*pos)])}
    correct=sum(t==changed.get(pos)for pos,t in edits.items())
    data=dict(pairs=1,exact=int(new==truth),requires_text_change=int(truth!=s),
         changed_exact=int(new==truth and truth!=s),extracted=len(part),expected=len(need),located=len(part.keys()&need.keys()),
         required=len(changed),modified_rows=int(bool(edits)),edits=len(edits),aligned=correct,unmatched_edits=len(edits)-correct,
         target_in_inventory=sum(t in labels for t in changed.values()),
         all_target_in_inventory=int(bool(changed)and all(t in labels for t in changed.values())),
         required_rows=int(bool(changed)),all_found=int(bool(need)and need.keys()<=part.keys()),ref_rows=int(bool(need)),
         all_aligned=int(bool(changed)and all(edits.get(pos)==t for pos,t in changed.items())),edits_off_reference=sum(pos not in need for pos in edits))
    sides=[]
    for pos,t in changed.items():
        status,rank,gap=part.get(pos,('miss',{},None))
        n=rank.get(t,0)
        present=t in labels
        exposed=bool(rank)and present
        if status=='miss':cause='unlocated'
        elif status=='visible':cause='already_visible'
        elif not present:cause='target_not_in_ocr'
        elif n!=1:cause='rank_below_top1'
        elif status=='gap':cause='margin_on_top1'
        elif status=='identifier':cause='identifier'
        elif pos not in edits:cause='overlap'
        else:
            assert edits[pos]==t;cause='aligned'
        sides.append(dict(pair=k,version=v,span='%s-%s'%pos,stage=cause,screen_candidate=int(present),rank=n,exposed=int(exposed),
                          gap=''if gap is None else round(gap,7),edited=int(pos in edits),correct=int(edits.get(pos)==t)))
    assert sum(r['correct']for r in sides)==correct==sum(r['stage']=='aligned'for r in sides)
    data.update(exposed=sum(r['exposed']for r in sides),top1=sum(r['rank']==1 for r in sides),top3=sum(0<r['rank']<=3 for r in sides))
    for stage in ('unlocated','already_visible','target_not_in_ocr','rank_below_top1','margin_on_top1','identifier','overlap'):
        data[stage]=sum(r['stage']==stage for r in sides)
    return data,sides
def run():
    evidence=replay()
    u=universe(True);m1,_,_,m2=maps()
    count=defaultdict(Counter);sp=[];stages=[];si=[]
    for k,obs in sorted(evidence.items()):
        z=u[k]
        for v,ms in [('v1',m1),('v2',m2)]:
            if not z[v]:continue
            d,b=unit(k,z,ms,v,obs);sp+=b
            stages.append(dict(pair=k,version=v,**d))
            for sample in (['v1']+(['common_v1']if z['keep']else []) if v=='v1' else ['v2']if z['keep']else []):
                for s in ['real','gui_'+keys(k)[2],'query_'+keys(k)[1],z['dep'],'part_'+z['split']]+(['eligible','eligible_'+z['dep']]if z['eligible1']else[])+(['unambiguous_source']if not z['pending']else []):
                    count[sample,s].update(d)
    def ratio(c,a,b):return round(100*c[a]/c[b],4)if c[b]else ''
    for (sample,group),z in count.items():
        assert z['required']==sum(z[t]for t in ('unlocated','already_visible','target_not_in_ocr','rank_below_top1','margin_on_top1','identifier','overlap','aligned'))
        si.append(dict(sample=sample,group=group,**z,extract_recall=ratio(z,'located','expected'),
             extract_precision=ratio(z,'located','extracted'),ocr=ratio(z,'target_in_inventory','required'),
             top1_when_scored=ratio(z,'top1','exposed'),precision=ratio(z,'aligned','edits'),
             recall=ratio(z,'aligned','required'),exact_pct=ratio(z,'exact','pairs'),changed_exact_pct=ratio(z,'changed_exact','requires_text_change')))
    assert count['v1','real']['pairs']==10950 and count['v2','eligible']['pairs']==9566
    gzrows(D/'retrieval_occurrences.csv.gz',sp)
    gzrows(D/'retrieval_pairs.csv.gz',stages)
    writecsv(D/'retrieval_summary.csv',si)
    print(count['v2','eligible'])
if __name__=='__main__':run()
