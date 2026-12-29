"""A4/B1/B2 문항과 화면으로 연결한 독립 재채점."""
from controls import *
g='followup_rel_4lang/grounding_eval/annotations_20261103/'
ground='followup_rel_4lang/grounding_eval/'
def label():
 man=js('data/diagnosis/manifest.json.gz');assert man==js('annotation/rel_text_dependency/data/pilot_manifest.json')
 x=csvr('data/diagnosis/annotations.csv');y=csvr('annotation/rel_text_dependency/outputs/rel_annotations_integrated_366.csv')
 labels={r['parallel_id']:r['text_dependency']for r in x}
 assert labels=={r['parallel_id']:r['text_dependency']for r in y} and len(labels)==len(y)==len(x)==366
 assert {r['manifest_sha256']for r in y}=={sha(data('data/diagnosis/manifest.json.gz'))}
 log('annotations',man['selection'],Counter(labels.values()),'consensus ID count',len({r['annotator_id']for r in y}),'different columns',[k for k in y[0]if {v['parallel_id']:v[k]for v in x}!={v['parallel_id']:v[k]for v in y}])
 f=js('annotation/rel_grounding/data/frame.json'); d=root/'followup_rel_4lang/data/rel_all_366'
 m=jl(d/'reference_mappings.jsonl'); u=defaultdict(dict)
 for r in jl(d/'conditions_4lang.jsonl'):
  if r['text_dependency']=='dependent' and not r['matched'] and not r['source_issue']:u[r['pair_id']][r['condition']]=r
 selected=set()
 for r in m:
  i=r['parallel_id']
  if any(len(r['spans'][l]['question_stem'])!=1 for l in langs[:4]):continue
  qs=[u[i+'::'+a+'::'+b]for a,b in itertools.permutations(langs[:4],2)]
  if all(set(q)==set('ORCF') and q['O']['question_stem']!=q['R']['question_stem'] and q['O']['options']!=q['R']['options']for q in qs):selected.add(i)
 assert selected==set(f['item_ids']) and len(selected)==179
 gt=js(g+'grounding_gt_draft_170.json');items=gt['annotations']
 exc={r['parallel_id']for r in js(g+'excluded_items.json')['excluded_items']};pilot=set(gt['gt_assembly']['pilot_item_ids'])
 main=set(items)-pilot
 assert selected==set(items)|exc and len(items)==170 and len(exc)==9 and len(main)==158
 xy=[js(n)['annotations']for n in paths(g+'audit/.*full.json',dev)]
 assert len(xy)==2 and all(set(v)==selected for v in xy)
 cnt=Counter()
 for i in selected:
  for lang in langs[:4]:
   a,b=[z[i][lang]for z in xy];cnt['screens']+=1
   cnt['role_agree']+=a['element_role']==b['element_role']
   if a['status']!= 'valid' or b['status']!='valid':continue
   cnt['valid']+=1
   x,y,X,Y=a['bbox'];u1,v,U,V=b['bbox'];inter=max(0,min(X,U)-max(x,u1))*max(0,min(Y,V)-max(y,v))
   ratio=inter/((X-x)*(Y-y)+(U-u1)*(V-v)-inter)
   cnt['iou>=.5']+=ratio>=.5;cnt['iou<.1']+=ratio<.1
 log('boxes',cnt,'consensus',sum(x=='consensus'for x in gt['gt_assembly']['item_sources'].values()))
 flow=[dict(item=i,dependency=l,selection=('main' if i in main else 'pilot' if i in pilot else 'excluded' if i in exc else 'noncandidate'),box_source=('consensus' if gt['gt_assembly']['item_sources'].get(i)=='consensus' else 'single' if i in items else ''))for i,l in sorted(labels.items())]
 write('A4_selection',flow)
 return items,main,{r['item']:r for r in flow}
def converted(uid):return uid.replace('cross_locale::','').replace('::q=','::').replace('::gui=','::')
def inputs(split):
 return {converted(x['pair_id']):x for x in js('data/followup/'+split+'_inputs.json.gz')}
def scores(m,split):
 p='data/followup/'+m+'_'+split+'.json.gz'
 v=js(p);dev0=js(R+'phase_b/'+Path(p).name)
 ix=[dev0['arms'].index(k) for k in v['arms']]
 for x,y in zip(v['rows'],dev0['rows'],strict=True):
  assert x[:5]==y[:5] and x[5]==[y[5][j]for j in ix]
 result={}
 for item,q,b,t,g,pred,*_ in v['rows']:
  i=item+'::'+q+'::'+b;assert i not in result
  result[i]=(g,t,dict(zip(v['arms'],[r[0] for r in pred],strict=True)))
 return result
def point(text,w,h,box):
 a=re.fullmatch(r'\(\s*([0-9]{1,4})\s*,\s*([0-9]{1,4})\s*\)',text)
 if not a or max(map(int,a.groups()))>1000:return None,0
 x,y=int(a[1])*w/1000,int(a[2])*h/1000
 return (x,y),int(box[0]<=x<=box[2] and box[1]<=y<=box[3])
