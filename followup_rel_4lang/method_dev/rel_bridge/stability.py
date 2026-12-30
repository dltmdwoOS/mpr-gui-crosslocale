"""Cross-check new answers against both historical runs. Never substitute an old label."""
from collections import Counter
from .history import prior, read_rows
from .analyze import results, rows_for, IV, QW, WORK, PHASE, save, read, sha


def compare(model):
    rows=rows_for('factorial')
    answers=results(model,'factorial',rows)
    index={r['id']:i for i,r in enumerate(rows)}
    source=prior.one('^method_6lang_fixedL_20261125/results/heldout/'+model+'/.*/OT/full/predictions.jsonl.gz')
    out={}
    for name,old,conditions in [('OR',read_rows(model,'rel'),{'O':'O','R':'RR'}),
                                 ('OT',prior.jl(source),{'M_S':'O','M_H':'TT'})]:
        audit={arm:Counter() for arm in conditions.values()}
        seen=set()
        for rec in old:
            k=rec['pair_id']
            if k not in index or rec['condition'] not in conditions:
                continue
            arm=conditions[rec['condition']]
            assert (k,arm) not in seen
            seen.add((k,arm))
            i=index[k]
            obs=answers[i][arm]
            row=rows[i]
            gold=row['gold']
            assert rec['gold_answer']==gold and rec['question']==row['texts'][arm]
            old_label=rec['parsed_generated_label']
            counter=audit[arm]
            counter.update(dict(n=1,prompt_equal=int(prior.sha(rec['rendered_prompt'])==obs['prompt_sha256']),
                                label_equal=int(old_label==obs['label']),
                                old_correct=int(old_label==gold),new_correct=int(obs['label']==gold),
                                recovered=int(old_label!=gold==obs['label']),
                                regressed=int(old_label==gold!=obs['label'])))
        for arm,c in audit.items():
            assert c['n']==4174 and c['new_correct']-c['old_correct']==c['recovered']-c['regressed']
            out[name+'_'+arm]=dict(c)
    return out


def main():
    if not __debug__:
        raise ValueError('Assertions required')
    dest=PHASE.parent/'rel_bridge'
    data={m:compare(m) for m in (IV,QW)}
    archived=read(dest/'summary.json')
    assert archived['plan_sha256']==sha(WORK/'plan.json')
    for m,checks in data.items():
        for label,values in checks.items():
            assert archived['factorial'][m]['label']['all']['correct'][label.split('_')[-1]]==values['new_correct']
    save(dest/'stability.json',data)
    lines=['# 후속 4,174쌍의 과거 예측과 신규 실행 비교','',
           '11월 O/R/C/F 실행과 고정 편집기 O/T 실행의 개별 정답을 이번 5조건 실험과 대조했다. 각 셀의 원문 질문, 보기, 정답, 평가 쌍 식별자가 같아야 비교에 포함한다. 표의 값은 쌍의 개수다. 프롬프트 일치는 화면 토큰이 들어간 최종 대화 문자열의 SHA-256 일치다. 영상 텐서와 배치, 수치 연산의 동일성까지 보증하지 않는다.',
           '','|모델|과거 실행과 조건|프롬프트 일치|답안 일치|과거 정답|이번 정답|회복|하락|',
           '|---|---|---:|---:|---:|---:|---:|---:|']
    for m,checks in data.items():
        for label,values in checks.items():
            fields=['prompt_equal','label_equal','old_correct','new_correct','recovered','regressed']
            lines.append('|'+'|'.join([m,label,*[str(values[k]) for k in fields]])+'|')
    lines+=['','OR_O와 OT_O는 서로 다른 시기에 풀었던 원문을 같은 신규 O와 대조한다. RR은 과거 R과 TT는 과거 T와 입력이 같다. 계산에 사용된 과거와 현재의 모든 정답은 별도로 유지했다. 과거 R과 T를 연결한 수치는 사후 검산으로 구분하며 5조건 결과에는 섞지 않았다.','',
            '[집계](stability.json) · [과거 실행끼리 비교](HISTORICAL_KO.md) · [코드](../../rel_bridge/stability.py)']
    (dest/'STABILITY_KO.md').write_text('\n'.join(lines)+'\n')


if __name__=='__main__':
    main()
