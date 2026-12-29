"""UGIF geometry, VenusBench-GD spatial and archived previous baselines."""
from lib import *
from contextlib import closing
def ugif():
 groups={v['id']:v for v in jl(L/'ugif_v1/items.jsonl.gz')}
 geometry={r['id']:r for r in js('data/ugif/geometry.json.gz')}
 out=[]
 for m in (M[0],M[3]):
  src=jl(R+'ugif_results/'+m+'/outcomes.jsonl.gz')
  assert src==jl('data/ugif/'+m+'.jsonl.gz')
  vals={x['id']:x for x in src}
  assert set(vals)==set(geometry)==set(groups)
  assert all(v['image']==groups[i]['image_sha256']==geometry[i]['image_sha256'] and v['gold']==geometry[i]['gold_answer']==groups[i]['gold_answer']for i,v in vals.items())
  subsets=dict(all=lambda r:True,quoted=lambda r:r['quoted'],unquoted=lambda r:not r['quoted'],no_RU=lambda r:r['source_language']!='ru',no_settings=lambda r:r['package']!='com.android.settings')
  for subset,accept in subsets.items():
   keys=[k for k in sorted(vals) if accept(groups[k])]
   by=lambda f:[groups[i][f]for i in keys]
   a=np.array([[int(vals[i]['labels'][arm]==vals[i]['gold'])for arm in ['original','proposed','translation','quoted']]for i in keys])
   o,v,t,q=a.T
   for unit in ['image_sha256','package']:
    hits=boot(by(unit),np.column_stack([v-o,v-t,v-q]))
    out.append(dict(model=m,subset=subset,n=len(keys),items=len({p.rsplit('-',1)[0] for p in by('parallel_id')}),source_lists=len(set(by('group'))),unit=unit,clusters=len(set(by(unit))),O=o.sum(),V1=v.sum(),T=t.sum(),quoted=q.sum(),wins=sum(v>o),loss=sum(o>v),**stats(hits[0]),**{'vs_T_'+k:v for k,v in stats(hits[1]).items()},**{'vs_rule_'+k:v for k,v in stats(hits[2]).items()}))
 log('UGIF',len(groups),len(set(r['package']for r in groups.values())))
 write('B4_UGIF',out)
def strict_obj(pairs):
 if len(dict(pairs))!=len(pairs):raise ValueError
 return dict(pairs)
def readpoint(s):
 def valid(l):return type(l)==list and all(type(v)in (float,int) and 0<=v<=1000 for v in l)
 try:
  x=json.loads(s)
  if valid(x) and len(x)==2:return 0,x
 except ValueError:pass
 m=re.fullmatch(r'```(?:json)?\s*(.*?)\s*```',s.strip(),re.I|re.S)
 try:x=json.loads(m[1]if m else s,object_pairs_hook=strict_obj)
 except ValueError:return 3,None
 if type(x)==list and len(x)==1:x=x[0]
 if type(x)==dict:
  keys=set(x)-{'label'}
  if keys not in ({'point_2d'},{'bbox_2d'}):return 3,None
  k=keys.pop();x=x[k]
  if not valid(x)or len(x)!={'point_2d':2,'bbox_2d':4}[k]:return 3,None
 if valid(x):
  if len(x)==2:return 1,x
  if len(x)==4 and x[0]<x[2] and x[1]<x[3]:return 2,[(a+b)/2 for a,b in zip(x[:2],x[2:])]
 return 3,None
def venus():
 base=L/'review_v1'
 with closing(read_db(base/M[0]/'journal.sqlite'))as db:
  rec={k:json.loads(v) for k,v in db.execute("select id,value from records where stage='spatial'")}
 raw=jl(base/'external.jsonl.gz');assert len(raw)==len(rec)==1029
 ref=js(R+'review/rescore.json')['spatial'];arms=list(ref['strict']['all']['arms'])[:-1]
 tests=[];fails=[];outs=[]
 for r in raw:
  x=rec[r['id']];cache={};u=[]
  for arm in arms:
   text=r['texts'][arm]
   if text not in cache:cache[text]=x['raw'][arm][0]['response']
   s=cache[text];kind,pt=readpoint(s)
   l,t,b,d=r['bbox'];ok=False
   if pt:
    px,py=[v/1000*n for v,n in zip(pt,r['size'])]
    ok=l<=px<=b and t<=py<=d
   ac=[int(kind<=j and ok)for j in range(3)]
   u.append(ac+[kind])
   if kind and arm in ('original','proposed'):fails.append(dict(id=r['id'],arm=arm,parsed_at=['strict','point','center','never'][kind],raw_sha256=sha(s),response=s[:256],truncated=len(s)>256))
  tests.append(u)
 a=np.array(tests)
 for j,mode in enumerate(['strict','point','center']):
  d=ref[mode]['all']['arms'];y=a[:,:,j];o=y[:,0]
  z=boot([r['image_sha256']for r in raw],y-o[:,None])
  for k,arm in enumerate(arms):
   inv=int(sum(a[:,k,3]>j));correct=int(y[:,k].sum())
   assert (d[arm]['correct'],d[arm]['invalid'])==(correct,inv)
   outs.append(dict(mode=mode,arm=arm,n=len(raw),correct=correct,invalid=inv,wins=sum(y[:,k]>o),losses=sum(y[:,k]<o),**stats(z[k]),historical_ci=d[arm]['pp_ci']))
 write('B4_Venus',outs);write('B4_Venus_invalid',fails);log('Venus raw',len(rec),'strict failures',len(fails))
