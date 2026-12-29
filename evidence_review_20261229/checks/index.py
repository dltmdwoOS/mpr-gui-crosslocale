"""기준 커밋, 원천 파일과 표 행을 주장별로 결합한다."""
from lib import *
def rows(f):return csvr(E/(f+'.csv'))
def tagged(p):
 if not p:return ''
 path=p.split('!')[0]
 if path in arc:return 'ARC/'+p
 if path in dev:return 'DEV/'+p
 if path in dis:return 'DIST/'+p
 return 'LOCAL/'+p
def joined(paths):return ' | '.join(dict.fromkeys(tagged(p) for p in paths if p))
def ci(r,p=''):return '['+r[p+'lo']+', '+r[p+'hi']+']' if r.get(p+'lo') else ''
run=rows('A3_B3_runs'); lineage=rows('A12_lineage');rel=rows('A1_ORCF_lineage')
versions={r['model']:r['revision'] for r in run}
versions.update({'mean':'7 models (A3_B3_runs.csv)','Gemma':'86cc6a8dedbc456dd0e4af01a9d09f396f77e558','V1':'configs/stem_only_v1.json','REL':'adjudicated v1','GT':'annotations_20261103','mapping':'reference_mappings.jsonl','DEV':'paper','DIST':'reproduce.py'})
for r in lineage:assert versions[r['model']]==r['revision']
G='원시 재집계';B='기존 표만 확인';P0='일부 누락';Z='미발견';CF='결과 충돌';LOC='소스 위치만 확인'
table=[]
def add(c,m,exp,inp,out,an,n,exclude,wt,score,est,band,cmd,state,limit,ref,sv=None):
 id0=c+'-'+str(1+sum(r['claim_id'].startswith(c+'-')for r in table)).zfill(3)
 loc=' '.join([inp,out,an]);revision=' | '.join(k+'='+v for k,v in [('DEV',D),('ARC',A),('DIST',T)]if k+'/' in loc)
 table.append(dict(claim_id=id0,model=m,version=sv or versions[m],experiment=exp,input=inp,output=out,analysis=an,sha=revision or 'DEV='+D,location='Git + local'if 'LOCAL/' in loc else 'Git',denominator=n,exclusion=exclude,weighting=wt,score=score,estimate=est,ci95=band or '미산출',command='python -B checks/'+cmd+'.py',status=state,limitation=limit,detail=ref))
def put(c,r,e,inp,out,an,n,exc,wt,cmd,detail,limit,state=G,score='생성 정오 차이 %p',v=''):
 add(c,r['model'],e,inp,out,an,n,exc,wt,score,r[v+'pp'],ci(r,v),cmd,state,limit,detail+'.csv')
def archive(m,arm):
 return joined(r['path'] for r in run if r['model']==m and r['arm'].startswith(arm))
q0='ARC/'+Q+'conditions_6lang.jsonl.gz'
ot='ARC/'+Y+'{OR,T}_gemma_conditions.jsonl.gz'
follow='DIST/data/followup/'
local='LOCAL/followup_rel_4lang/method_dev/artifacts/'
for r in rows('A1_ORCF'):
 m=r['model'];inc=bool(r['aggregate_n'])
 put('A1ORCF',r,r['group']+' '+r['contrast'],q0,joined(x['file']for x in rel if x['model']==m)+(' | DIST/data/controls/legacy.json' if inc else ''),'ARC/'+analysis(m)+'results.json',int(r['raw'])+int(r['aggregate_n']or 0),'D 불일치, A1_exclusions.csv, '+r['group'],'쌍 가중, 문항 군집','orcf','A1_ORCF','기존 3576묶음은 집계만, 결합 CI 금지'if inc else 'F 화면 반복. 추가 상호작용 및 두 화면 제외는 탐색',P0 if inc else G)
for r in rows('A1_OTR'):
 m=r['model']
 put('A1OTR',r,r['subset']+' '+r['contrast'],ot,joined(x['file']for x in lineage if x['model']==m and x['mode']=='expa'),'ARC/'+analysis(m)+'expA_analyze/summary.json | checks/controls.py',r['n'],'T 신규 중복 4 제거, '+r['subset'],'문항 동일 가중 '+r['items'],'controls','A1_OTR','Gemma 12B MLX 4bit 1차. 주 비교 Holm 2개, 부가 분할 탐색. 실행 해시 A12_lineage.csv')
for r in rows('A1_OCR'):
 if r['gui']!='all':continue
 add('A1OCR','Gemma' if r['condition']=='T'else 'mapping',r['field']+' '+r['condition'],ot+' | ARC/'+Q+'reference_mappings.jsonl','DIST/data/rel/retrieval.json.gz','checks/controls.py',r['n'],'T 신규 중복 제외','이름 사용 횟수','정규화 후 전체 OCR 후보 일치 수',r['ocr'],'','controls',G,'같은 위젯 여부 미확인','A1_OCR.csv')
