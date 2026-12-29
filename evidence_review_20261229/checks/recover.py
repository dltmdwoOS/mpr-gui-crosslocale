"""추후 발견한 원본은 해시와 실행 키가 모두 맞을 때만 메모리에서 검증한다."""
from lib import *
def check(path):
 assert path.resolve().is_relative_to(root.parent) and path.is_file()
 b=data(path);m=M[2]
 expected=js(analysis(m)+'results.json')['provenance']['inputs']['rel_old']
 if sha(b)!=expected:raise ValueError('uncompressed SHA256 differs. Keep this run separate.')
 d={r['input_id']:r['experiment_fingerprint']for r in csvr(analysis(m)+'provenance_rel_rows.csv.gz')if r['source']=='old'}
 hit=defaultdict(dict); seen=set()
 for x in map(json.loads,io.BytesIO(b)):
  i=x['input_id'];assert i not in seen and x['experiment_fingerprint']==d[i];seen.add(i)
  if x['primary_analysis_eligible'] and x['text_dependency']=='dependent':
   assert bool(x['generation_correct'])==(x['gold_answer']==x['parsed_generated_label'])
   hit[x['pair_id']][x['condition']]=int(x['generation_correct'])
 assert seen==set(d)and len(hit)==3576 and all(set(x)==set('ORCF') for x in hit.values())
 for x in csvr('data/controls/orcf/'+m+'.csv.gz'):
  k='::'.join(x[v]for v in ('item','source','screen'))
  assert k not in hit
  hit[k]={v:int(x[v])for v in 'ORCF'}
 assert len(hit)==8922
 ids=sorted(hit)
 v=np.array([[hit[k][a] for a in 'ORCF']for k in ids]);o,r,c,f=v.T
 z=np.column_stack([r-o,c-o,f-c,f-r,f-c-r+o]);tags=[i.rsplit('::',2)[0]for i in ids]
 g=np.unique(tags,return_inverse=True)[1];n=np.bincount(g)
 sums=np.zeros((len(n),5));np.add.at(sums,g,z)
 ix=np.random.default_rng(42).integers(len(n),size=(10000,len(n)));den=n[ix].sum(1)
 ref=js(analysis(m)+'results.json')['rel']['generation_correct']['all6']['dependent']
 for j,t in enumerate(['R_minus_O','C_minus_O','F_minus_C','F_minus_R']):
  b=np.sort(100*sums[:,j][ix].sum(1)/den)
  stats0=[100*z[:,j].mean(),b[249],b[9749]]
  assert np.allclose(stats0,[ref[t][v] for v in ['est_pp','lo','hi']])
  log(t,stats0)
 log('exploratory interaction',boot(tags,z[:,-1])[0])
if __name__=='__main__':check(Path(sys.argv[1]))
