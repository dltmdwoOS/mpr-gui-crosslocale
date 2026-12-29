"""A3/B3: 6x6 입력·출력 연결, 저장된 GLMM 결과와 진단 확인, 원문·자동 정렬 비교."""
from lib import *
import zipfile
base=F+'mpr_gui_rel_margin010_20261201/'
prov=js(base+'provenance.json')['models']
def raw(k,p):
 if k in ['qwen','internvl']:
  with zipfile.ZipFile(root/p)as z:
   with z.open(one('jsonl$',z.namelist())) as f:yield from map(json.loads,f)
 else:yield from map(json.loads,io.BytesIO(data(p)))
def inputs(m):
 if m in ['internvl','qwen']:return '01_code/results/summaries/6x6_'+m+'.zip','data/diagnosis/'+m+'.csv.gz'
 o=prov[m]['REL_O'];p=o.get('archive_path',o.get('path_in_repo','')).removeprefix(P)
 if m==M[0]:return p,'data/rel/original.csv.gz'
 if m==M[2]:return None,None
 return p,one('^analysis_.*6x6.*/derived/'+('uitars'if m==M[5]else m)+'_glmm.csv.gz')
def diag(m):
 old=m in ['qwen','internvl']
 early='01_code/results/analysis/'+m+'/'
 later='analysis_6x6_rest_20261122/results/'+('uitars'if m==M[5]else m)+'/'
 f1=early if old else ('analysis_uitars_6x6_20261116/results/'if m==M[5]else later)
 f3=early+'rel_text_dependency_adjudicated_v1/' if old else later+'rel_text_dependency/'
 ret=[]
 for name,d,pref,file in [('overall',f1+'rq1_generation/','rq1','adjusted_concordance_bonus'),('REL',f1+'rq2_generation_fast/','rq2','concordance_bonus_by_dimension'),('DID',f3,'rel_textdep','probability_did')]:
  p=d+pref+'_'+file+'_generation_correct.csv'
  t=next(x for x in csvr(p)if x.get('dimension','rel').lower()=='rel')
  logp=d+pref+'_diagnostics_generation_correct.csv';checks=csvr(logp)
  fits=paths('^'+d+'.*rds$', dev if old else arc)
  for fit in fits:assert len(data(fit))>1000
  sess=d+pref+'_session_info.txt'
  ret.append(dict(stage='initial'if old else 'later',model=m,effect=name,path=p,**stats([float(t[k])*100 for k in ['estimate','conf.low','conf.high']]),diag=logp,n=checks[-1]['nobs'],models=len(checks),singular=sum(t['singular']=='TRUE'for t in checks),messages=' | '.join(t['convergence_messages'] for t in checks if t['convergence_messages']),hessian_missing=sum(t['hessian_min_eigenvalue']=='NA' for t in checks),rds=len(fits),session=sess if sess in (dev if old else arc) else 'missing',r_version=lines(sess)[0] if sess in (dev if old else arc) else '-'))
 return ret
def k(r):return r['parallel_id'],r['question_language'],r['gui_language']
def meta(r):return tuple(str(x)for x in (r.get('model_revision'),r.get('batch_size'),r.get('hardware',{}).get('gpus',[{}])[0].get('name'),r.get('code_commit'),r.get('prompt_profile'),r.get('precision'),r.get('attn_implementation')))
def proc(m,mode,path,derived,tab):
 tr={};metadata=Counter();y={};score=Counter()
 for x in raw(m,path):
  uid=k(x);assert uid not in y
  gold=x['gold_label'];ans=x['parsed_generated_label'] or ''
  y[uid]=(gold,ans,ans==gold,x['scored_predicted_label'])
  metadata[meta(x)]+=1
  score['gen']+=ans==gold;score['first']+=x['scored_predicted_label']==gold
  if x['dimension']=='rel':tr[uid]=y[uid]
 if derived:
  err=Counter()
  for v in csvr(derived):
   gold,ans,ok,sc=y[k(v)]
   err['gold']+=v.get('gold',v.get('gold_label'))!=gold
   err['label']+=v.get('prediction',v.get('parsed_generated_label'))!=ans
   err['correct']+=int(v['generation_correct'])!=ok
   err['n']+=1
  assert err['n']==len(y)==79020 and not err['gold'] and not err['correct'],err
  log(m,err)
 assert len(tr)==13176
 for keys,n in metadata.items():
  tab.append(dict(model=m,arm=mode,path=str(path.relative_to(root) if isinstance(path,Path)else path),derived=derived,rows=n,generation=score['gen'],first_token=score['first'],**dict(zip(['revision','batch','gpu','code','prompt','precision','attn'],keys))))
 return y if m in ('internvl',M[4]) else tr
