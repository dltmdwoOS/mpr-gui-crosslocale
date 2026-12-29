"""A1/A2: 예측 원문, 입력 계약, 편집 단위 및 문항 평균 재검산."""
from lib import *
from functools import lru_cache
@lru_cache(None)
def digest(path):
 p=root/path
 if p.is_file():return sha(p.read_bytes())
 for base in ('followup_rel_4lang','followup_rel_6lang'):
  p=root/base/'assets/images'/path.split('images/')[-1]
  if p.is_file():return sha(p.read_bytes())
 p=root/"01_code/data/raw/mpr_gui_bench/images"/path.split("images/")[-1]
 if p.is_file():return sha(p.read_bytes())
 return None
def fields(r):return dict(question_stem=r['question_stem'],**r['options'])
def ballot(x):return tuple(x['options'].values())
def uid(r):return r['pair_id'],('T' if r['condition'].startswith('T') else r['condition'])
def short(r):return r['question'],r['gold_answer'],r['image_path'].split('images/')[-1]
def cmptext(a,b):return ('both' if ballot(a)!=ballot(b) else 'stem') if a['question_stem']!=b['question_stem'] else ('opts' if ballot(a)!=ballot(b) else 'same')
def calculate(ids,vals,seed,holm,plus):
 ids=sorted(ids);groups=defaultdict(list)
 for k in ids:groups[k.rsplit('::',2)[0]].append(vals[k])
 x=np.array([np.mean(groups[k],axis=0) for k in sorted(groups)])
 # 문항 내 방향 평균을 먼저 계산
 idx=np.random.default_rng(seed).integers(0,len(x),(10000,len(x)))
 ci=[]; p=[]
 for c in x.T:
  d=np.round(c[idx].mean(1),12)
  p.append(min(1,2*(min(sum(d<=0),sum(d>=0))+plus)/(10000+plus)))
  ci.append(stats([100*c.mean(),*np.percentile(100*d,[2.5,97.5])]))
 running=0
 for j,i in enumerate(sorted(holm,key=lambda i:p[i])):
  running=max(running,min(1,(len(holm)-j)*p[i]));ci[i]['holm']=running if running else '<0.0002 (0/10000)'
 for i,v in enumerate(p):ci[i]['p_boot']=v if v else '<0.0002 (0/10000)'
 return ci
def read_inputs():
 mixed={uid(r):r for r in jl(S)}
 otr={uid(r):r for k in ['OR','T'] for r in jl(Y+k+'_gemma_conditions.jsonl.gz')}
 assert len(mixed)==18960 and len(otr)==14220
 ids=sorted({k for k,a in otr});assert len(ids)==4740
 old=jl(W+'T_gemma_first_conditions.jsonl')
 new=jl(X+'OR_gemma_conditions.jsonl.gz')+jl(X+'T_gemma_conditions.jsonl.gz')
 for group in (old,new):
  a=[r for r in group if r['split']=='main']
  log('old/new rows',len(a),'mismatch',sum((short(r),fields(r),r['image_sha256'])!=(short(otr[uid(r)]),fields(otr[uid(r)]),otr[uid(r)]['image_sha256']) for r in a))
 equiv=Counter();assign={};bad=[];pre=[];scopes=Counter()
 loc={'::'.join(key(r)):r for r in jl('data/rel/localized_questions.jsonl.gz') if r['dimension']=='rel'}
 for i in ids:
  o,t,r=(otr[i,a] for a in 'OTR');mo,s,p,mr=(mixed[i,a] for a in ('O','R_stem','R_opts','R'))
  assert len({(v['gold_answer'],v['image_sha256'],v['image_path'].split('images/')[-1]) for v in (o,t,r,mo,mr,s,p)})==1
  assert all(list(v['options'])==list('ABCD') for v in [o,t,r,s,p])
  assert (short(o),short(r))==(short(mo),short(mr))
  assert s['question_stem']==r['question_stem'] and s['options']==o['options']
  assert p['question_stem']==o['question_stem'] and p['options']==r['options']
  equiv['image_ok' if digest(o['image_path'])==o['image_sha256'] else 'image_unverified']+=1
  if len(set(ballot(o)))<4:pre.append(i)
  elif len(set(ballot(t)))<4:bad.append(i)
  assign[i]=cmptext(t,r)
  v=loc[i];assert v['image_sha256']==o['image_sha256'] and v['options']==o['options'] and v['original_stem']==o['question_stem']
  scopes[(o['question_stem']!=s['question_stem'],v['question_stem']!=o['question_stem'],v['question_stem']==s['question_stem'])]+=1
 primary=set(ids)-set(bad)
 log(equiv,'new duplicates',bad,'pre',len(pre),'T vs R',Counter(assign[i] for i in primary),'overlap',scopes)
 write('A2_scope',[dict(Rstem_change=a,V1_change=b,equal_text=c,n=n)for (a,b,c),n in scopes.items()])
 write('A1_duplicates',[dict(pair=i,type='O already duplicated' if i in pre else 'T new duplicate',T_duplicated=len(set(ballot(otr[i,'T'])))<4) for i in sorted(pre+bad)])
 return mixed,otr,primary,assign