def linked(items,main):
 q=inputs('development');s=scores(M[0],'development')
 a=js('data/followup/ground.json.gz')
 assert a==js(R+'phase_b/ground.json.gz') and set(q)==set(s) and len(q)==4740 and len(a)==len({r['pair_id']for r in a})==1896
 large=set(js(ground+'annotation_audit.json')['main_broad_region_items_gt_0_15'])
 assert {r['parallel_id']for r in a}==main
 examples=[]; out=[];pairs=[];d=Counter()
 for r in sorted(a,key=lambda x:x['pair_id']):
  i=r['pair_id'];pid,src,gui=i.rsplit('::',2);z=items[pid][gui];b=r['gt_bbox'];w,h=r['image_size']
  assert q[i]['image_sha256']==r['image_sha256']==z['image_sha256']==digest(q[i]['image_path'])
  assert list(map(float,z['bbox']))==b
  pts=[point(t,w,h,b) for t in r['raw']];hits=[p[1]for p in pts]
  for j,p in enumerate(pts):d[j]+=p[0] is None
  gold,dep,preds=s[i];mc=[int(preds[k]==gold)for k in ('original','proposed')]
  pairs.append((pid,src,gui,hits+mc))
  if src=='en' and gui=='th' and pid in ('rel::2/clock_5.png','rel::2/clock_9.png'):
   for j,arm in enumerate(['O','R','V1','Inline']):
    k={0:'original',2:'proposed'}.get(j)
    examples.append(dict(pair=i,image_path='followup_rel_4lang/assets/'+q[i]['image_path'],sha256=r['image_sha256'],size=r['image_size'],bbox=b,condition=arm,reference=r['texts'][j],raw=r['raw'][j],pixel=pts[j][0],hit=hits[j],MCQ=q[i]['questions'][k] if k else '',answer=gold,generated=preds[k] if k else ''))
 assert len(examples)==8
 write('B1_clock',examples)
 log('linked raw invalids',d)
 for group,fn in [('all',lambda i,q,g:True),('no_TH_query',lambda i,q,g:q!='th'),('no_TH_screen',lambda i,q,g:g!='th'),('no_TH_both',lambda i,q,g:'th' not in(q,g)),('no_large8',lambda i,q,g:i not in large)]:
  data=[p for p in pairs if fn(*p[:3])];ids=[p[0] for p in data]
  o,r,v,b,x,y=np.array([p[3]for p in data]).T
  mask=v>o
  results=boot(ids,np.stack([v-o,y-x,(v-o)-(y-x)],axis=1))
  for name,z0 in zip(['ground','MCQ','ground_minus_MCQ'],results):
   out.append(dict(subset=group,measure=name,n=len(ids),items=len(set(ids)),**stats(z0),ground_O=o.sum(),R=r.sum(),V1=v.sum(),Inline=b.sum(),MCQ_O=x.sum(),MCQ_V1=y.sum(),hit_gain=mask.sum(),hit_loss=sum(v<o),**{f'mcq_{j}{k}_among_gain':sum(mask&(x==j)&(y==k))for j in [0,1]for k in [0,1]}))
 write('B1_linked',out)
def later(main,labels):
 meta={r['pair_id']:r for r in jl(H+'pairs_new.jsonl.gz')};q=inputs('heldout')
 missing=[];strata=defaultdict(list)
 for i in sorted(labels.keys()-main):
  for a,b in itertools.permutations(langs,2):
   pid=i+'::'+a+'::'+b
   if pid not in meta:missing.append(dict(pair=pid,reason='JA 대응 없음' if 'ja'in(a,b) and i.split('/')[1].split('.')[0]in ('setting_8','health_9','note_8')else 'GUI 이상'))
 assert set(meta)==set(q) and len(missing)==40
 write('B2_missing',missing)
 counts=Counter()
 for i,v in sorted(meta.items()):
  p=v['parallel_id'];assert v['heldout_group']==labels[p]['selection'] and v['text_dependency']==labels[p]['dependency']
  assert v['image_path'].split('images/')[-1]==q[i]['image_path'].split('images/')[-1]
  counts['hash_ok']+=digest(v['image_path'])==q[i]['image_sha256']
  for name in ['all',v['heldout_group'],v['text_dependency'],'source_issue' if v['source_issue']else 'clean','drop_'+v['heldout_group']]:
   if not name.startswith('drop_'):strata[name].append(i)
  for k in ['pilot','excluded','noncandidate']:
   if k!=v['heldout_group']:strata['drop_'+k].append(i)
 assert counts['hash_ok']==6200
 log('followup',counts,[(n,len(v)) for n,v in strata.items()])
 tab=[]
 for m in (M[0],M[3]):
  s=scores(m,'heldout');assert set(s)==set(q)
  for i,(y,l,_)in s.items():assert y==meta[i]['gold_answer'] and l==meta[i]['text_dependency']
  for subset,keys in strata.items():
   arms=list(s[keys[0]][2]); ids=[meta[i]['parallel_id']for i in keys]
   mat=np.array([[int(s[i][2][k]==s[i][0])for k in arms]for i in keys])
   o,v=mat[:,:2].T;interval=boot(ids,np.column_stack([mat-o[:,None],v[:,None]-mat]))
   for j,k in enumerate(arms):
    u=mat[:,j];mask=np.array([q[i]['questions'][k]!=q[i]['questions']['original']for i in keys])
    tab.append(dict(model=m,subset=subset,arm=k,n=len(keys),items=len(set(ids)),correct=sum(u),acc=round(100*u.mean(),6),changed=mask.sum(),unchanged_pct=round(100*(1-mask.mean()),4),wins_vs_O=sum(u>o),losses_vs_O=sum(u<o),same_text_flip=sum((u!=o)&~mask),**stats(interval[j]),**{'V1minus_'+k:v for k,v in stats(interval[j+len(arms)]).items()}))
 write('B2_followup',tab)
if __name__=='__main__':
 items,main,labels=label();linked(items,main);later(main,labels)
