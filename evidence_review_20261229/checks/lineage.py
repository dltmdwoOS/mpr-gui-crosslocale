"""표본 해시와 중복 복사본, 집계의 출처를 기록한다."""
from lib import *
def collect():
 out=[];x=csvr(E/'A12_lineage.csv'); y=csvr(E/'A1_ORCF_lineage.csv')
 for r in x+y:
  path=r['file'].split('!')[0]
  if path not in arc:continue
  source=path.split('/unpacked/')[-1]
  for copy in paths('/'+re.escape(source)+'$'):
   if copy==path or '/unpacked/' not in path:continue
   same=arc[copy]==arc[path] or r['sha256']==sha(data(copy))
   out.append(dict(primary=path,alternate=copy,same_content=same,blob=arc[copy],primary_sha256=r['sha256']))
 if out:write('A12_copies',out)
 log('copies',len(out),Counter(r['same_content']for r in out))
 t=csvr(analysis(M[2])+'provenance_rel_rows.csv.gz')
 old=[r for r in t if r['source']=='old']
 assert len(old)==len({r['input_id']for r in old})==23424
 log('missing old provenance',len(old),Counter(r['experiment_fingerprint']for r in old))
 ref=jl('followup_rel_4lang/rstem_ropts_inputs/reference_internvl35_20261109_OR.jsonl')
 log('partial recovery',len(ref),Counter(r['condition']for r in ref))
 for name in ['mapping_audit_review','mapping_audit_review_rest196']:
  rows=csvr(W+name+'.csv')
  log(name,len(rows),len(set(r['parallel_id']for r in rows)),Counter(x['verdict']for x in rows))
 rd=[r for r in csvr(E/'A3_B3_runs.csv')if 'rel6new' in r['path']][0]
 a=[r['runtime_ms']for r in jl(rd['path']) if not r['reused_prediction'] and r.get('runtime_ms')]
 log('IV35 RTX4090 batch1',len(a),np.mean(a),'ms')
 out=[]
 for m in M:
  rows=csvr('data/controls/'+m+'.csv.gz')
  for arm in 'OTR':
   s=defaultdict(list)
   for r in rows:
    if r['condition']==arm:s[r['pair'].rsplit('::',2)[0]].append(int(r['correct']))
   out.append(dict(model=m,arm=arm,n=sum(map(len,s.values())),items=len(s),correct=sum(map(sum,s.values())),accuracy_equal_items=100*np.mean([np.mean(v)for v in s.values()])))
 write('A1_OTR_counts',out)
 mt={r['item']for r in csvr(E/'A4_selection.csv')if r['selection']=='main'}
 audits=js(W+'mapping_audit_affected_pairs.json')
 ids=defaultdict(set)
 for r in csvr(E/'A1_duplicates.csv'):
  if r['type'].startswith('T'):ids[r['pair']].add('new_duplicate')
 for issue in ['mapping_error','uncertain']:
  for i in audits[issue]:
   if i.rsplit('::',2)[0] in mt:ids[i].add(issue)
 for r in jl(X+'T_gemma_conditions.jsonl.gz'):
  if not r['eligible_without_source_adjudication']and r['parallel_id'] in mt:ids[r['pair_id']].add('source_issue')
 write('A1_filter_ids',[dict(pair=i,flags=' '.join(sorted(flags)))for i,flags in sorted(ids.items())])
 write('B2_source_issue_ids',[dict(pair=r['pair_id'])for r in jl(H+'pairs_new.jsonl.gz')if r['source_issue']])
 big=js('followup_rel_4lang/grounding_eval/annotation_audit.json')['main_broad_region_items_gt_0_15']
 log('broad item IDs',sorted(big)if isinstance(big[0],str) else list(big[0]))
 log('B2 source_issue',len(csvr(E/'B2_source_issue_ids.csv')))
if __name__=='__main__':collect()
