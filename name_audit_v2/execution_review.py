"""Join the frozen CPU plan, independent input proof and finished worker receipts.

The four-condition/translation/stem panels and the five-condition experiment use
different batching contracts. Their row counts must not be added as sample sizes.
Run without a GPU or a production work directory.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent / 'reviewed'
FINAL = ROOT / 'primary'
PROOF = ROOT / 'predictions'
POOL = ROOT / 'resume' / 'panel'
NAMES = dict(qwen3_vl_8b='Qwen3-VL-8B', qwen3_vl_4b='Qwen3-VL-4B',
             internvl35_8b='InternVL3.5-8B', internvl35_4b='InternVL3.5-4B',
             internvl25_8b='InternVL2.5-8B', uitars_15_7b='UI-TARS-1.5-7B',
             minicpm_v45='MiniCPM-V 4.5')
ARMS = dict(rel=['O','R','C','F'], expa=['O','T','R'],
            stem=['O','R_stem','R_opts','R'], OT=['O','T'])


def read(p):
    return json.loads(p.read_bytes())


def lines(p):
    with gzip.open(p, 'rt', encoding='utf-8') as src:
        yield from map(json.loads, src)


def tab(p):
    with p.open(encoding='utf-8', newline='') as src:
        yield from csv.DictReader(src)


def sha(p):
    with p.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def assignments(plan):
    meta=read(POOL/'files.json')['table']
    models=list(plan['panel'].values())
    assert set(plan['panel'])==set(NAMES)
    for field in ('requests','aliases','linux','layers','choice','retry'):
        spec=meta[field+'.jsonl']
        assert {s[field+'_sha'] for s in models}=={spec['content']}
    def slots(field):
        s=meta[field+'.jsonl']
        assert s['content']==s['stored']
        raw=gzip.decompress((POOL/(s['stored']+'.gz')).read_bytes())
        assert hashlib.sha256(raw).hexdigest()==s['content']
        yield from map(json.loads,raw.splitlines())
    inputs=list(lines(PROOF/'inputs.jsonl.gz'))
    n=len(inputs)
    assert len({x[0] for x in inputs})==len({tuple(x[1:])for x in inputs})==n
    assert all(s['physical']==n and s['pending']==0 for s in models)
    proof={}
    for key,study,versions,_ in lines(PROOF/'slots.jsonl.gz'):
        if study not in ARMS:continue
        for arm,i,j in zip(ARMS[study],versions[0],versions[1],strict=True):
            k=(key,study,arm)
            assert k not in proof
            proof[k]=(i,j)
    old,new=defaultdict(set),defaultdict(set)
    tally=Counter()
    changed=Counter()
    used=set()
    for before,layer in zip(slots('aliases'),slots('layers'),strict=True):
        key,study,arm,i,j=before
        assert proof.pop((key,study,arm))==(i,j)
        assert before[:3]==layer[:3] and inputs[i][1]==inputs[j][1]
        tally[study,arm]+=1
        changed[study,arm]+=int(i!=j)
        if arm in ('O','F'):assert i==j
        old[i].add(j)
        new[j].add(i)
        used.update((i,j,*layer[3:]))
    assert not proof
    logical=sum(tally.values())
    assert all(s['logical_per_layer']==logical for s in models)
    rows=list(tab(ROOT/'logical_inputs.csv'))
    assert set(tally)=={(r['experiment'],r['condition'])for r in rows}
    for r in rows:
        k=r['experiment'],r['condition']
        assert (int(r['logical']),int(r['text']),int(r['pending']))==(tally[k],changed[k],0)
    for field,width in [('linux',1),('choice',1),('retry',2)]:
        for entry in slots(field):
            used.update(entry[-width:])
    assert used==set(range(n))
    return dict(logical=logical,edited=sum(changed.values()),old=len(old),new=len(new),
                split=sum(len(x)>1 for x in old.values()),merge=sum(len(x)>1 for x in new.values()),
                both=len(set(old)&set(new)),total=n,extra=n-len(set(old)|set(new)))


def factorial_changes(model):
    """Count affected pairs only once, even if the change spans several arms."""
    keys=[r['id'] for r in lines(PROOF/(model+'_bridge24.jsonl.gz')) if r['primary2']]
    keep=set(keys)
    assert len(keep)==len(keys)>0
    trace=FINAL/'trace'
    arms=('O','RR','RT','TR','TT')
    before,after={},{}
    assignment,groups={},{}
    for tag,key,arm,source,canonical,batch,slot,digest,text in lines(trace/(model+'_factorial.jsonl.gz')):
        if key not in keep or tag not in ('v1','v2'):continue
        out=before if tag=='v1' else after
        assert (key,arm) not in out
        assert canonical in arms and 0<=slot<4 and batch>=0
        assert groups.setdefault((source,batch),digest)==digest
        ref=(key,canonical,text)
        assert assignment.setdefault((source,batch,slot),ref)==ref
        out[key,arm]=(source,canonical,batch,slot,digest,text)
    assert set(before)==set(after)=={(k,a) for k in keep for a in arms}
    for frame in (before,after):
        for k in keep:
            entries=[frame[k,a] for a in arms]
            # Equivalent prompts have exactly one response slot in this frame.
            assert len(set(entries))==len({x[-1] for x in entries})==len({x[:-1] for x in entries})
    hits=set()
    seen=set()
    for k,a,patches,fields,h0,h1,location in lines(trace/'factorial_changes.jsonl.gz'):
        if k not in keep:continue
        assert (k,a) not in seen
        seen.add((k,a))
        assert (h0,h1)==(before[k,a][-1],after[k,a][-1])
        assert bool(fields)==(h0!=h1)
        if h0!=h1:
            assert patches and a!='O'
            hits.add((k,a))
    assert hits=={x for x in before if before[x][-1]!=after[x][-1]}=={x for x in before if before[x]!=after[x]}
    return len(keep),len({k for k,a in hits}),len(hits)


def summarize(partial):
    plan=read(FINAL/'rerun_plan.json')
    status=read(FINAL/'audit_status.json')
    assert plan['review']==status['review'] and not status['partial']
    for path,digest in status['files'].items():
        assert sha(FINAL/path)==digest
    counts=assignments(plan)
    events=list(tab(FINAL/'execution.csv'))
    workers={r['run']:r for r in tab(FINAL/'workers.csv')}
    transfer={r['model']:r for r in tab(FINAL/'transfer.csv')}
    def amount(rows,key='physical'):
        return sum(int(v[key]) for v in rows)
    active=[]
    for model,title in NAMES.items():
        if partial and model not in transfer:continue
        r=transfer[model]
        pred=read(PROOF/(model+'_receipt.json'))
        c=pred['contract']
        cfg=plan['panel'][model]
        assert c['checkpoint']==cfg['model_spec']
        assert c['slots']==cfg['requests_sha'] and c['alias']==cfg['aliases_sha']
        assert c['review']==cfg['review']==plan['review']
        assert cfg['old_results_used_in_new_panel']==0
        assert r['contract']==pred['contract_sha'] and r['sha256']==pred['sha']
        assert pred['label_digest']==sha(PROOF/(model+'_panel.jsonl.gz'))
        assert pred['status']=='DONE' and pred['gate']['pass_gate']
        assert r['edition']==pred['edition']
        runs=set(r['run_ids'].split())
        assert pred['run'] in runs and workers[pred['run']]['exit']=='0'
        subset=[x for x in events if x['run'] in runs]
        assert subset and all(x['job']=='panel' and x['model']==model for x in subset)
        generated=[x for x in subset if x['part'] in ('image_prefix_validation','paired_full')]
        calib=[x for x in subset if x['part']=='old_controls_and_native']
        assert amount(generated)==pred['n']==counts['total']==int(r['paired_inputs'])
        assert amount(generated,'generation_calls')==int(r['suffix_batches'])==pred['batches']
        assert amount(calib)==int(r['native'])==pred['native']
        assert int(r['paired_invalid'])==pred['unparsed']
        active.append(dict(model=title,edition=r['edition'],physical=amount(generated),
                           calls=amount(generated,'generation_calls'),native=amount(calib),
                           controls=amount(calib,'generation_calls'),unparsed=pred['unparsed'],
                           seconds=sum(float(x['step_seconds'])for x in generated)))
    dropped=[r for r in events if r['job']=='panel' and r['verdict']=='failed']
    for v in {r['run'] for r in dropped}:
        parts=[r for r in dropped if r['run']==v]
        assert {x['part'] for x in parts}=={'image_prefix_validation','old_controls_and_native'}
        assert all(v not in row['run_ids'].split() for row in transfer.values())
    bridge=[]
    for m,b in plan['bridge'].items():
        a=plan['control'][m]
        old=[x for x in events if x['job']=='solver' and x['model']==m]
        new=[x for x in events if x['job']=='bridge24' and x['model']==m]
        assert old and new and all(x['exit']=='0' for x in old+new)
        assert amount(old)==a['fresh']+a['paired_old']+a['smoke']
        assert a['logical']==a['physical']+a['aliases']
        assert a['physical']==a['reuse']+a['fresh']
        assert amount(new)==b['counts']['fresh']+b['counts']['unchanged_probe']
        assert {x['part']:int(x['generation_calls'])for x in new if x['part']!='control'}==b['planned']
        for rows in [old,new]:
            assert amount(rows)==4*amount(rows,'generation_calls')
        eligible,pairs,cells=factorial_changes(m)
        assert (eligible,cells)==(b['counts']['eligible'],b['counts']['eligible_inputs_changed'])
        bridge.append([NAMES[m],amount(old),amount(new),amount(old+new,'generation_calls'),
                       eligible,pairs,cells])
    assert len(bridge)==2 and bridge[0][-3:]==bridge[1][-3:]
    assert len(active)==7 or partial
    def render(entries):
        return '\n'.join('| '+' | '.join(f'{x:,}'if isinstance(x,int)else str(x)for x in r)+' |' for r in entries)
    model_rows=[[r[k]for k in ('model','edition','physical','calls','native','controls','unparsed')]+
                [f"{r['seconds']/60:.1f}"] for r in active]
    total=sum(x['physical'] for x in active)
    return f"""# 계획한 입력과 완료한 호출의 대조

