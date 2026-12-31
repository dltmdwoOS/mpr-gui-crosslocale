"""Roll up fix -> affected rows -> immutable slots -> batches. A patch line is
an exposure, not an estimate of that line's causal effect. No answer reads."""
from tables24 import *
from build import stems,cross,FIVE
from ledger24 import level
from historical import history,MODELS
from compile24 import universe,output
from topup import FINAL,JOBS,lock
from screen_overlay import BOX
from panel_schedule import arrange
from plan24 import source_fields
import bridge24,sys
STUDY={'rel':'B4/B5 O/R/C/F','expa':'B6 O/T/R','OT':'B11 follow OT','stem':'B7 location',
       'factorial':'source x location','retry':'B9 untranslated','proxy':'B8 retrieval/coverage',
       'anchor':'grounding','source':'original grid + paired families','linked':'paired grounding',
       'mix':'pre-registered pilot + main scope','solver':'same-input automatic arms'}
PANEL='|'.join(MODELS)
PAIR=QW+'|'+IV
def supplements(folder,u,ledger,pinfo,allhits,note):
    """Trace every legacy test with its own physical IDs. A shared translation
    prompt can also change an option outside the modified field."""
    models={}
    jobs=defaultdict(list)
    for r in csvrows(OUT/'legacy1944'/'name_calls.csv'):
        if r['task']!='control':jobs[r['id'],r['condition']].append(r['stamp'])
    for r in csvrows(OUT/'precision'/'jobs.csv'):
        if r['phase']!='control':jobs[r['key'],'T_BF16'].append(r['stamp'])
    assert len(jobs)==203 and all(len(v)==2 for v in jobs.values())
    pending=set(jobs)
    records=[]
    for (k,a),stamps in sorted(jobs.items()):
        study='precision_calls' if a=='T_BF16' else 'source_oracle_calls'
        models[study]='Gemma 3 12B BF16' if a=='T_BF16' else 'Qwen3-8B'
        STUDY[study]='deprecated precision' if a=='T_BF16' else 'development source spans'
        hits=[h for h in ledger[k] if pinfo[h][1]==keys(k)[1]]
        assert hits,(k,a)
        records.append([k,study,a,hits,stamps])
        for h in hits:note(h,k,study,a,True,True,True,'paired_editor',stamps[-1])
    rowsz(folder/'legacy_calls.jsonl.gz',records)
    per=[]
    for tag,m in [('four25','qwen25_vl_7b'),('supplement112',QW),('extra_'+QW,QW),('extra_qwen3_vl_4b','qwen3_vl_4b')]:
        root=Y/tag
        if not (root/'aliases.jsonl').exists():
            assert tag.startswith('extra_')
            continue
        manifest=read(root/m/'plan.json')
        assert filehash(root/'aliases.jsonl')==manifest['aliases_sha']
        assert filehash(root/'requests.jsonl')==manifest['requests_sha']
        groups=list(objs(root/'screens.jsonl'))
        by={j:g['n']for g in groups for j in g['slots']}
        table=list(objs(root/'requests.jsonl'))
        assert len(by)==sum(len(g['slots'])for g in groups)==len(table)
        changes=[];seen=set();physical=set()
        for k,t,a,*ij in objs(root/'aliases.jsonl'):
            assert (k,t,a)not in seen
            seen.add((k,t,a))
            physical.update(ij)
            r=u[k];p,q,g=keys(k)
            assert all(table[j][1]==r['sha'] for j in ij)
            study=tag+'/'+t
            models[study]=m
            STUDY[study]={'four25':'B3 initial 4 languages','supplement112':'development follow-up 112'}.get(
                tag,'deprecated precision' if t=='retired_precision'else 'development source spans')
            if tag=='four25':
                old,new=r['eligible1'],r['eligible2']
            else:
                old=(tag=='supplement112' or t=='retired_precision' or
                     (r['split']=='dev' and k!='rel::5/forest_9.jpg::zh::ru'))
                new=old and r['keep']
            hits=[]
            if a in ('R','C','R_stem'):
                fields=[Q] if a=='R_stem' else F
                f=a[0]
                diff={y for y in fields if r['v1'][f][y]!=r['v2'][f][y]}
                hits=[h for h in ledger[k]if pinfo[h][2]in diff]
                assert bool(diff)==(ij[0]!=ij[-1])
            elif (k,a)in jobs or a in ('T','T_MLX','T_BF16'):
                pending.discard((k,a))
                hits=[h for h in ledger[k] if pinfo[h][1]==q]
            change=ij[0]!=ij[-1]
            if len(set(ij))>1:assert hits,(tag,k,t,a)
            source=[h for h in allhits.get(k,[]) if not h.startswith('P')]
            if not hits and not source:continue
            slots=[by[j]for j in ij]
            for h in hits:
                note(h,k,study,a,change,old,new,'paired_supplement',slots[-1])
            for h in source:
                note(h,k,study,a,False,old,new,pinfo[h][3],slots[-1])
            changes.append([k,t,a,hits,source,ij,slots,int(old),int(new)])
        assert physical<=by.keys()
        name=folder/(tag+'_changes.jsonl.gz')
        rowsz(name,changes)
        per.append(dict(tag=tag,model=m,logical=len(seen),touched=len(changes),direct=sum(
            z[5][0]!=z[5][-1]for z in changes),physical=len(table),groups=len(groups),
            trace=filehash(name),batches=filehash(root/'screens.jsonl')))
    if len(per)==4:assert not pending
    writecsv(folder/'supplement.csv',per)
    return models