def prev():
 out=[];base=L/'external_baselines_v1'
 gold={r['pair_id']:r['gold_answer']for r in jl(S)if r['condition']=='O' and not ({r['query_language'],r['gui_language']}&{'fr','ja'}) and r['pair_id']!='rel::5/forest_9.jpg::zh::ru'}
 vs=defaultdict(dict)
 for sub in ['screen','selection','internal_evaluation']:
  path=base/sub
  for q in [path/'comparison_references.jsonl',*sorted(path.glob('infer_*/attempt_0001/evaluation/predictions.jsonl'))]:
   for v in jl(q):
    i=v['pair_id']
    if i in gold:
     assert i not in vs[v['condition']]
     vs[v['condition']][i]=v['parsed_generated_label']
 for arm,rows in vs.items():
  assert set(rows)==set(gold)
  out.append(dict(model=M[0],phase='old4',arm=arm,n=len(rows),correct=sum(v==gold[i]for i,v in rows.items()),invalid=sum(v not in list('ABCD') for v in rows.values())))
 log('TT and CLP',out)
 tab=csvr('analysis_methodL_20261125/summary_7models.csv')
 p1=L/'p1p2_incremental_v1/p1_solver'
 with closing(read_db(p1/'predictions.sqlite'))as db:
  change={v['input_id']:v for x, in db.execute('select predictions from batches')for v in json.loads(x)}
 sm=js(p1/'summary.json');assert len(change)==sm['rerun_rows']==4268
 for m in M:
  launch='^method_6lang_fixedL_20261125/results/'
  dev=one(launch+'unpacked/'+m+'/.*full/predictions.jsonl.gz')
  ot=one(launch+'heldout/'+m+'/.*/OT/full/predictions.jsonl.gz')
  lh=ot.replace('/OT/','/L/')
  dev_o=extract(m,'stem','full')
  jobs=[('dev',dev_o[0],map(json.loads,io.BytesIO(dev_o[1])),{'O':'O'}),('dev',dev,jl(dev),{'M_S':'L_S','M_H':'L_H'}),('heldout',ot,jl(ot),{'M_S':'O','M_H':'T'}),('heldout',lh,jl(lh),{'M_S':'LS','M_H':'LH'})]
  refs=js('analysis_heldout_20261127/out_'+m+'/summary.json')['all']['acc'];devref=next(v for v in tab if v['subset']=='all'and v['model']==m)
  for split,path,arr,keys in jobs:
   a=defaultdict(dict);re=Counter();affected=Counter()
   for x in arr:
    if x['condition']not in keys:continue
    arm=keys[x['condition']];pid=x['pair_id'];ans=x['parsed_generated_label'];g=x['gold_answer']
    assert pid not in a[arm] and bool(x['generation_correct'])==(g==ans)
    a[arm][pid]=(g,ans)
    if m==M[0] and path==lh:
     assert x['experiment_fingerprint']==sm['contract']['baseline_fingerprint']
     affected[arm]+=x['input_id']in change
     re[arm]+=int(change.get(x['input_id'],x)['parsed_generated_label']==g)
   for arm,y in a.items():
    n=len(y);z=sum(g==a for g,a in y.values());v=float((devref if split=='dev' else refs)[arm])
    assert abs(100*z/n-v)<.0051
    assert n==(4740 if split=='dev'else 6200)
    out.append(dict(model=m,phase=split,arm=arm,n=n,correct=z,invalid=sum(a not in list('ABCD')for _,a in y.values()),acc=100*z/n,historical=v,source=path))
    if re:
     assert re[arm]==sm['counts']['M_'+arm[-1]+'_new_correct']
     out.append(dict(model=m,phase='occurrence replay',arm=arm,n=n,correct=re[arm],rerun=affected[arm],source='p1p2_incremental_v1/p1_solver/predictions.sqlite + '+path))
 log('prior runs',len(out))
 write('B4_history',out)
if __name__=='__main__':ugif();venus();prev()