[계획](rerun_plan.json)은 추론 전에 동결한 자료라서 상태 값이 바뀌지 않는다. 실제 실행은 [작업별 기록](workers.csv), [처리량](execution.csv), [응답 대조](transfer.csv)로 확인한다. 아래 수는 계산 비용을 세는 단위다. 동일 문항의 여러 언어와 비교가 반복되므로 통계적 표본 수로 쓰지 않는다.

## 모델별 명칭 통제 실험

모델마다 교정 전과 교정 후 각각 {counts['logical']:,}개 조건 행을 점검했다. 이 가운데 문항 문자열이 바뀐 행은 {counts['edited']:,}개였다. 한 명칭이 여러 실험에 등장한다. 원문 O와 전체 병렬 질문 F의 예상 밖 변화는 0개였다.

- 화면 바이트와 전체 질문을 함께 묶으면 교정 전 {counts['old']:,}개, 교정 후 {counts['new']:,}개 입력이다. 두 판이 공유한 입력은 {counts['both']:,}개이고, 교정 전 입력 하나가 여러 개로 갈라진 경우는 {counts['split']:,}개, 여러 입력이 하나가 된 경우는 {counts['merge']:,}개다.
- 두 판의 합집합에 중간 교정 및 번역 재현, 별도 보기 순서와 재시도 분석용 {counts['extra']:,}개를 더해 모델마다 {counts['total']:,}개가 된다. 원래 행부터 두 판의 모든 입력 번호를 교차 확인했다. 대상 없는 입력 번호와 중복 응답은 허용하지 않는다.
- 완료한 {len(active)}개 모델의 통제 실험은 총 {total:,}개 입력이었다. 이 중 묶음 검증을 통과하여 본 실행에 이어 쓴 입력은 한 번만 센다. 각 모델의 검증용 일반 생성은 별도다. 탈락한 실행 {len(set(r['run']for r in dropped))}회의 {amount(dropped):,}개 입력은 두 열 모두에서 제외했다.

