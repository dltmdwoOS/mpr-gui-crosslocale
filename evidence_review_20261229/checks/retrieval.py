"""읽기 전용으로 기존 점수와 별도 CPU 복원 벡터의 결정 재현을 분리한다."""
from lib import *
sys.path.insert(0,str(dist/'src'))
from alignment.worker import inventory_labels, decide
from alignment.pipeline import digest
from contextlib import closing
cache=root.parent/'mpr-router-study/routing_loop/runs/20261229_171711_174428_full_trace_inputs'
info=js(cache/'audit.json')
assert info['config']==js('configs/stem_only_v1.json')['embedding']
bank={};prov=[]
for f in [*(Path(p)for p in info['files'] if p.endswith('.npz')),cache/'missing.npz']:
 assert f.resolve().is_relative_to(root.parent)
 h=sha(data(f))
 if f!=cache/'missing.npz':assert h==info['files'][str(f)]
 with np.load(f,allow_pickle=False)as z:
  matrix=z['matrix']
  assert np.allclose(np.linalg.norm(matrix,axis=1),1,atol=1e-5)
  bank.update(zip(z['texts'].tolist(),matrix,strict=True))
  prov.append(dict(file=os.path.relpath(f,root),sha256=h,n=len(matrix)))
  if f==cache/'missing.npz':new=set(z['texts'].tolist())
trace=js('data/rel/retrieval.json.gz')
log('bank',len(bank),'regenerated',len(new))
missing=[];maxerr=0;ids=set();src=set();target=set();edited=0;counts=Counter()
with closing(read_db(L/'mpr_gui_6x6_margin010_v1/journal.sqlite')) as db:
 for x in jl('data/rel/localized_questions.jsonl.gz'):
  if x['dimension']!='rel' or x['source_language']==x['gui_language']:continue
  pair=x['pair_id']; assert pair not in ids;ids.add(pair)
  q=digest(dict(source_language=x['source_language'],question_stem=x['original_stem']))
  g=digest([x['image_sha256'],x['gui_language']])
  names=trace['sources'][q];labels=inventory_labels(trace['images'][g])
  old=trace['scores'].get(g,{})
  absent=bool(labels) and any(n not in old for n in names)
  results={}
  def sims(name,choices):
   scores=np.stack([bank[c]for c in choices])@bank[name]
   results[name]=scores
   return scores
  y=decide(dict(question_stem=x['original_stem'],options=x['options']),names,labels,sims,.1)
  v=json.loads(db.execute("select value from records where stage='match' and id=?",(pair,)).fetchone()[0])
  assert y==v and all(y[k]==x[k]for k in ['question_stem','edits','abstentions'])
  if absent:
   affected=(new.intersection(labels.values())|new.intersection(names))
   assert affected
   src.update(new.intersection(names));target.update(new.intersection(labels.values()))
   missing.append(dict(pair=pair,edited=int(bool(x['edits'])),abstentions=json.dumps(x['abstentions']),n_extracted=len(names),n_Cosine=len(results),n_missing=len(affected),restored='match',vector_text_sha256=' '.join(sorted(map(sha,affected)))))
   edited+=bool(x['edits'])
  for n,s in results.items():
   if n in old:
    maxerr=max(maxerr,float(np.abs(np.array(old[n],np.float32)-s).max()))
    counts['score_arrays']+=1
log('pairs',len(ids),'missing',len(missing),'source',len(src),'target',len(target),'union',len(src|target),'edited',edited,'old arrays',counts,'max_abs',maxerr)
assert len(missing)==30 and len(ids)==10980 and maxerr==0 and len(src|target)==34 and edited==22
write('B3_recovered',missing);write('B3_vector_banks',prov)
