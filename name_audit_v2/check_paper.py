"""Check the numbers we actually typeset, including signs, units and CI endpoints.

This is separate from re-estimation in verify_results: a correctly computed CSV
does not preclude a transposed column or a rounding error in the Korean text.
"""
from pathlib import Path
import csv
import gzip
import re
import argparse
from functools import lru_cache

R=Path(__file__).resolve().parent/'reviewed'
T=R/'tables'
P=R/'primary'
TWO=('qwen3_vl_8b','internvl35_4b')
SEVEN=(TWO[0],'qwen3_vl_4b','internvl35_8b',TWO[1],'internvl25_8b','uitars_15_7b','minicpm_v45')
NAMES=('Qwen3-VL-8B','Qwen3-VL-4B','InternVL3.5-8B','InternVL3.5-4B',
       'InternVL2.5-8B','UI-TARS-1.5-7B','MiniCPM-V 4.5')
DISPLAY=dict(zip(SEVEN,NAMES,strict=True))

def read(f):
    p=T/f
    with (gzip.open if p.suffix=='.gz' else open)(p,'rt',encoding='utf-8',newline='') as src:
        yield from csv.DictReader(src)

@lru_cache(maxsize=4)
def table(f):
    d={}
    for r in read(f+'.csv.gz'):
        if r['weighting']!='pair' or r['metric'] not in ('generation','point+generation'):
            continue
        k=tuple(r[x] for x in ('model','sample','comparison','statistic','experiment'))
        assert k not in d,k
        d[k]=r
    return d

def retrieve(f,exp):
    def lookup(model,name,s='v2',c='all'):
        return table(f)[model,s,c,name,exp]
    return lookup

def pair(x):return tuple(x[k] for k in ('estimate','lo','hi'))

def markdown(stem):
    tables=[]
    active=False
    for i,line in enumerate((P/(stem+'.md')).read_text().splitlines(),1):
        if not line.startswith('|'):
            active=False
            continue
        if not active:
            active=True
            tables.append([])
        elif not line.startswith('|---'):
            h,*cells=(v.strip() for v in line.strip('|').split('|'))
            tables[-1].append((stem,i,h,cells))
    return tables

def check(row,*values,title=None):
    stem,i,h,cells=row
    assert title is None or h==title,(stem,i,h,title)
    assert len(cells)==len(values),(stem,i,len(cells),len(values))
    for cell,expected in zip(cells,values,strict=True):
        nums=re.findall(r'[-+]?\d+(?:\.\d+)?',cell.replace(',','').replace('−','-'))
        if not isinstance(expected,(tuple,list)):expected=(expected,)
        assert len(nums)==len(expected),(stem,i,cell,expected)
        for n,v in zip(nums,expected,strict=True):
            digits=len(n.partition('.')[2])
            assert abs(float(v)-float(n)) <= (.500001*10**(-digits) if digits else 1e-10),(stem,i,cell,v)
    return len(cells)