def spanchecks(otr,primary,assign):
 maps={r['parallel_id']:r for r in jl(Q+'reference_mappings.jsonl')}
 imgs=js('data/rel/retrieval.json.gz')['images'];lookup={k:set(map(norm,v)) for k,v in imgs.items()}
 rows=jl(W+'T_gemma_first_spans.jsonl')+jl(X+'T_gemma_first_spans.jsonl.gz')
 sims={(r['pair_id'],r['field'],r['ref_id']):r['sim_T_screen'] for q in [W+'T_gemma_first_similarity.jsonl',X+'T_gemma_similarity.jsonl'] for r in jl(q)}
 by=defaultdict(list); target=set(); counts=defaultdict(Counter);diff=[]
 for s in rows:
  i=s['pair_id']
  if i not in primary:continue
  by[i].append(s)
  r=otr[i,'R'];f=s['field'];key='stem' if f=='question_stem' else 'options'
  m=maps[s['parallel_id']]
  ik=hashed([r['image_sha256'],r['gui_language']]);assert ik in lookup
  available=lookup[ik]
  target.add((s['parallel_id'],s['gui_language'],f,s['ref_id'],r['image_sha256']))
  for a,col in [('R','screen_text'),('T','translation')]:
   text=s[col];ok=text in fields(otr[i,a])[f]
   if not ok:diff.append((i,a,f,s['ref_id']))
   for group in ['all',s['gui_language']]:
    c=counts[group,key,a]; c.update(n=1,in_field=int(ok),ocr=int(norm(text) in available))
  for lng,col in [(s['query_language'],'source_text'),(s['gui_language'],'screen_text')]:
   names=[x['text'] for x in m['spans'][lng][f] if x['ref_id']==s['ref_id']]
   if names!=[s[col]]:diff.append((i,col,f,s['ref_id']))
 write('A1_OCR',[dict(gui=k,field=f,condition=a,**v) for (k,f,a),v in sorted(counts.items())])
 write('A1_widget_review_ids',[dict(item=i,gui=g,field=f,ref_id=r,image_sha256=h) for i,g,f,r,h in sorted(target)])
 log('OCR',[v for k,v in counts.items() if k[0]=='all'],'unverified targets',len(target),'differences',len(diff),diff[:2])
 if diff:write('A1_span_disagreements',[dict(zip(('pair','field_or_condition','component','ref_id'),d)) for d in diff])
 aff=js(W+'mapping_audit_affected_pairs.json')
 audited=primary-set(aff['mapping_error'])-set(aff['uncertain'])
 high={i for i,l in by.items() if any(x['match']=='different' for x in l) and all(sims[i,x['field'],x['ref_id']]>=.7 for x in l if x['match']=='different')}
 source={s['pair_id'] for s in jl(X+'T_gemma_conditions.jsonl.gz') if not s['eligible_without_source_adjudication']}
 assert set(by)==primary
 return {'primary_full':primary,'audited_drop_error_uncertain':audited,'sub2_meaning_preserved':high,'sens_drop_source_issue_pairs':primary-source,
         **{'drop_'+g:{i for i in primary if g not in i.rsplit('::',2)[1:]}for g in langs},
         **{'T_R_'+a:{i for i in primary if assign[i]==a} for a in sorted(set(assign.values()))}}