| 모델 | 실행 | 분석 입력 | 언어 생성 호출 | 일반 대조 입력 | 일반 대조 호출 | 분석 미파싱 | 분석 처리 분 |
|---|---|---:|---:|---:|---:|---:|---:|
{render(model_rows)}

처리 분은 해당 입력을 처리한 배치의 호스트 경과 시간 합이다. 다운로드·로드·별도 대조·집계는 제외했다. 모델과 배치 수가 모두 다르므로 속도 우열의 근거로 쓰지 않는다. p03은 질문마다 전체 언어 입력을 다시 계산한다. 같은 화면의 영상 특징만 재사용했다.

## 본문과 보기의 명칭 출처를 바꾼 후속 5조건

[동일 위치의 배치 재생](FACTORIAL_KO.md)은 위와 별도다. 같은 입력이더라도 원래 배치에서 함께 묶이는 입력이나 순서가 달라지면 해당 묶음을 다시 풀었다. 각 단계의 대조와 교정 전 입력 재실행을 아래 입력 수에 포함했다. 과거에 생성한 답을 그대로 사용한 경우는 새 호출에서 제외했다.

| 모델 | 2.3 단계 입력 | 2.4.1 추가 입력 | 4행씩 묶은 호출 수 | 최종 평가 방향 | 그중 입력 변경 방향 | 바뀐 조건 행 |
|---|---:|---:|---:|---:|---:|---:|
{render(bridge)}

한 문항의 한 언어 조합에서 여러 조건이 함께 바뀔 수 있다. 각 모델에서 {pairs:,}개 방향의 {cells:,}개 조건 행이 바뀌었다. 각 방향 안에서 같은 문자열을 쓰는 조건은 같은 응답을 사용하고, 다른 문자열은 별도 응답에 연결했는지 두 판에서 각각 확인했다.

[보조 실험](SUPPLEMENT_KO.md)과 [화면 검수 및 번역](DECISIONS_KO.md)의 호출은 이 두 표에서 모두 제외했다. 과거 자료를 복구할 수 없었거나 처음부터 실행하지 않은 조건은 [실험별 원장](coverage.csv)에 별도로 표시했다.
"""


if __name__=='__main__':
    p=argparse.ArgumentParser()
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--available',action='store_true')
    mode.add_argument('--write',action='store_true')
    args=p.parse_args()
    if not __debug__:raise RuntimeError('Checks require assertions')
    output=summarize(args.available)
    target=FINAL/'EXECUTION_KO.md'
    if args.available:print(output)
    elif args.write:target.write_text(output,encoding='utf-8')
    else:assert target.read_text(encoding='utf-8')==output
    print('Input and execution counts verified.')