def factorial():
    n=0
    arms,contrasts,origins,split,paired=markdown('FACTORIAL_KO')
    def get(m,name,s='v2',c='all'):
        return retrieve('bridge24_'+m,'source_B200_24')(m,name,s,c)
    for row,k in zip(arms,['O','RR','RT','TR','TT'],strict=True):
        vals=[]
        for m in TWO:
            r=get(m,'accuracy_'+k)
            assert int(r['n'])==3545 and not int(r['unparsed'])
            vals.extend([r['correct'],100*int(r['correct'])/3545])
        n+=check(row,*vals,title=k)
    for row,k in zip(contrasts,('RR_O','TT_O','RR_TT','stem','options','stem_minus_options','interaction'),strict=True):
        n+=check(row,*[pair(get(m,k)) for m in TWO])
    for row,k in zip(origins,('v1','common_v1','v2','change','batch_only','backend_only','correct_names','rekey_only'),strict=True):
        rs=[get(m,'RR_TT',k) for m in TWO]
        n+=check(row,*[pair(r) if k in ('change','correct_names') else r['estimate'] for r in rs])
    for row,k in zip(split,('none','wrong_only','correct_only','correct_and_wrong'),strict=True):
        a,b=(get(m,'options',c=k) for m in TWO)
        assert a['n']==b['n']
        n+=check(row,a['n'],*[pair(r) if k!='none' else r['estimate'] for r in (a,b)])
    cells=[r for r in read('within_choice.csv') if r['scope']=='primary']
    for row,k in zip(paired,('item','item_gui','item_gui_distractor_slots'),strict=True):
        rs=[r for r in cells if r['block']==k]
        assert tuple(r['model']for r in rs)==TWO
        common={tuple(r[key]for key in ('items','strata','wrong_n','both_n')) for r in rs}
        (items,strata,w,b),=common
        n+=check(row,items,strata,(w,b),*[(r['difference_pp'],r['lo'],r['hi'])for r in rs])
    return n

def automatic():
    n=0
    main,control,errors,ground=markdown('AUTOMATIC_KO')
    fetch=retrieve('auto','auto_REL')
    for row,m in zip(main,SEVEN,strict=True):
        r=fetch(m,'V1_O')
        a,=(a for a in read('dependency_interaction.csv')if a['sample']=='v2' and a['group']=='full' and a['model']==m)
        assert a['n']==r['n']
        n+=check(row,r['n'],fetch(m,'accuracy_O')['correct'],fetch(m,'accuracy_V1')['correct'],
                 (r['wins'],r['losses']),pair(r),(a['dep'],a['ind']),(a['difference'],a['lo'],a['hi']),title=DISPLAY[m])
    fetch=retrieve('controls_auto','phaseB_follow')
    for row,k in zip(control,('proposed_O','V1_t_matched_positions','V1_retrieved_hint','V1_ocr_augmented',
                              'V1_full_translate_gui','V1_b_inline','V1_same_family','V1_other_family'),strict=True):
        n+=check(row,*[pair(fetch(m,k)) for m in TWO])
    r,=(r for r in read('retrieval_summary.csv') if r['sample']=='v2' and r['group']=='eligible')
    vals=[int(r[k])for k in ('unlocated','already_visible','target_not_in_ocr','rank_below_top1','margin_on_top1','identifier')]
    assert sum(vals)==int(r['required'])-int(r['aligned'])
    for row,v in zip(errors,vals+[sum(vals)],strict=True):n+=check(row,v)
    fetch=retrieve('linked','ground_link')
    for row,m in zip(ground,TWO,strict=True):
        count=lambda k:fetch(m,'accuracy_'+k)['correct']
        n+=check(row,(count('O'),count('V1')),(count('mcq_O'),count('mcq_V1')),
                 fetch(m,'ground')['estimate'],fetch(m,'MCQ')['estimate'],pair(fetch(m,'gap')),title=DISPLAY[m])
    return n

def contracts():
    n=0
    old,*_=markdown('CONTRACTS_KO')
    match={r['model']:r for r in read('cross_run.csv') if r['metric']=='generation'}
    diff={(r['model'],r['weighting']):r for r in read('history.csv.gz')
          if r['metric']=='generation' and r['experiment'] in ('joined_follow','joined_follow_frja_only')
          and r['sample']=='v1' and r['comparison']=='all' and r['statistic']=='R_T'}
    assert len(diff)==14 and len(match)==7
    for m,row in zip(SEVEN,old,strict=True):
        a=match[m]
        assert a['n']==diff[m,'item']['n']==diff[m,'pair']['n']
        n+=check(row,a['n'],a['matched_correct'],a['matched_label'],diff[m,'item']['estimate'],
                 diff[m,'pair']['estimate'],title=DISPLAY[m])
    return n

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.parse_args()
    print('Matched table cells:',factorial()+automatic()+contracts())