add('A1MAP','mapping','실제 화면 검수','ARC/followup_rel_6lang/annotation/referents_review.jsonl','ARC/'+Q+'reference_mappings.jsonl','ARC/expA_translation_6lang_20261115/make_inputs.py',4284,'중복 제거','명칭·필드·문항·GUI','실화면 검수','확인 기록 미발견','','provenance',Z,'병렬 QA proxy','A1_widget_review_ids.csv')
add('A1FLIP',M[4],'T와 R 질문 전체 동일',ot,joined(x['file']for x in lineage if x['model']==M[4] and x['mode']=='expa'),'checks/controls.py',271,'사후 동일 문자열','쌍','정오 불일치',1,'','controls',CF,'동일 prompt SHA, T A / R C, 원인 미확정','A12_same_prompt_flips.csv')
for r in rows('A2_factorial'):
 m=r['model']
 put('A2',r,r['contrast'],'ARC/'+S,joined(x['file'] for x in lineage if x['model']==m and x['mode']=='stem'),'ARC/'+mixed(m)+'contrasts.csv | ARC/analysis_rstem6_20261118/analyze_rstem6.py',4740,'158×30 전체','문항 동일 가중','controls','A2_factorial','S,P,I에 Holm. 0회 꼬리는 검정 해상도 한계')
add('A2TEXT','V1','V1과 Rstem 최종 본문 일치','ARC/'+S,'DIST/data/rel/localized_questions.jsonl.gz','checks/controls.py',4740,'158×30','쌍','정확 일치',2930,'','controls',G,'둘 다 불변 27 포함','A2_scope.csv')
for r in rows('A3_fits'):
 m=r['model']
 put('A3',r,r['stage']+' '+r['effect'],archive(m,'O'),tagged(r['path']),tagged(r['diag'])+' | DIST/analysis/glmm/',r['n'],'DID는 REL, 나머지는 6×6 전체','모형 조정 확률','grids','A3_fits','R 재적합 안 함. 입력 정오 대조 및 세션·진단 확인',B,'조정 %p')
for m in [M[0],M[2]]:
 add('A3',m,'후속 full-grid 적합',archive(m,'O'),'ARC/analysis_6x6_rest_20261122/results/ (해당 적합 없음)','DIST/analysis/glmm/',79020,'전체 6×6','모형 조정 확률','조정 %p','미확인','','extra' if m==M[0]else 'grids',P0 if m==M[0]else Z,'전체 입력 빌드 성공, 적합 미발견' if m==M[0]else '원문 REL 11676만 확인','A3_B3_runs.csv')
add('A3DIFF',M[4],'초기와 후속 DID',archive('internvl','O'),archive(M[4],'O'),'checks/grids.py | checks/extra.py',79020,'같은 키','쌍','생성 라벨 불일치',1183,'','extra',CF,'DID 12.57과 12.82. 실행을 구분','A3_internvl25_runs.csv')
ad='DEV/annotation/rel_text_dependency/'
for c,e,n,h,s,u in [('A4','합의본',366,'302/64',G,'모델 출력 비노출, UI 정답 표시'),('A4','지침과 UI',366,'정답 녹색 표시',CF,'지침 5행과 47행 충돌'),('A4','합의 전 판정','미상','κ 미산출',Z,'독립 원표 필요')]:
 add(c,'REL',e,ad+'data/pilot_manifest.json',ad+'outputs/rel_annotations_integrated_366.csv | DIST/data/diagnosis/annotations.csv',ad+'app.py | '+ad+'static/app.js',n,'REL','문항','라벨',h,'','follow',s,u,'A4_selection.csv')
add('A4GT','GT','기준 상자','DEV/annotation/rel_grounding/data/frame.json','DEV/followup_rel_4lang/grounding_eval/annotations_20261103/','DEV/followup_rel_4lang/grounding_eval/annotation_audit.json',713,'716 중 양쪽 유효','화면','IoU ≥ .5',546,'','follow',G,'주석 라벨과 별개','checks/follow2.log')
for r in rows('B1_linked'):
 r['model']=M[0]
 put('B1',r,r['subset']+' '+r['measure'],follow+'development_inputs.json.gz',follow+'ground.json.gz | '+follow+M[0]+'_development.json.gz','DEV/'+R+'phase_b/verify.py | checks/follow.py',r['n'],r['subset'],'문항 군집 두 과제 동시','follow','B1_linked','과제와 프롬프트 다름. 매개 효과 미검정',G,'V1−O 또는 그 차이 %p')
for r in rows('B2_followup'):
 m=r['model']
 for v in (['','V1minus_'] if r['subset']=='all' and r['arm'] not in ['original','proposed']else ['']):
  put('B2',r,r['subset']+' '+('V1−'+r['arm'] if v else r['arm']+'−O'),follow+'heldout_inputs.json.gz | ARC/'+H+'pairs_new.jsonl.gz',follow+m+'_heldout.json.gz','DEV/'+R+'phase_b/summary.json | checks/follow.py',r['n'],'B2_missing.csv, '+r['subset'],'쌍 가중, 문항 군집','follow','B2_followup','후속 관찰 표본. 추가 비교 미보정',v=v)
