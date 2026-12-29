"""교집합은 (문항, 질문 언어, 화면 언어)로 계산. 표본별 분석 단위를 분리한다."""
from lib import *
from follow import inputs
def rows(f):return csvr(E/(f+'.csv'))
out=[]
def put(name,start,drop,why,ids,n,unit='방향쌍',ref='-',overlap='-',pairs='-'):
 out.append(dict(experiment=name,initial=start,excluded=drop,exclusion_or_ids=why,items_retained=ids,analyzed=n,unit=unit,overlap_reference=ref,items_overlap=overlap,pairs_overlap=pairs))
def items(x):return {r.rsplit('::',2)[0]for r in x}
d={r['item']for r in rows('A4_selection') if r['dependency']=='dependent'}
dv=set(inputs('development'));h=set(inputs('heldout'))
full={i+'::'+a+'::'+b for i in d for a,b in itertools.permutations(langs,2)}
excluded={r['item']+'::'+q.replace('-','::') for r in rows('A1_exclusions')for q in r['directions'].split()}
o=full-excluded
t=dv-{r['pair'] for r in rows('A1_duplicates')if r['type']=='T new duplicate'}
g={r['pair_id']for r in js('data/followup/ground.json.gz')}
assert len(o)==8922 and len(items(o))==301 and len(t)==4736 and not items(dv)&items(h)
put('A3 6×6',2195,0,'6과제, 질문·화면 언어 일치 포함',2195,79020,'격자 행','REL',366,13176)
put('A4 REL',366,0,'A4_selection.csv',366,366,'문항','D / I','302 / 64')
put('A4 구조 후보',366,187,'A4_selection.csv noncandidate. 4언어 12방향 모든 조건, 본문 참조 1개, 양쪽 변경',179,179,'문항','개발',158)
put('A4 상자 확정',179,9,'A4_selection.csv excluded. 원본 excluded_items.json',170,170,'문항','개발',158)
put('A4 상자 main',170,12,'A4_selection.csv pilot',158,158,'문항','개발',158)
put('A4 양측 상자',716,3,'유효 상자 두 개 필요, 주분석과 독립적인 감사',179,713,'화면')
for name,s,n0,why,other,key in [
 ('A1 ORCF',o,9060,'A1_exclusions.csv','개발',dv),('A1 ORCF vs OTR',o,9060,'동일 문항이라도 방향 필터가 다름','OTR',t),
 ('A1 ORCF vs 후속',o,9060,'source_issue와 화면 제외 기준 차이','후속',h),
 ('A1 OTR',t,4740,'A1_duplicates.csv 신규만, 기존 10 유지','A2',dv),
 ('A2',dv,4740,'보기 중복 및 source_issue 유지','후속',h),
 ('B1',g,1896,'4언어만','A2',dv),('B1 vs OTR',g,1896,'입력 키 교집합, 실행은 별개','OTR',t),
 ('B2',h,6240,'B2_missing.csv. B2_source_issue_ids.csv는 포함','개발',dv)]:
 put(name,n0,n0-len(s),why,len(items(s)),len(s),'방향쌍',other,len(items(s)&items(key)),len(s&key))
for f,arm,orig,start,note in [('A1_OTR','R_minus_T',t,4736,'A1_filter_ids.csv, 언어 양측 제외 또는 문자열 사후 분할'),('B2_followup','proposed',h,6200,'A4_selection.csv, B2_source_issue_ids.csv')]:
 for r in rows(f):
  if r['model']==M[0] and r.get('arm',r.get('contrast'))==arm:
   put(f+' '+r['subset'],start,start-int(r['n']),note,r['items'],r['n'],'방향쌍',f+' 전체',r['items'],r['n'])
for r in rows('B1_linked'):
 if r['measure']=='ground':
  put('B1 '+r['subset'],1896,1896-int(r['n']),'언어 방향 또는 큰 상자 제외, checks/lineage.log',r['items'],r['n'],'방향쌍','B1',r['items'],r['n'])
put('B3 IV35 O',13176,1500,'B3_O_missing.csv. 일치 1467, 불일치 33',366,11676,'격자 행','V1',366,11676)
put('B3 공통',10980,33,'B3_O_missing.csv 언어 불일치만. B3_common_extras.csv 7쌍은 포함',366,10947,'방향쌍','개발 ∪ 후속',366,10940)
put('B3 검색',10980,0,'B3_recovered.csv 30쌍 CPU 캐시 대조',366,10980,'방향쌍','공통',366,10947)
put('B4 UGIF',1647,'화면 기록에서 목록 구성','265개 과제, 104화면 106목록, 인용 변형 포함',274,2664,'언어·인용 행')
for r in rows('B4_UGIF'):
 if r['model']==M[0]and r['unit']=='image_sha256':
  put('B4 UGIF '+r['subset'],2664,2664-int(r['n']),'원본 items.jsonl.gz 필드로 하위 집합 지정',r['items'],r['n'],'언어·인용 행','UGIF',r['items'],r['n'])
put('B4 Venus spatial',1029,0,'형식 오류는 오답',1029,1029,'문제')
put('B4 TT CLP',1896,1,'rel::5/forest_9.jpg::zh::ru',158,1895,'방향쌍','B1',158,1895)
put('B4 L 개발',4740,0,'11월 L 전용',158,4740,'방향쌍','A2',158,4740)
put('B4 L 당시 held-out',6240,40,'B2_missing.csv',208,6200,'방향쌍','B2',208,6200)
put('B4 occurrence',12400,0,'S와 H 합산 조건 행, 재추론 각 2134행',208,12400,'조건 행','B4 당시 held-out',208,6200)
write('SAMPLE_FLOW',out)
log('flow',len(out))