def run():
 mixed,otr,primary,assign=read_inputs()
 sets=spanchecks(otr,primary,assign)
 ot=[];st=[];conf=[];flips=[];diff=[];src=[]
 for m in M:
  ana=js(analysis(m)+'results.json'); old=js(analysis(m)+'expA_analyze/summary.json')['sets']
  for mode,inp,parts in [('expa',otr,segments(m)),('stem',mixed,['full'])]:
   y={};groups=defaultdict(list);raw={}
   for seg in parts:
    path,b,c=extract(m,mode,seg)
    check=sha(b)==ana['provenance']['inputs'].get(mode+'_'+seg) if mode=='expa' else None
    if mode=='expa':assert check
    if mode=='stem':lock=c.get('input_sha256')==sha(data(S))
    elif seg=='old':lock=c.get('T_inputs_sha256')==sha(data(W+'T_gemma_first_conditions.jsonl'))
    else:lock=all(c['inputs_sha256'][k+'.jsonl']==sha(data((Y if seg=='full' else X)+k+'.jsonl.gz')) for k in ('OR_gemma_conditions','T_gemma_conditions'))
    cnt=Counter()
    for line in io.BytesIO(b):
     r=json.loads(line);k=uid(r);q=inp[k];assert k not in y
     assert (q['gold_answer'],q['parallel_id'],q['query_language'],q['gui_language'])==(r['gold_answer'],r['parallel_id'],r['query_language'],r['gui_language'])
     assert bool(r['generation_correct'])==(r['parsed_generated_label']==r['gold_answer'])
     cnt['n']+=1;cnt['question_in_prompt']+=int(q['question'] in r['rendered_prompt'])
     cnt['same_fingerprint']+=r['experiment_fingerprint']==c.get('experiment_fingerprint')
     cnt['unparsed']+=not r['parse_success']
     y[k]=int(r['generation_correct']);raw[k]=[r.get('batch_id'),r.get('batch_size'),r['generated_text'],r['parsed_generated_label'],r['scored_predicted_label'],sha(r['rendered_prompt'])]
     groups[k[0],q['question']].append(k)
    assert cnt['n']==cnt['question_in_prompt']==cnt['same_fingerprint'] and lock
    conf.append(dict(model=m,mode=mode,segment=seg,file=path,sha256=sha(b),analysis_hash=check,lock=lock,**cnt,revision=c.get('model_config',{}).get('revision'),batch=c.get('batch_size'),gpu=r.get('hardware',{}).get('gpus',[{}])[0].get('name')))
   assert set(y)==set(inp)
   for (pid,text),ks in groups.items():
    if len(ks)>1 and len({y[k] for k in ks})>1:
     for k in ks:flips.append(dict(model=m,mode=mode,pair=pid,condition=k[1],gold=inp[k]['gold_answer'],**dict(zip(['batch','size','generated','parsed','first','prompt_sha256'],raw[k]))))
   if mode=='expa':
    distrows=csvr('data/controls/'+m+'.csv.gz')
    assert len(distrows)==3*len(primary) and all(y[t['pair'],t['condition']]==int(t['correct']) for t in distrows)
    vals={i:[y[i,'T']-y[i,'O'],y[i,'R']-y[i,'T']] for i in primary}
    for name,ids in sets.items():
     z=calculate(ids,vals,20261113,[0,1],1)
     ref=old.get(name+'|generation_correct')
     for j,k in enumerate(['T_minus_O','R_minus_T']):
      if ref:
       assert ref['pairs']==len(ids)
       for col in ['pp','lo','hi','p_boot','holm']:
        delta=abs(z[j][col]-ref[k]['p_holm_primary2' if col=='holm' else col])
        if delta>1e-6:diff.append((m,name,k,col,delta))
      ot.append(dict(model=m,subset=name,n=len(ids),items=len({i.rsplit('::',2)[0]for i in ids}),contrast=k,**z[j]))
   else:
    ref={t['contrast']:t for t in csvr(mixed_path(m)) if t['subset']=='all' and t['outcome']=='generation_correct'}
    z={}
    for i in {k[0] for k in inp}:
     o,s,p,r=[y[i,a] for a in ('O','R_stem','R_opts','R')]
     z[i]=[r-o,s-o,p-o,(s-o+r-p)/2,(p-o+r-s)/2,r-s-p+o,s-p]
    names=['R_minus_O','Rstem_minus_O','Ropts_minus_O','stem_effect_S','option_effect_P','interaction_I','S_minus_P']
    for name,res in zip(names,calculate(z,z,20261109,[3,4,5],0)):
     v=ref[name]
     for k,c1 in [('pp','pp'),('lo','ci95_lo'),('hi','ci95_hi')]:assert abs(float(v[c1])-res[k])<0.00051
     st.append(dict(model=m,contrast=name,**res,historical_p=v['p_boot'],historical_holm=v['p_holm_primary3']))
  log(m,'item means and raw inputs verified')
 log('differences',len(diff),diff[:4])
 assert not diff
 write('A1_OTR',ot);write('A2_factorial',st);write('A12_lineage',conf);write('A12_same_prompt_flips',flips)
def mixed_path(m):return mixed(m)+'contrasts.csv'
if __name__=='__main__':run()
