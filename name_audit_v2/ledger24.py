"""One audit row per theoretical pair, independent of model responses.
All indices ending in _line are one-based physical line / CSV record numbers.
"""
from tables24 import *
from build import FIVE,cross,stems,kinds
from historical import MODELS
from compile24 import universe,output
from revise import INDEX,invalid,pending,corrected
from topup import MAP,FINAL,JOBS,lock
import ledger,permutation24 as perm, re,sys
from itertools import product
def level(r):
    return r.get('layer','roles' if r['old_ref_id']!=r['new_ref_id']else 'boundary')
def short_spans(v):
    return [[s['ref_id'],s['start'],s['end'],s['text']]for s in sorted(v,key=lambda x:x['start'])]
def full_ledger(partial=False):
    root=output(True) if partial else FINAL
    record=lock()
    u=universe(partial)
    old=list(objs(X/'map1'))
    maps=list(objs(MAP))
    base=list(objs(N/'items.jsonl'))
    pats=list(objs(FINAL/'patches.jsonl'))
    spots=defaultdict(list)
    loc=defaultdict(list)
    for j,r in enumerate(pats,1):
        spots[pid(r),r['locale'],r['field']].append(j)
        loc[pid(r),r['locale']].append(j)
    evidence=ledger.issues()
    checks={(pid(z),z['locale']):(j,z) for j,z in enumerate(csvrows(OUT/'source_checks.csv'),2)}
    assert len(checks)==2196 and len(pats)==213
    entries=[]
    unresolved=[]
    earlier=defaultdict(list)
    for z in csvrows(N/'review_pending.csv'):earlier[pid(z),z['locale']].append(z)
    vcount=Counter()
    for i,m in enumerate(maps):
        b=base[i]
        p=pid(m)
        assert pid(b)==p==INDEX[i]
        fields_index={}
        for f in F:
            core=b['fields'][f]
            roles=core['roles'].copy()
            for n in spots[p,'en',f]:
                patch=pats[n-1]
                if level(patch)=='unquoted':roles[patch['new_ref_id']]=patch['semantic_role']
            fields_index[f]=dict(roles=roles,original_method=core['method'],task=core['task'],reference_en=m['fields']['en'][f])
        entry=dict(parallel_id=p,i=i,selection=b['selection'],group=b['dependency'],fields=fields_index,locales={})
        for l in L:
            idx,stamp=checks[p,l]
            a=b['locales'][l]
            assert a['source']==stamp['source_hash'] and a['image']==stamp['screen_hash']
            assert (stamp['status']=='open')==pending(i,l,l)
            assert (stamp['status']=='exclude')==invalid(i,l,l)
            assert stamp['review_key']==corrected(i,l,stamp['original'])
            ev=evidence[p,l]
            byfield={}
            for f in F:
                orig=(old[i]['spans'][l]or {}).get(f,[])
                fixed=(m['spans'][l]or {}).get(f,[])
                assert (orig!=fixed)==bool(spots[p,l,f])
                if m['spans'][l]:
                    assert sorted(fields_index[f]['roles'])==sorted(s['ref_id']for s in fixed)
                text=m['fields'][l][f]
                assert text==old[i]['fields'][l][f]
                marked=text
                for span in sorted(fixed,key=lambda x:-x['start']):
                    s,e=span['start'],span['end']
                    assert text[s:e]==span['text']
                    marked=marked[:s]+'□'+marked[e:]
                cue=a['checks'].get(f,{})
                raw_flags=cue.get('flags',[])
                byfield[f]=dict(ordered_spans=short_spans(fixed),flags23=raw_flags,
                      positions=cue.get('relations',[]),patch_lines=spots[p,l,f],outside_spans=marked)
                vcount['fields']+=1
                vcount['roles']+=len(fixed)
                vcount['fields_multiple']+=len(fixed)>1
            det=[v for v in earlier[p,l]if v['kind'] in ('excluded','mapping_missing','manual_resolution','text_ambiguity')]
            def flag(kind,f,reason,needed):
                unresolved.append(dict(parallel_id=p,locale=l,fields=f,kind=kind,action=stamp['status'],reason=reason,
                        needed=needed,source_sha=a['source'],image_sha=a['image'],source_checks_line=idx,
                        expected='same_mask_all_arms'if kind=='open' else 'separate'))
            if pending(i,l,l):
                reasons=[s['review_reason']for s in det if s['kind']=='manual_resolution']
                if stamp['question']!='-':reasons.append(stamp['question'])
                reason=' | '.join(dict.fromkeys(reasons))or stamp['observed']
                f=' '.join(sorted({s['fields']for s in det if s['kind']=='manual_resolution'}))or 'QABCD'
                flag('open',f,reason,'resolve wording and visible anchor or ambiguity at native resolution; included with separate removal sensitivity')
            for v in det:
                tag=v['kind']
                if tag=='manual_resolution':continue
                if tag=='text_ambiguity':
                    if spots[p,l,v['fields']] or stamp['status']!='retained':continue
                flag(tag,v['fields'],v['review_reason'],v['needed'])
            entry['locales'][l]=dict(source_checks_line=idx,review=stamp['status'],
                    source_evidence=[n+'.csv#'+str(j)for n,j,_ in ev],
                    key=[stamp['original'],stamp['review_key']],fields=byfield,permutation=stamp['canonical_to_local'])
        entries.append(entry)
    writejsonl(root/'items24.jsonl',entries)
    writecsv(root/'review_pending.csv',unresolved)
    assert len(entries)==366
    counts=Counter()
    report=[]
    for k,r in sorted(u.items()):
        p,q,g=keys(k)
        i=r['index']
        t=entries[i]
        assert pid(t)==p
        one,two=r['v1'],r['v2']
        reasons=[checks[p,l][0] for l in dict.fromkeys([q,g])]
        slots=sorted(set(loc[p,q]+loc[p,g]))
        prior='missing'if not one else 'matched' if r['diagonal']else 'eligible' if r['eligible1']else 'source_issue'
        after=prior if prior!='eligible' else 'confirmed_exclusion' if not r['keep'] else 'open_included' if r['pending']else 'retained'
        assert (after in ('open_included','retained'))==r['eligible2']
        if not r['keep']:
            assert i==5 or any(checks[p,l][1]['status']=='exclude' for l in (q,g))
        if r['pending']:assert any(checks[p,l][1]['status']=='open' for l in (q,g))
        changed={a:[f for f in F if not two[a]or one[a][f]!=two[a][f]] for a in one if one[a]!=two[a]}
        patches_by_field={f:[j for j in slots if pats[j-1]['field']==f] for f in F}
        fields24={f:'patch' if jj else 'missing'if not one else 'role_join'if t['fields'][f]['roles']else 'context'for f,jj in patches_by_field.items()}
        assert set(changed)<=set('RCT')
        assert all(patches_by_field[f]for a in 'RC' for f in changed.get(a,[]))
        assert not changed or slots
        assert not any(a in changed for a in 'OF')
        tags=dict(pair_id=k,i=i,category=r['category'],split=r['split'],group=r['dep'],selection=t['selection'],
               status_v1=prior,status_v2=after,original_issue=r['reason'],source_checks_lines=reasons,
               patch_lines=slots,changes=changed,fields=fields24,role_evidence_line=i+1,
               keep=r['keep'],open=r['pending'],answer=[r['gold1'],r['gold2']],image_sha=r['sha'],
               question_screen_layout='Codex_thumbnail_all',independent_human=False)
        if i==5 and not r['keep']:tags['exception']='Different item immediately left of Skating'
        if perm.applies(r):tags['optional_identity']='choice_repair.csv'
        split=r['split']
        if split!='-':
            oldshape,oldans=kinds(one['R'],one['T'],r['gold1'])
            tags.update(otr=[r.get('primary1'),r.get('primary2')],translation=r['translation'],
                        duplicates=[r['dup1'],r['dup2']],shape=[oldshape,r['shape']],answer_edit=[oldans,r['answer_edit']])
            if split=='follow':tags['five']=[a for a in FIVE if cross(one)[a]!=cross(two)[a]]
            else:tags['scope']=[a for a in stems(one)if stems(one)[a]!=stems(two)[a]]
        for flag in [r['category'],prior,'review_'+after]:counts[flag]+=1
        for a in changed:counts['edited_'+a]+=1
        report.append(tags)
    assert (counts['seed100'],counts['extra212'],counts['missing'],counts['eligible'],counts['source_issue'])==(100,212,33,10714,236)
    assert sum(r['status_v2']in ('retained','open_included') for r in report)==9566
    assert len(report)==len(u)==366*36
    assert set().union(*(set(r['patch_lines'])for r in report))==set(range(1,len(pats)+1))
    writejsonl(root/'audit.jsonl',report)
    totals=dict(review=record,partial=partial,joins=counts,roles=vcount,ledger=Counter(r['kind']for r in unresolved),
        files={n:filehash(root/n)for n in ('review_pending.csv','audit.jsonl','items24.jsonl')})
    save(root/'audit_status.json',totals)
    print(now(),counts,vcount,totals['ledger'])
    return report
if __name__=='__main__':full_ledger('--partial'in sys.argv)
