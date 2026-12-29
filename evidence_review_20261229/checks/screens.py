"""대조군의 정오, 보관 응답, 편집 수를 동일 키로 확인."""
from lib import *
from follow import converted,scores
from contextlib import closing
b=L/'review_v1'
rows=[];arms=['original','proposed','same_family','other_family']
items={x['pair_id']:x for x in js('data/followup/heldout_inputs.json.gz')}
donors={x['pair']:x for x in jl(b/'donors.jsonl.gz')}
assert donors.keys()==items.keys()
for m in (M[0],M[3]):
 y=js('data/followup/'+m+'_screens.json.gz')
 assert y==js(R+'review/'+m+'/correct.json.gz')==js(b/m/'correct.json')
 q=scores(m,'heldout');ids=sorted(y)
 assert y.keys()==items.keys()
 a=np.array([[y[i][arm] for arm in arms]for i in ids])
 for i in ids:
  gold,_,pred=q[converted(i)]
  assert all(y[i][k]==(pred[k]==gold) for k in arms[:2])
 z=boot([converted(i).rsplit('::',2)[0]for i in ids],a[:,1,None]-a)
 for j,arm in enumerate(arms):
  count=0
  p=b/m/arm/'predictions.sqlite'
  if p.exists():
   seen=set()
   with closing(read_db(p))as db:
    for v, in db.execute('select records from batches'):
     for x in json.loads(gzip.decompress(v)):
      i=x['pair_id'];assert i not in seen;seen.add(i)
      if x['response'].strip() in list('ABCD'):
       assert (x['response'].strip()==q[converted(i)][0])==y[i][arm]
       count+=1
  if j>1:
   inp={x['pair_id']:x for x in jl(b/(arm+'.jsonl.gz'))}
   assert inp.keys()==items.keys() and all(inp[i]['image_sha256']==items[i]['image_sha256'] and donors[i]['real']!=donors[i][arm]['donor']for i in ids)
   edited=sum(donors[i][arm]['edits']>0 for i in ids)
  else:edited=0 if j==0 else sum(donors[i]['edited']>0 for i in ids)
  rows.append(dict(model=m,arm=arm,n=len(ids),correct=a[:,j].sum(),changed_pairs=edited,raw_direct_label=count,**stats(z[j])))
write('B2_screens',rows)
log('screen controls PASS',len(rows))
