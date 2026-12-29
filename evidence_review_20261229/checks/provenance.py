"""분모와 원본 위치 대조. 원문 위젯이나 번역의 의미를 재판정하지 않는다."""
from lib import *
from controls import fields,uid
def mappings():
 r=jl('followup_rel_6lang/annotation/referents_review.jsonl')
 log('mapping flags',len(r),sum(x['parallel_semantics_reviewed'] for x in r),Counter((x['span_reviewed'],x['gui_labels_reviewed'])for f in r for x in f['locales'].values()))
 for name,f in [('review_6pairs_p12','review_state'),('review_en_zh','review_status')]:
  log(name,Counter(t[f]for t in jl(Q+name+'.jsonl')))
 a=csvr(W+'mapping_audit_review.csv');log('audit',len(a),[(k,Counter(r[k] for r in a)) for k in a[0]if k in ('verdict','decision','status')])
 maps={r['parallel_id']:r for r in jl(Q+'reference_mappings.jsonl')}
 log('mapping',Counter((r['label_provenance'],r['screenshot_verified'],r['human_reviewed']) for r in maps.values()))
 oldhash=sha((root/'followup_rel_4lang/data/rel_all_366/conditions_4lang.jsonl').read_bytes())
 for m in M:
  if m!=M[4]:assert extract(m,'expa','old')[2]['dataset_sha256']==oldhash
 log('legacy input lock',oldhash)
 rr={uid(t):t for p in ['OR','T']for t in jl(Y+p+'_gemma_conditions.jsonl.gz')}
 rows=jl(W+'T_gemma_first_spans.jsonl')+jl(X+'T_gemma_first_spans.jsonl.gz')
 table={(r['pair_id'],r['field'],r['ref_id']):r for r in rows}
 counts=Counter();diff=[]
 for (i,a),r in rr.items():
  if a!='T':continue
  m=maps[r['parallel_id']];src=r['query_language']
  for f,original in fields(rr[i,'O']).items():
   assert original==m['fields'][src][f]
   for arm in ('R','T'):
    h=original
    for s in sorted(m['spans'][src][f],key=lambda x:-x['start']):
     t=table[i,f,s['ref_id']]
     label=t['translation'if arm=='T'else 'screen_text']
     h=h[:s['start']]+label+h[s['end']:]
    counts[arm,h==fields(rr[i,arm])[f]]+=1
    if h!=fields(rr[i,arm])[f]:diff.append(dict(pair=i,arm=arm,field=f))
 if diff:write('A1_rebuild_differences',diff)
 log('rebuild all O fields from mappings and replace R/T',counts)
 for p in [X+'translations_gemma_meta.json',W+'translations_gemma_meta.json']:
  if p in arc or p in dev:
   meta=js(p);log(p,{x:meta.get(x)for x in ['model_id','revision','mlx_lm','max_tokens','decoding']})
def runs():
 a=[]
 for p in paths('^analysis_(6x6_rest_20261122|uitars_6x6_20261116)/logs/(par/)?(.*_)?(rq1|rq2|textdep).log$'):
  y=data(p).decode()
  a.append(dict(file=p,completed='completed' in y,halted='Execution halted' in y,mins=round(sum(map(float,re.findall('elapsed ([0-9.]+) min',y))),2),sha256=sha(y)))
 write('A3_logs',a);assert sum(r['completed']for r in a)==15
 log('fits saved logs',len(a),sum(t['halted'] for t in a))
 missing=js(analysis(M[2])+'results.json')['provenance']['inputs']['rel_old']
 log('expected rel_old SHA256',missing)
 total=0;found=[]
 for p in set(paths('(^|/)(full_rel|rel_full|rel6.*?/full|full)/results.jsonl(.gz)?$',dev)+paths('(^|/)(full_rel|rel_full|rel6.*?/full|full)/results.jsonl(.gz)?$')):
  if 'rstem' in p:continue
  total+=1
  if sha(data(p))==missing:found.append(p)
 log('JSONL results candidates checked',total,'hits',found)
 pl=js('data/followup/summary.json')
 for m in [M[0],M[3]]:
  b=pl[m]['heldout']['generation']['all']
  assert b['correct']==[int(r['correct'])for r in csvr(E/'B2_followup.csv') if r['model']==m and r['subset']=='all']
 for row in csvr(E/'B1_clock.csv'):assert sha((root/row['image_path']).read_bytes())==row['sha256']
 log('B1 clock files & B2 published counts OK')
 base=js('data/controls/legacy.json')
 for m in M:
  a=js(mixed(m)+'summary.json')
  assert len(csvr(mixed(m)+'contrasts.csv'))>=7
 log('A2 summaries parsed',len(M))
if __name__=='__main__':mappings();runs()
