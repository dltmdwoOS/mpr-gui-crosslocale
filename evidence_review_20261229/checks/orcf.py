"""4조건 재구성, 입력과 실제로 실행된 행, 등록된 모형별 효과, 탐색 상호작용."""
from controls import *
def audit_inputs():
 q=Q+'conditions_6lang.jsonl.gz'
 c4=root/'followup_rel_4lang/data/rel_all_366/conditions_4lang.jsonl'
 maps={r['parallel_id']:r for r in jl(Q+'reference_mappings.jsonl')}
 manifest={r['image_path'].split('images/')[-1]:r['image_sha256'] for r in jl('data/rel/localized_questions.jsonl.gz')if r['dimension']=='rel'}
 cases=defaultdict(dict); z=Counter();exc=defaultdict(set);issues=defaultdict(set)
 for r in jl(q):
  i=r['parallel_id'];m=maps[i];s=r['query_language'];g=r['gui_language'];a=r['condition']
  assert r['pair_id']==i+'::'+s+'::'+g and a not in cases[r['pair_id']]
  cases[r['pair_id']][a]=r
  assert r['option_order']==list('ABCD') and list(r['options'])==list('ABCD')
  if m['text_dependency']!='dependent' or s==g:continue
  if a=='O' and r['source_issue']:
   exc[i].add(f'{s}-{g}');issues[i].add(r['source_issue']['reason'])
  ctx=s if a in 'OR' else g
  lang=s if a in 'OC' else g
  assert (r['context_language'],r['reference_language'])==(ctx,lang)
  for f,txt in fields(r).items():
   value={v['ref_id']:v['text'] for v in m['spans'][lang][f]}
   h=m['fields'][ctx][f]
   for span in sorted(m['spans'][ctx][f],key=lambda x:-x['start']):
    start,end=span['start'],span['end'];assert h[start:end]==span['text']
    h=h[:start]+value[span['ref_id']]+h[end:]
   assert h==txt
 for i,m in maps.items():
  if m['text_dependency']!='dependent':continue
  for a,b in itertools.permutations(langs,2):
   if i+'::'+a+'::'+b not in cases:
    assert {a,b}&set(m['excluded_locales'])
    exc[i].add(a+'-'+b);issues[i].add('JA 대응 스팬 없음')
 keep=set();distf=defaultdict(set); scope=Counter()
 for pid,d in cases.items():
  r=d['O'];i=r['parallel_id']
  assert set(d)==set('ORCF') and len({(v['image_path'],v['gold_answer'],v['query_language'],v['gui_language'],v['parallel_id'],tuple(v['option_order']))for v in d.values()})==1
  if r['matched'] or r['text_dependency']!='dependent' or r['source_issue']:continue
  keep.add(pid)
  p=r['image_path'].split('images/')[-1];z['image_hash_match']+=digest(p)==manifest[p]
  z['cross_locale_gold_diff']+=not r['gold_agrees_across_locales']
  distf[i,r['gui_language']].add(d['F']['question'])
  for arm in 'RCF':scope[arm,cmptext(r,d[arm])]+=1
 assert len(keep)==8922 and all(len(v)==1 for v in distf.values())
 assert 302*30==len(keep)+sum(map(len,exc.values()))
 assert z['image_hash_match']==len(keep) and not z['cross_locale_gold_diff']
 log('O/R/C/F',z,'distinct F',len(distf),'excluded',[(i,len(v)) for i,v in exc.items()])
 reason={'booking_3':'숙소 이름과 평점 차이','home_9':'방해 금지와 재생 상태 항목의 불일치','calendar_5':'새로고침과 연도별 일정 불일치','map_1':'언어별로 다른 기준 메뉴','settings_6':'앱 보관과 홈 레이아웃 불일치','Youtube_1':'내 동영상과 좋아요 목록 불일치','record_3':'녹음 번호 불일치','health_3':'요일 선택지 불일치'}
 write('A1_exclusions',[dict(item=i,n=len(v),directions=' '.join(sorted(v)),issue=reason.get(Path(i).stem,'JA 대응 스팬 없음'))for i,v in sorted(exc.items())])
 write('A1_edit_scope',[dict(arm=a,changes=b,n=n) for (a,b),n in sorted(scope.items())])
 for x in jl(c4):
  t=cases[x['pair_id']][x['condition']]
  assert short(x)==short(t) and fields(x)==fields(t)
 for x in jl(Y+'OR_gemma_conditions.jsonl.gz'):
  t=cases[x['pair_id']][x['condition']]
  assert short(x)==short(t) and fields(x)==fields(t)
 return cases,keep,sha(data(c4)),sha(data(q))