for r in rows('B3_REL'):
 m=r['model']
 put('B3',r,'V1−O '+r['subset'],archive(m,'O') if m!='mean' else 'DIST/data/rel/paired.csv.gz',archive(m,'V1') if m!='mean' else 'DEV/'+R+'review/audit.json','checks/grids.py | checks/extra.py',r['n'],'O와 V1 교집합, '+r['subset'],'쌍 가중, 문항 군집','grids','B3_REL','실행 차이 A3_B3_runs.csv. 미편집도 실제 정오 유지',P0 if m==M[2] and r['subset']=='full' else G)
for r in rows('B3_capabilities'):
 for s in ['gen','first']:
  add('B3CAP',M[0],r['dimension'],archive(M[0],'O'),archive(M[0],'V1'),'DIST/data/rel/{original,aligned}.csv.gz',r['n'],'matched 포함','쌍',s+' 순정답 수',r[s+'_net'],'','extra',G,'두 채점 규칙 분리','B3_capabilities.csv')
add('B3RET','V1','검색 점수 누락 복원','DIST/data/rel/retrieval.json.gz | LOCAL/B3_vector_banks.csv',local+'mpr_gui_6x6_margin010_v1/journal.sqlite','DIST/src/alignment/worker.py',30,'REL mismatch 10980 중 저장 점수 누락','쌍','치환·보류 결정 일치',30,'','retrieval',G,'CPU 재생성 벡터 포함. 최초 벡터 동일성 미확정','B3_recovered.csv')
for r in rows('B4_UGIF'):
 put('B4U',r,'UGIF V1−O '+r['subset'],local+'ugif_v1/items.jsonl.gz | DIST/data/ugif/geometry.json.gz','DEV/'+R+'ugif_results/'+r['model']+'/outcomes.jsonl.gz','checks/external.py',r['n'],r['subset'],'행 가중 '+r['unit'],'external','B4_UGIF','영어 GUI·보기, 파생 문항')
for r in rows('B4_Venus'):
 r['model']=M[0]
 put('B4V',r,r['mode']+' '+r['arm']+'−O',local+'review_v1/external.jsonl.gz',local+'review_v1/qwen3_vl_8b/journal.sqlite','DEV/'+R+'review/rescore.json',r['n'],'spatial, 실패 오답','화면 군집','external','B4_Venus','REL MCQ와 별개',G,'위치 정답률 차이 %p')
for r in rows('B4_history'):
 m=r['model'];nov=r['phase']!='old4';f=tagged(r['source']) if r['source']else local+'external_baselines_v1/'
 if r['rerun']:f=local+'p1p2_incremental_v1/p1_solver/predictions.sqlite | ARC/'+r['source'].split(' + ')[1]
 add('B4H',m,r['phase']+' '+r['arm'],('ARC/'+S if r['phase'] in ['old4','dev'] else 'ARC/'+H+'pairs_new.jsonl.gz'),f,('ARC/analysis_methodL_20261125/summary_7models.csv' if r['phase']=='dev' else 'ARC/analysis_heldout_20261127/out_'+m+'/summary.json')if nov else 'DEV/'+R+'EXTERNAL_BASELINES_RESULTS_KO.md',r['n'],r['phase'],'쌍','생성 정답 수',r['correct'],'','external',G,'V1과 다른 실행. 입력 경로는 대조 키와 정답 출처','B4_history.csv')
add('B4BACK','DEV','서버 백업 경로','ARC/README_KO.md','server_archive_20261121/','ARC/method_6lang_fixedL_20261125/heldout_prep/PIPELINE_MAP.md','19 GB 표기','해당 없음','해당 없음','경로 단서','실물 미확인','','provenance',LOC,'접근 가능 백업에서 원본 미발견','MISSING_KO.md')
for r in rows('B2_screens'):
 m=r['model']
 put('B2SCREEN',r,'V1−'+r['arm'],local+'review_v1/donors.jsonl.gz',follow+m+'_screens.json.gz | DEV/'+R+'review/'+m+'/correct.json.gz','checks/screens.py',r['n'],'후속 6200','방향쌍, 문항 군집','screens','B2_screens','보관 정오 전수 및 별도 SQLite 직접 응답 일부. 편집 빈도가 다름')
for name,r in js('data/followup/summary.json')['primary'].items():
 add('BPRIMARY',M[0]if name.startswith('ground') else 'Qwen3-VL-8B + InternVL3.5-4B',name,follow+'development_inputs.json.gz'if name.startswith('ground')else follow+'heldout_inputs.json.gz','DEV/'+R+'phase_b/','DEV/'+R+'phase_b/verify.py',r['pairs'],'기존 주분석','쌍 가중 문항 군집','효과 %p',r['delta_pp'],str(r['ci95']),'follow',G,'Holm p='+str(r['holm']),'checks/phase_b.log',sv=versions[M[0]]+(' / '+versions[M[3]]if not name.startswith('ground')else ''))
 table[-1]['command']='python -B '+R+'phase_b/verify.py (DEV root)'
write('EVIDENCE_INDEX',table)
log('index rows',len(table),Counter(r['status']for r in table))