def iv35(tab):
 sources=prov[M[2]]['REL_O']['source_archive_paths'];y={};overlap=0
 for s in sources:
  path=s.removeprefix(P);n=0
  rows=path.replace('predictions.jsonl.gz','results.jsonl.gz') if 'rel6new' in path else path
  for x in jl(rows):
   if x['condition']!=('M_S' if '/OT/' in path else 'O'):continue
   uid=tuple(x['pair_id'].split('::')[-2:]);uid=(x['pair_id'].rsplit('::',2)[0],*uid)
   g=x.get('gold_answer');a=x['parsed_generated_label'] or ''
   if uid in y:
    assert y[uid][1]==a;overlap+=1
   y[uid]=g,a,bool(x['generation_correct']),x['scored_predicted_label'];n+=1
  cfg=js(path.replace('predictions.jsonl.gz','run_contract.json'))
  tab.append(dict(model=M[2],arm='O subset',path=rows,rows=n,revision=cfg['model_config']['revision'],gpu=meta(x)[2],batch=meta(x)[1]))
 log('InternVL3.5 composite',len(y),overlap)
 assert len(y)==11676 and overlap==6551
 return y
def run():
 fit=[];tab=[];seen={};old=None;common=None;out=[]
 for m in ['qwen','internvl',*M]:
  if m not in [M[0],M[2]]:fit+=diag(m)
 write('A3_fits',fit)
 meta_grid={key(x):x for x in jl('data/rel/localized_questions.jsonl.gz')if x['dimension']=='rel'}
 for m in ['qwen','internvl',*M]:
  p,d=inputs(m);y=proc(m,'O',p,d,tab) if p else iv35(tab)
  if m=='internvl':old=y
  if m==M[4]:
   assert set(old)==set(y);delta=[]
   for scope in ['all','REL','D matched','D mismatch','I matched','I mismatch']:
    keys=[i for i in old if scope=='all' or (i[0].startswith('rel::')and (scope=='REL'or (dep[i[0]]==scope[0] and (i[1]==i[2])==scope.endswith(' matched'))))]
    delta.append(dict(scope=scope,n=len(keys),gold_diff=sum(old[i][0]!=y[i][0]for i in keys),label_diff=sum(old[i][1]!=y[i][1]for i in keys),first_diff=sum(old[i][3]!=y[i][3]for i in keys),wins=sum(old[i][2]<y[i][2]for i in keys),losses=sum(old[i][2]>y[i][2]for i in keys)))
   write('A3_internvl25_runs',delta)
  if m not in M:continue
  v=prov[m]['Current'];path=v['path_in_repo'] or (L/(m+('_rel_b1_localized' if m==M[4] else '_rel_b4_localized'))/'predictions.jsonl')
  z=proc(m,'V1',path,'data/rel/aligned.csv.gz'if m==M[0]else None,tab)
  if m==M[2]:write('B3_O_missing',[dict(item=i[0],source=i[1],gui=i[2],changed=bool(meta_grid[i]['edits']))for i in sorted(z.keys()-y.keys())])
  pairs={(x['parallel_id'],x['source_language'],x['gui_language'],x['condition']):int(x['generated_correct']) for x in csvr('data/rel/paired.csv.gz')if x['model']==m}
  valid=sorted(z.keys()&y.keys())
  for i in valid:
   assert int(y[i][2])==pairs[(*i,'REL_O')] and int(z[i][2])==pairs[(*i,'Current')],(m,i)
  same=[i for i in valid if meta_grid[i]['question_raw']==meta_grid[i]['question']]
  diff={i:int(z[i][2])-int(y[i][2]) for i in valid}
  seen[m]=diff
  common=set(valid) if common is None else common & set(valid)
  out.append(dict(model=m,subset='full',n=len(valid),O=sum(y[i][2]for i in valid),V1=sum(z[i][2]for i in valid),same_text=len(same),same_label_flip=sum(y[i][1]!=z[i][1] for i in same),same_correct_flip=sum(abs(diff[i])for i in same),same_net=sum(diff[i]for i in same),net=sum(diff.values()),**stats(boot([i[0]for i in valid],list(diff.values()))[0])))
  log(m,'checked',len(valid))
  write('A3_B3_runs',tab)
 for grp in ['mismatch','noTH']:
  ids=sorted(i for i in common if i[1]!=i[2] and (grp=='mismatch'or 'th'not in i[1:]))
  mat=np.array([[seen[m][i]for m in M]for i in ids])
  for m,z in zip(M+['mean'],boot([i[0]for i in ids],np.column_stack((mat,mat.mean(1))))):
   out.append(dict(model=m,subset=grp,n=len(ids),**stats(z)))
 write('B3_REL',out)
if __name__=='__main__':
 dep={x['parallel_id']:x['text_dependency'][0].upper() for x in csvr('data/diagnosis/annotations.csv')}
 run()