def main():
 cases,keep,h4,h6=audit_inputs(); lineage=[];tab=[]
 for m in M:
  ana=js(analysis(m)+'results.json')
  table=csvr(one('^data/controls/orcf/'+m+'.csv.gz',dis))
  distmap={r['item']+'::'+r['source']+'::'+r['screen']:list(map(int,[r[k] for k in 'ORCF']))for r in table}
  assert len(distmap)==len(table)
  vals={};score={}
  for seg in segments(m):
   if seg=='old' and m==M[2]:continue
   path,b,c=extract(m,'rel',seg)
   assert sha(b)==ana['provenance']['inputs']['rel_'+seg]
   cnt=Counter();unique=set(); f=set(); rows=set(); paired=defaultdict(set)
   for x in io.BytesIO(b):
    r=json.loads(x);i=r['pair_id'];arm=r['condition'];t=cases[i][arm]
    assert (i,arm) not in rows; rows.add((i,arm))
    assert short(r)==short(t) and fields(r)==fields(t) and r['option_order']==t['option_order']
    assert bool(r['generation_correct'])==(r['parsed_generated_label']==r['gold_answer'])
    assert (r['primary_analysis_eligible'] and r['text_dependency']=='dependent')==(i in keep)
    if i not in keep:continue
    score[i,arm]=int(r['generation_correct']);sid=r['prediction_source_input_id']
    unique.add(sid);cnt['n']+=1;cnt['reused']+=r['reused_prediction']
    cnt['prompt_matches']+=int(r['question'] in (r.get('rendered_prompt') or ''))
    paired[r['parallel_id'],r['gui_language'],r['question']].add(r['parsed_generated_label'])
    if arm=='F':f.add(sid)
   lineage.append(dict(model=m,segment=seg,file=path,sha256=sha(b),input_hash=c.get('dataset_sha256')==(h4 if seg=='old' else h6),rows_in_file=len(rows),**cnt,source_ids=len(unique),F_source_ids=len(f),same_question_label_disagreements=sum(len(v)>1 for v in paired.values())))
  assert len(score)==len(table)*4
  for i,y in distmap.items():
   assert [score[i,a] for a in 'ORCF']==y
   o,r,c,f=y;vals[i]=[r-o,c-o,f-c,f-r,f-c-r+o]
  for group in ['all6','noTH_both','noTH_screen','drop_two_screens']:
   keys=sorted(i for i in vals if group=='all6' or 'th' not in i.split('::')[-(1 if group=='noTH_screen' else 2):])
   if group=='drop_two_screens':
    if set(vals)!=keep: continue
    keys=sorted(i for i in vals if not(i.startswith('rel::1/booking_5.jpg::') and i.endswith('::fr') or i.startswith('rel::5/forest_5.jpg::') and i.endswith('::th')))
    for name,z in zip(['R_minus_O','C_minus_O','F_minus_C','F_minus_R','interaction'],boot([i.rsplit('::',2)[0] for i in keys],[vals[i]for i in keys])):
     tab.append(dict(model=m,group=group,raw=len(keys),contrast=name,**stats(z)))
    continue
   base=ana['rel']['generation_correct'][group]['dependent']
   if set(vals)!=keep:
    if group=='all6':
     for j,k in enumerate(base):
      v=js('data/controls/legacy.json')['orcf'][k]; n=v['quartets'];num=round(v['est_pp']*n/100)
      pp=100*(num+sum(vals[i][j] for i in keys))/len(keep)
      assert abs(pp-base[k]['est_pp'])<1e-8
      tab.append(dict(model=m,group=group,raw=len(keys),contrast=k,pp=pp,aggregate_n=n,aggregate_num=num))
    continue
   ct=sorted({i.rsplit('::',2)[0] for i in keys});idx={i:j for j,i in enumerate(ct)}
   sums=np.zeros((len(ct),5));sizes=np.zeros(len(ct))
   for i in keys:
    a=idx[i.rsplit('::',2)[0]];sums[a]+=vals[i];sizes[a]+=1
   ix=np.random.default_rng(42).integers(len(ct),size=(10000,len(ct)))
   den=sizes[ix].sum(1)
   for j,k in enumerate(['R_minus_O','C_minus_O','F_minus_C','F_minus_R']):
    d=np.sort(100*sums[:,j][ix].sum(1)/den)
    pp=100*sums[:,j].sum()/len(keys)
    p=min(1,2*(1+min(sum(d<=0),sum(d>=0)))/10001)
    b0=base[k]
    assert np.allclose([pp,d[249],d[9749],p],[b0[t]for t in ['est_pp','lo','hi','p_raw']],atol=1e-9)
    tab.append(dict(model=m,group=group,raw=len(keys),contrast=k,pp=pp,lo=d[249],hi=d[9749],p_raw=p,holm=b0['p_holm']))
   it=boot([i.rsplit('::',2)[0] for i in keys],[vals[i][-1]for i in keys])[0]
   tab.append(dict(model=m,group=group,raw=len(keys),contrast='interaction',**stats(it)))
  log(m,len(score),'raw conditions checked')
 write('A1_ORCF',tab);write('A1_ORCF_lineage',lineage)
if __name__=='__main__':main()
