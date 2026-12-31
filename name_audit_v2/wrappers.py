"""Version 2.1. Strip only attested, unquoted wrappers, never whole-option or explicit labels."""
from base import *
import re
def core(l,field,s):
    patterns={
      'th':(r'^(?:ฟิลด์|ชื่อส่วน|นับถอยหลัง |สวิตช์เปิดปิด |สวิตช์สลับ )',r' label$'),
      'ru':(r'^(?:Поле |Заголовок раздела |Вкладка |Переключатель |на (?=Уведомление о конфиденциальности$))',
            r' (?:label|icon|button|text|вкладка|текст обратного отсчета)$'),
      'zh':(r'(?!)',r'(?: button|部分标题|进度条|挑战|倒计时|切换)$'),
      'ja':(r'(?!)',r'の$' if field.endswith('のセクション') else r'(?!)')}
    if l not in patterns:return 0,len(s)
    left,right=patterns[l]
    a=re.search(left,s)
    b=re.search(right,s)
    return a.end() if a else 0, b.start() if b else len(s)
def proposals(maps):
    photos=pics()
    for m in maps:
        for f,method in m['methods'].items():
            if not method.startswith('unquoted_option_label_with_wrapper_rule'):continue
            for l in L:
                if not m['spans'][l] or ('explicit' in method and l in ('fr','ja')):continue
                s,=m['spans'][l][f]
                v=m['fields'][l][f]
                a,b=core(l,v,s['text'])
                if a>=b or (not a and b==len(s['text'])):continue
                assert a<b and s['text'][a:b].strip()==s['text'][a:b]
                fixed=dict(s,start=s['start']+a,end=s['start']+b,text=s['text'][a:b])
                yield dict(parallel_id=pid(m),locale=l,field=f,occurrence=0,semantic_role=m['spans']['en'][f][0]['text'],
                           old_span=s,new_span=fixed,old_ref_id=s['ref_id'],new_ref_id=s['ref_id'],source_hash=sha(v),
                           rationale='label_span left a grammatical or UI wrapper attached to an unquoted label',
                           evidence=dict(local=v,pivot=m['fields']['en'][f],screen_sha=photos[pid(m),l]['sha'],generator=method),
                           reviewer='Codex-text',version='2.1')
if __name__=='__main__':
    for r in proposals(origin()):print(pid(r),r['locale'],r['field'],r['new_span']['text'])