def scope(t,r,v):
    if t=='rel':return r['eligible'+v]
    if t in ('expa','retry','factorial'):return r['primary'+v]
    return v=='1' or r['keep']and (t!='OT' or r['translation']!='failed_first_generation')
def link_archive(folder,focus,reference):
    """Check *logical* aliases as well as canonical members of original batches.
    Each new slot comes from the paired benchmark. No RTX archive is overwritten."""
    roster=[]
    for m in MODELS:
        seen=defaultdict(list)
        for run,r in history(m):
            t=run['kind'];k=r['id'];a=r['arm']
            key=k,t,a
            if key not in focus:continue
            # Input IDs and canonical pointers distinguish alias splits: even if a
            # canonical text is unchanged, a former alias can acquire a new slot.
            seen[run['compact'],r['batch']].append([r['input_id']==r['src_id'],k,t,a,r['src_id'],r['rendered']])
        by=Counter()
        changed_labels=[]
        path=folder/(m+'_original_batches.jsonl.gz')
        for (f,b),rr in seen.items():
            changed=any(reference[k,t,a][0]!=reference[k,t,a][1] for _,k,t,a,*_ in rr)
            by['changed_groups']+=changed
            for direct,k,t,a,*_ in rr:
                old,new=reference[k,t,a]
                by['changed_logical']+=new!=old
                by['affected_aliases']+=(not direct and new!=old)
            changed_labels.append([f,b,rr])
        rowsz(path,changed_labels)
        touched={ (mfile,gid) for mfile,gid,lst in changed_labels if
                any(reference[k,t,a][0]!=reference[k,t,a][1]for _,k,t,a,*_ in lst) }
        companions=[]
        for run,r in history(m):
            if (run['compact'],r['batch']) in touched and r['input_id']==r['src_id']:
                companions.append([run['compact'],r['batch'],r['id'],r['arm'],reference[r['id'],run['kind'],r['arm']][0]])
        assert len(touched)==by['changed_groups'] and {(x[0],x[1])for x in companions}==touched
        path2=folder/(m+'_original_members.jsonl.gz')
        rowsz(path2,companions)
        roster.append(dict(model=m,examined_groups=len(seen),**by,canonical_rows_if_replay_old_batches=len(companions),
                     map_sha=filehash(path),members_sha=filehash(path2)))
    writecsv(folder/'archive.csv',roster)
    return roster
