"""CPU-only follow-through for disputed samples and grid inputs."""
from lib import *
from grids import raw,inputs,k
import importlib.util
def glmm(output=None):
 p='01_code/src/mpr_crosslocale/analysis/build_glmm_table.py'
 assert (root/p).read_bytes()==data(p)
 spec=importlib.util.spec_from_file_location('glmm',root/p)
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 table,summary=mod.build_table(raw(M[0],inputs(M[0])[0]))
 assert len(table)==79020 and sum(int(r['generation_correct']) for r in table)==66057
 log('Qwen GLMM preflight',len(table),list(table[0]))
 if output:
  f=csv.DictWriter(output,fieldnames=mod.OUTPUT_COLUMNS);f.writeheader();f.writerows(table)
def compare():
 fields='model_revision processor_revision rendered_prompt image_paths prompt_template_version prompt_profile system_prompt seed label_token_ids label_scoring_method processor_profile vision_token_limit input_size min_num max_num use_thumbnail precision attn_implementation visual_token_count prompt_token_count gold_label'.split()
 def row(x):return [sha(str(x[t]))[:32] if t in ['rendered_prompt','image_paths'] else str(x[t])for t in fields]
 a={};vs=[]
 for m in ['internvl',M[4]]:
  diff=Counter();j=0
  for x in raw(m,inputs(m)[0]):
   if j==0:vs.append(x['software_versions'])
   j+=1
   if m=='internvl':a[k(x)]=row(x)
   else:
    for field,b,c in zip(fields,a.pop(k(x)),row(x)):diff[field]+=b!=c
 assert not a;log('IV25 79020',diff)
 write('A3_contract', [dict(field=t,different=n,early='',later='')for t,n in diff.items()]+[dict(field=t,different='first_record_only',early=vs[0].get(t),later=vs[1].get(t))for t in ['python','torch','transformers','cuda','accelerate','torchvision']])
def caps():
 oo={k(r):r for r in csvr('data/rel/original.csv.gz')}
 d=defaultdict(Counter)
 for r in csvr('data/rel/aligned.csv.gz'):
  o=oo.pop(k(r));assert o['gold']==r['gold']
  for dim in (r['dimension'],'total',*(['nonREL'] if r['dimension']!='rel' else [])):
   y=d[dim];y['n']+=1
   for name,field in [('gen','prediction'),('first','scored')]:
    a=int(o[field]==o['gold']);b=int(r[field]==r['gold'])
    y[name+'_O']+=a;y[name+'_V1']+=b;y[name+'_net']+=b-a
 assert not oo and d['total']['gen_net']==-117 and d['total']['first_net']==-113 and d['rel']['gen_net']==124 and d['nonREL']['gen_net']==-241
 write('B3_capabilities',[dict(dimension=u,**z)for u,z in d.items()])
def common():
 x=defaultdict(dict);meta={}
 for r in csvr('data/rel/paired.csv.gz'):
  if r['source_language']==r['gui_language']:continue
  i='::'.join(key(r));meta[i]=r;x[r['model'],r['condition']][i]=int(r['generated_correct'])
 keys=set.intersection(*(set(a)for a in x.values()))
 diff=defaultdict(list)
 for i in sorted(keys):
  diff[meta[i]['parallel_id']].append([x[m,'Current'][i]-x[m,'REL_O'][i]for m in sorted(M)])
 n=np.array(list(map(len,diff.values())));a=np.array([np.sum(g,axis=0)for g in diff.values()])
 w=np.random.default_rng(20261109).multinomial(len(n),[1/len(n)]*len(n),10000)
 ci=np.percentile(100*(w@a.mean(1))/(w@n),[2.5,97.5]);ref=js(R+'review/audit.json')['common']
 assert np.allclose(ci,ref['ci'])and abs(100*a.mean(1).sum()/n.sum()-ref['mean_pp'])<1e-10
 log('legacy common',len(keys),len(n),ref['mean_pp'],ci)
 dv,ho=[{r['pair_id'].removeprefix('cross_locale::').replace('::q=','::').replace('::gui=','::') for r in js('data/followup/'+p+'_inputs.json.gz')}for p in ['development','heldout']]
 rest=keys-dv-ho;assert len(rest)==7 and not dv&ho
 miss={r['pair']for r in csvr(E/'B2_missing.csv')};assert rest<miss
 write('B3_common_extras',[dict(pair=i,issue='B2 excluded GUI')for i in sorted(rest)])
 missing={'::'.join((t['item'],t['source'],t['gui']))for t in csvr(E/'B3_O_missing.csv')}
 assert miss-rest=={i for i in missing if i.split('::')[-1]!=i.split('::')[-2]}
 # Secondary O sources are diagnostic only, never splice them into a historical run.
 file='followup_rel_4lang/rstem_ropts_inputs/reference_internvl35_20261109_OR.jsonl'
 refrows=jl(file)
 for seg in ['old','new']:
  refrows+=list(map(json.loads,io.BytesIO(extract(M[2],'expa',seg)[1])))
 log('IV35 O/R auxiliary archives',len(refrows),'additional keys',len(missing&{r['pair_id']for r in refrows if r['condition']=='O'}))
 log('IV35 O missing',Counter((r['source']==r['gui'],r['changed'])for r in csvr(E/'B3_O_missing.csv')))
if __name__=='__main__':
 if sys.argv[1:]==['--table']:
  import contextlib
  dest=sys.stdout
  with contextlib.redirect_stdout(sys.stderr):glmm(dest)
 else:common();caps();compare();glmm()