def bridge(folder,partial):
    indexed={}
    allruns=[]
    for m in (QW,IV):
        s=bridge24.plan(m,partial)
        assert s.stamp==read(s.dest/'plan.json')
        a=s.prior
        loc={}
        def place(name,rows,gs,indices):
            for n in indices:
                dig=bridge24.old.digest(rows,gs[n])
                for slot,(i,arm)in enumerate(gs[n]):
                    r=rows[i]
                    key=name,r['id'],arm
                    assert key not in loc
                    loc[key]=[n,slot,dig,sha(r['texts'][arm])]
        place('b1',a.orig,a.jobs,range(len(a.jobs)))
        place('b23',a.rows,a.jobs2,range(len(a.jobs2)))
        for name,(rows,idx)in a.tasks.items():place('prev_'+name,rows,a.jobs2,idx)
        for name,(rows,idx,gs)in s.tasks.items():place(name,rows,gs,idx)
        counts=Counter()
        def rows():
            for (tag,k,arm),pt in sorted(s.pointers.items()):
                z=loc[pt]
                assert pt[1]==k and sha(bridge24.txt(s.allr[k],tag)[arm])==z[3]
                if tag=='v2':
                    assert indexed.setdefault((k,arm),[*pt,z[0]])==[*pt,z[0]]
                    counts[pt[0]]+=1
                yield [tag,k,arm,pt[0],pt[2],*z]
        path=folder/(m+'_factorial.jsonl.gz')
        rowsz(path,rows())
        assert sum(counts.values())==s.ctr['version_v2']
        allruns.append(dict(model=m,version='final inputs',mapping=filehash(path),counts=counts,
                       tasks=s.ctr['fresh'],batches=s.ctr['batches'],plan=filehash(s.dest/'plan.json')))
    save(folder/'factorial.json',allruns)
    return indexed
def main(partial=False):
    out=Y/'partial' if partial else FINAL
    folder=out/'trace'
    folder.mkdir(exist_ok=True,parents=True)
    root=Y/('partial_panel'if partial else 'panel')
    metadata=read(out/'audit_status.json')
    assert metadata['review']==lock() and metadata['partial']==partial
    u=universe(partial)
    pats=list(objs(FINAL/'patches.jsonl'))
    ids={i+1:v for i,v in enumerate(pats)}
    namep=lambda i:f'N{i:03d}'
    pinfo={namep(i):[pid(v),v['locale'],v['field'],level(v),'patches.jsonl',i] for i,v in ids.items()}
    raw={}
    for j,s in enumerate(csvrows(OUT/'source_checks.csv'),2):
        p=pid(s);l=s['locale']
        if s['status']=='exclude':what='quarantine'
        elif s['status']=='open':what='retain_open'
        elif s['original']!=s['review_key']:what='answer_only'
        else:continue
        rid=f'S{j:04d}'
        raw[p,l]=rid
        pinfo[rid]=[p,l,'QABCD',what,'source_checks.csv',j]
    box={}
    for j,s in enumerate(csvrows(N/'screen_changes.csv'),2):
        p=pid(s);l=s['locale']
        if not s['issue']:continue
        rid=f'G{j:02d}'
        box[p,l]=rid
        pinfo[rid]=[p,l,'anchor','reject_GT','screen_changes.csv',j]
    assert len(box)==len(BOX)
    sid='X005'
    pinfo[sid]=[keys(next(k for k,r in u.items()if r['index']==5))[0],
        '*',Q,'incomparable_neighbor','source_checks.csv','5 (item index)']
    for j,s in enumerate(csvrows(OUT/'choice_identity.csv'),2):
        pinfo['P%02d'%j]=[pid(s),s['locale'],s['canonical'],'permute_sensitivity','choice_identity.csv',j]
    choices=defaultdict(list)
    for t,(p,l,*_)in pinfo.items():
        if t.startswith('P'):choices[p,l].append(t)
    affected=defaultdict(list)
    def note(t,k,s,a,chg,elig1,elig2,mode,batch=None):
        affected[t,s,a,mode].append((k,bool(chg),int(elig1),int(elig2),batch))
    ledger={}
    allhits={}
    keys_extra=[]
    eligible=set()
    for v in objs(out/'audit.jsonl'):
        k=v['pair_id'];r=u[k];p,q,g=keys(k)
        hit=[raw[p,l]for l in dict.fromkeys([q,g])if (p,l)in raw]
        if r['index']==5 and not r['keep']:hit.append(sid)
        assert r['keep'] or any(pinfo[j][3] in ('quarantine','incomparable_neighbor') for j in hit)
        assert not(r['keep']and r['gold1']!=r['gold2']) or any(pinfo[j][3]=='answer_only' for j in hit)
        if r['eligible1']:eligible.add(k)
        for h in hit:
            for study in (['source']+(['rel']if r['eligible1']else[])+
                    (['expa','stem']if r['split']=='dev'else['OT','factorial']if r['split']=='follow'else[])):
                note(h,k,study,'all',False,scope(study,r,'1'),scope(study,r,'2'),pinfo[h][3])
        extras=sorted(set(choices[p,q]+choices[p,g])) if v.get('optional_identity')else[]
        core=list(map(namep,v['patch_lines']))
        if core or hit or extras:
            keys_extra.append([k,core,hit,extras,r['keep'],r['gold1'],r['gold2']])
            allhits[k]=hit+extras
        ledger[k]=core
    rowsz(folder/'source.jsonl.gz',keys_extra)
    assert set(u)==ledger.keys()
    for v in gzread(D/'ground_inputs.csv.gz'):
        k=v['pair_id'];p,q,g=keys(k)
        if (p,g)in box:
            assert v['status']=='rejected_box'
            note(box[p,g],k,'linked','all',False,True,False,'drop_joint')
        for h in ledger[k]:
            note(h,k,'anchor','all',False,True,v['status']=='paired_keep','marked_anchor_unchanged')
    for s in csvrows(OUT/'choice_repair.csv'):
        for t in allhits[s['pair_id']]:
            if t.startswith('P'):note(t,s['pair_id'],'rel','R/C/F',s['changes']=='True',False,False,'sensitivity_only')
    for k,a,b,c,old,new,ok in objs(PROOF/'protocol_mix.jsonl.gz'):
        if b==c:continue
        for t in ledger[k]:
            f=pinfo[t][2]
            if (a=='R_stem')!=(f==Q):continue
            note(t,k,'mix',a,True,u[k]['split']=='dev',ok and u[k]['split']=='dev','MCQ_only')
    references={(k,t,a):(b,c) for k,t,a,b,c in objs(root/'aliases.jsonl')}
    requests=list(objs(root/'requests.jsonl'))
    if partial:
        ix={k:(b,b if c is None else c) for k,(b,c)in references.items()}
        groups=arrange(requests,ix)
    else:groups=list(objs(root/'screens.jsonl'))
    rowloc={j:t['n']for t in groups for j in t['slots']}
    assert len(rowloc)==len(requests) and len(groups)==2191
    rowsz(folder/'panel_slots.jsonl.gz',([t['n'],t['sha'],t['digest'],t['slots']]for t in groups))
    bmap=bridge(folder,partial)
    changed_rows=[];cases=[];focus=set()
    jobs={r['key']for r in objs(JOBS)}
    def touches(key,t,arm,before,after):
        p,q,g=keys(key);r=u[key]
        diff=[] if after is None else [f for f in F if before[f]!=after[f]]
        use=[]
        for h in ledger[key]:
            _,l,f,*_=pinfo[h]
            ref=arm
            if t=='factorial':ref='O' if arm=='O'else arm[int(f!=Q)]
            if ref=='R_stem':ref='R' if f==Q else 'O'
            if ref=='R_opts':ref='R' if f!=Q else 'O'
            if ref in ('R','C') and f in diff:use.append(h)
            if ref=='T' and q==l and (key in jobs or f in diff):use.append(h)
        # T generation is joint across a whole array; the lexical effect can reach
        # an unmodified field or option through changes in another position.
        if (diff or after is None)and not use:
            hit=any(a=='T' for a in arm) and key in jobs
            assert hit,(key,t,arm,diff,ledger[key])
            use=[h for h in ledger[key]if pinfo[h][1]==q]
        if diff or after is None:assert use
        return use,diff
    for (k,t,a),(b,c) in references.items():
        r=u[k];oldok=scope(t,r,'1');newok=scope(t,r,'2')
        if b==c and not ledger[k] and k not in allhits:continue
        before=source_fields(r['v1'],a,t);after=source_fields(r['v2'],a,t)
        assert (b==c)==(before==after)
        use,diff=touches(k,t,a,before,after)
        group=rowloc[c] if c is not None else None
        for h in use:
            note(h,k,t,a,b!=c and c is not None,oldok,newok,'no_translation' if c is None else
                        'translation_input' if a=='T' else 'rebuild',group)
        if b!=c or (use and a=='T')or r['keep']and r['gold1']!=r['gold2']:
            focus.add((k,t,a))
            changed_rows.append([k,t,a,use,diff,b,c,rowloc[b],group,int(oldok),int(newok)])
            if c is not None and b!=c:
                cases.append([k,t,a,requests[b][0],requests[c][0],diff,[after[f] for f in diff]])
        elif not r['keep'] and oldok:focus.add((k,t,a))
    for k,which,b,c in objs(root/'retry.jsonl'):
        r=u[k]
        if c==b:continue
        use=[h for h in ledger[k] if pinfo[h][1]==keys(k)[1]]
        assert use,(k,which,b,c)
        for h in use:note(h,k,'retry','T_retry',c is not None,which=='main'and r['primary1'],
                         which=='main'and r['primary2'],'singleton_policy',rowloc[c] if c is not None else None)
        changed_rows.append([k,'retry','T_retry',use,[],b,c,rowloc[b],rowloc.get(c),int(which=='main' and r['primary1']),int(which=='main' and r['primary2'])])
    rowsz(folder/'changed.jsonl.gz',changed_rows)
    rowsz(folder/'field_values.jsonl.gz',cases)
    fact=[]
    for k,r in sorted(u.items()):
        if r['split']!='follow' or not (r['primary1']or r['primary2']):continue
        prev=cross(r['v1']);nxt=cross(r['v2'])
        for a in FIVE:
            old,new=prev[a],nxt[a]
            use,diff=touches(k,'factorial',a,old,new)
            if new==old and not use:continue
            found=bmap.get((k,a))
            if not found:assert new is None
            for h in use:
                note(h,k,'factorial',a,bool(diff),r['primary1'],r['primary2'],
                     'no_translation'if not new else 'alias_checked',f'{found[0]}/{found[-1]}'if found else '')
            fact.append([k,a,use,diff,sha(join(old)),sha(join(new))if new else '',found])
    rowsz(folder/'factorial_changes.jsonl.gz',fact)
    for k in eligible:
        for h in ledger[k]:
            note(h,k,'proxy','all',False,True,u[k]['eligible2'],'rescore_frozen_predictions')
    other=supplements(folder,u,ledger,pinfo,allhits,note)
    records=[]
    for (i,study,a,mode),hits in sorted(affected.items()):
        p,l,f,tag,origin,number=pinfo[i]
        keys_c=sorted(k for k,*_ in hits)
        assert len(keys_c)==len(set(keys_c))
        categories=Counter(u[k]['category']for k in keys_c)
        models='shared'if study in ('mix','proxy')else 'all original+auto' if study=='source' else PAIR if study in ('anchor','factorial','linked') else PANEL
        models=other.get(study,models)
        records.append(dict(patch=i,origin=origin,record=number,parallel_id=p,locale=l,field=f,reason=tag,
               study=study,models=models,arm=a,action=mode,exposed=len(hits),seed100=categories['seed100'],
               extra212=categories['extra212'],outside=categories['outside'],v1=sum(x[2] for x in hits),v2=sum(x[3]for x in hits),
               actual_text_change=sum(x[1]for x in hits),actual_kept=sum(x[1]*x[3]for x in hits),
               rescore=sum(u[k]['gold1']!=u[k]['gold2'] and post for k,_,_,post,_ in hits),
               excluded=sum(pre and not post for _,_,pre,post,_ in hits),
               screen_or_pass_groups=pack(sorted({x[-1]for x in hits if x[-1]is not None})),
               keyset=identify(keys_c),paper=STUDY[study]))
    assert set(pinfo)=={r['patch'] for r in records},set(pinfo)-{r['patch'] for r in records}
    writecsv(out/'impact.csv',records)
    hits=Counter((t,a)for k,t,a,u0,d,b,c,*_ in changed_rows if b!=c and c is not None)
    print(now(),len(records),len(pinfo),len(focus),hits,flush=True)
    roster=link_archive(folder,focus,references)
    save(folder/'index.json',dict(version=lock(),partial=partial,records=len(records),links=len(changed_rows),
       assignments=filehash(out/'impact.csv'),keys=filehash(folder/'source.jsonl.gz'),models=roster))
if __name__=='__main__':main('--partial'in sys.argv)
