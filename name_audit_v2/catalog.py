"""Accounting by real run and arm. These are overlapping populations, never summands.

'n_present' and 'n_checked' refer to the unit in 'kind'.  A planned GPU replay has no
checked answer until the matching answer file and the end-of-run checks are available.
Cohorts separate filters from missing predictions. The old 100, added 212 and outside
columns count keys in the present records, and their v1/v2 analytic intersections.
"""
from tables24 import *
from topup import FINAL
from historical import MODELS, history
from history_stats import suff,ARMS
from autos24 import pred,REP
from compile24 import universe,output
from panel_stats import rawfile
from bridge_stats import file as bridgefile
import sys
KNOWN='seed100 extra212 outside'.split()
class Catalogue:
    def __init__(self,partial):
        self.dest=Y/'partial' if partial else FINAL
        self.partial=partial
        self.u=universe(partial)
        self.rows=[]
        self.arm_index=set()
        self.new={}
        self.index=defaultdict(set)
        self.usable={}
        self.all=set(self.u)
        self.old={k for k in self.u if suff(k)}
        self.real={k for k,r in self.u.items() if r['v1']}
        self.keep={k for k,r in self.u.items() if r['keep']}
        self.mis={k for k,r in self.u.items() if not r['diagonal']}
        self.arm_keys={}
        for label in ('dev','follow'):
            self.index[label]={k for k,r in self.u.items() if r['split']==label}
        parts=Y/('partial_panel' if partial else 'panel')
        for k,t,a,b,c in objs(parts/'aliases.jsonl'):
            self.arm_keys.setdefault((t,a),{})[k]=[b,c]
        self.real_new=parts
        self.seeds=[{k for k,r in self.u.items()if r['category']==tag}for tag in KNOWN]
        self.lookup={k:(r['index'],k.rsplit('::',2)[1]+'-'+k.rsplit('::',2)[2])for k,r in self.u.items()}
        self.keyhash={}
        self.groups={}
    def stats(self,ids):
        if ids is None:return ['']*6
        count=len(ids)
        k=frozenset(ids)
        if k not in self.groups:
            sub=[self.lookup[i]for i in ids if i in self.lookup]
            self.groups[k]=[len(s&k)for s in self.seeds]+[count-len(sub),
                     len({a for a,b in sub}),len({b for a,b in sub})]
        return self.groups[k]
    def add(self,exp,run,m,split,arm,actual,*,pop=None,old=None,new=None,changed=None,
            kind='answer',status='verified',strategy='reuse_regrade',calls='',note='',ref='',checked=None,
            screens='REL linked',missing_reason='',nrf=0):
        idx=(exp,run,m,split,arm)
        assert idx not in self.arm_index,idx
        self.arm_index.add(idx)
        base=dict(experiment_id=exp,run_id=run,model=m,split=split,condition=arm,kind=kind,status=status)
        cur=actual if isinstance(actual,int)else len(actual)
        if isinstance(actual,int):ids=None
        else:
            ids=set(actual)
            assert len(ids)==cur,(idx,len(ids),cur)
        if pop is None:pop=cur
        if checked is None:checked=cur
        if cur<pop and not missing_reason:
            missing_reason={'pending':'awaiting the scheduled generation or refit',
                'not_in_run':'condition absent from this run contract',
                'not_run':'no experiment in this model and scope',
                'not_found':'record not located in available archives'}.get(status,'')
        assert 0<=checked<=cur<=pop and (cur==pop or missing_reason),idx
        base.update(population=pop,n_present=cur,n_checked=checked,missing=pop-cur,missing_reason=missing_reason)
        prev=None
        for prefix,vals in [('present',ids),('v1',old),('v2',new)]:
            if vals is not None and not isinstance(vals,int):
                vals=set(vals)
                if ids is not None:assert vals<=ids,idx
                c=len(vals)
                digest=frozenset(vals)
                if digest not in self.keyhash:self.keyhash[digest]=identify(vals)
                base[prefix+'_keys']=self.keyhash[digest]
            else:c=vals;base[prefix+'_keys']=''
            if prefix!='present':
                base[prefix+'_eligible']='' if c is None else c
                base[prefix+'_excluded']='' if c is None else cur-c
                if c is not None:assert 0<=c<=cur
            for k,z in zip(KNOWN+['other_task','rel_items','rel_directions'],self.stats(vals if not isinstance(vals,int)else None),strict=True):
                base[prefix+'_'+k]=z
            if prefix=='v1':prev=vals
        if isinstance(prev,set) and new is not None:
            base.update(common=len(prev&new),entered=len(new-prev),removed=len(prev-new))
        else:base.update(common='',entered='',removed='')
        if changed is not None:
            assert changed<=ids
            base.update(changed=len(changed),changed_eligible=len(changed&new) if new is not None else '')
        else:base.update(changed='',changed_eligible='')
        use=new if new is not None and not isinstance(new,int)else set()
        base.update(rekey=sum(k in self.u and self.u[k]['gold1']!=self.u[k]['gold2']for k in use) if use else '',
            pending_included=sum(k in self.u and self.u[k]['pending']for k in use) if use else '',
            physical=calls,not_rendered=nrf,action=strategy,screen=screens,human_new=0,
            evidence=ref,note=note)
        self.rows.append(base)
    def admissible(self,t,ids):
        u=self.u
        if t=='rel':return tuple({k for k in ids if u[k][tag]}for tag in ('eligible1','eligible2'))
        if t in ('expa','follow','retry'):return tuple({k for k in ids if u[k][tag]}for tag in ('primary1','primary2'))
        return ids,{k for k in ids&self.keep if t!='OT' or u[k]['translation']!='failed_first_generation'}
    def grids(self):
        u=self.u
        masks=[('all_ORCF',self.real,13176),('mismatch_ORCF',self.real&self.mis,10980),
             ('all4',self.old,5856),('mismatch4',self.old&self.mis,4392),
             ('dev',self.index['dev'],4740),('follow',self.index['follow'],6200)]
        for tag,ids,pop in masks:
            orig,new=self.admissible(tag if tag=='follow'else 'expa'if tag=='dev'else 'rel',ids)
            self.add('input_grid','ARC','shared',tag,'all',ids,pop=pop,old=orig,new=new,
               kind='assembled_pair',strategy='regenerated',missing_reason='JA container slot'if len(ids)<pop else '',
               ref='audit.jsonl')
        for g in ('dependent','independent'):
            ids={k for k in self.real&self.mis if u[k]['dep']==g}
            old,new=self.admissible('rel',ids)
            self.add('input_grid','ARC','shared',g,'all',ids,old=old,new=new,kind='assembled_pair',strategy='regenerated',ref='audit.jsonl')
        self.add('grid6','DIST','shared','full','O+V1',79020,old=79020,new=77578,kind='assembled_pair',
           strategy='match_raw_QAS_image_slot_suffix',screens='all SHA, REL montage',ref='grid_identity.json')
        self.add('manual_slot_screen','source','shared','REL','5fields',2196,kind='locale',
           strategy='Codex+machine, hypotheses recorded before key audit',ref='items24.jsonl',screens='2196 SHA + montage')
        for m,d in read(Y/'diagnosis/frames.json').items():
            self.add('grid6','frozen_grid',m,'full','O',79020,old=d['n'],new=d['kept'],
                ref=d['source_sha'],screens='all SHA, REL linked',note='accuracy outcomes and GLMM frame, includes repeated solver variant')
        self.add('grid6','unrecovered',MODELS[2],'full','O',0,pop=79020,status='not_recovered',
            strategy='no imputation',ref='A3_B3_runs.csv',missing_reason='complete original grid; REL fragments separate')
        self.add('grid6','V1_B4',QW,'full','V1',79020,old=79020,new=77578,ref='capability.csv.gz')
        for m in MODELS:
            if m!=QW:self.add('grid6','V1',m,'full','V1',0,pop=79020,status='not_run',
                      kind='full_grid_run',strategy='REL-only below',ref='A3_B3_runs.csv')
            o=set(pred(m,'O'));a=set(pred(m,'V1'))
            assert a==self.all and o<=a
            for tag,ids in [('O',o),('V1',a)]:
                self.add('auto_REL','A3_B3_runs',m,'all6',tag,ids,pop=13176,old=o,new=o&self.keep,
                      status='partial'if len(ids)!=13176 else 'verified',missing_reason='old rows'if len(ids)!=13176 else '',
                      note='O intersection. Core V1 includes unchanged batch noise',ref='auto.csv.gz')
        mset=set.intersection(*(set(pred(m,'O'))for m in MODELS)) &self.mis
        for m in MODELS:
            self.add('routing','frozen_1229',m,'REL7_shared','gate',mset,old=mset,new=mset&self.keep,kind='projection',
                strategy='regrade_reuse_O_when_unchanged',ref='routing.csv.gz')
        self.add('routing','frozen_1229',QW,'full','gate',79020,old=79020,new=77578,kind='projection',
                 strategy='regrade_reuse_O_when_unchanged',ref='routing.csv.gz')
        for m in ('qwen','internvl'):
            for arm in ['contextual','gui_lexical']:
                self.add('summer_RQ4','summer_frozen',m,'mismatch',arm,0,pop=10980,status='aggregate_only',
                    missing_reason='per-key output and translated input missing',ref='summer_raw_missing.csv',
                    strategy='archived sums and source verified, no v2 solver labels')
            self.add('summer_RQ4','summer_frozen',m,'target','matched_vs_mismatch',2196,old=2196,new=2022,
                     kind='target_unit',ref='summer_endpoint.csv',strategy='regrade from grid, internal 2000 R resamples')
    def historical(self):
        for m in MODELS:
            source=read(X/'history'/m/'manifest.json')
            rows=defaultdict(set);physical=Counter()
            for rec,r in history(m):
                key=(rec['kind'],rec['seg'],r['arm'])
                ids=rows[key];assert r['id']not in ids
                ids.add(r['id'])
                physical[key]+=r['src_id']==r['input_id']
            for rec in source:
                t,seg=rec['kind'],rec['seg']
                tag={'rel':'grid','expa':'dev','stem':'dev','OT':'follow'}[t]
                counts=[physical[t,seg,a]for a in ARMS[t]]
                assert sum(counts)==rec['physical'],(m,t,seg,counts,rec['physical'])
                for a in ARMS[t]:
                    ids=rows[t,seg,a]
                    old,new=self.admissible(t,ids)
                    changed={k for k in ids for b,c in [self.arm_keys[t,a][k]] if c is not None and b!=c}
                    self.add('archive_'+t,rec['archive_sha'][:16],m,tag+'_'+seg,a,ids,
                      calls=physical[t,seg,a],old=old,new=new,changed=changed,ref=rec['archive'],
                      strategy='paired_panel_separate'if changed or a=='T'else 'regrade_and_panel',
                      nrf=sum(self.arm_keys[t,a][k][1]is None for k in ids),
                      note='v2 mask applies to new replay, old labels never substituted in panel')
            if m==MODELS[2]:
                for a in ARMS['rel']:
                    self.add('archive_rel','missing_4lang',m,'grid_old',a,0,pop=5856,status='not_recovered',
                             missing_reason='original four-language slots',strategy='aggregate separate',ref='MISSING_KO.md')
            ids={k for k in self.index['follow']if self.u[k]['primary1']and (m!=MODELS[2] or k not in self.old)}
            self.add('follow_R_T','stitched',m,'dependent','O+R|O+T',ids,pop=4174,old=ids,new={k for k in ids if self.u[k]['primary2']},
                status='partial'if len(ids)<4174 else 'verified',kind='posthoc_join',strategy='v1 cross_run, new panel separate',
                ref='cross_run.csv',missing_reason='4lang'if len(ids)<4174 else '')
            keys0={k for k in self.index['dev']if k not in self.old or m==MODELS[4]}
            old,new=self.admissible('retry',keys0)
            self.add('archive_retry','expA_retry',m,'dev','T_retry',keys0,old=old,new=new,
                strategy='paired_panel_separate',ref=m+'_retry.jsonl.gz',
                note='delta stored. Others have only FR or JA retry study')
        for r in csvrows(D/'early_history.csv'):
            m,t=r['model'],r['kind']
            p=dict(objs(PROOF/('early_'+m+'.jsonl.gz')))
            pop=5856 if t=='rel'else 1896
            for a in ARMS[t]:
                ids={k for k,v in p.items()if a in v}
                old,new=self.admissible(t,ids)
                self.add('initial_'+t,r['sha'][:16],m,'four',a,ids,pop=pop,old=old,new=new,
                    status='partial' if len(ids)!=pop else 'verified',
                    strategy='complete model replay only; no repair of stopped attempt',ref=r['path'],
                    changed={k for k in ids if len(set(self.arm_keys[t,a][k]))>1},note=r['physical']+' calls, all arms',
                    missing_reason='incomplete early run'if len(ids)!=pop else '')
        for a in ['O','T','R']:
            keys0={k for k,v in objs(PROOF/'early_expA_iv25.jsonl.gz')if a in v}
            old,new=self.admissible('expa',keys0)
            self.add('initial_expa','early_expA_iv25',MODELS[4],'four',a,keys0,old=old,new=new,
                     strategy='historical archive separate',ref='IV25_4lang_expa_drift.csv')
    def simple(self,e,s,m,group,arms,ids,ref,*,strategy='reuse_regrade',changed=None,kind='answer',note='',calls='',new=None):
        keep=self.keep&ids if new is None else new
        for a in arms:self.add(e,s,m,group,a,ids,old=ids,new=keep,changed=changed,kind=kind,
                          ref=ref,note=note,strategy=strategy,calls=calls)
    def other(self):
        ground={r['pair_id']:r for r in gzread(D/'ground_inputs.csv.gz')}
        ok={k for k,v in ground.items()if v['status']=='paired_keep'}
        assert len(ok)==1744 and ok<=self.keep
        self.simple('ground_orcf','four_main',QW,'main',list('ORCF'),set(ground),'linked.csv.gz',
            strategy='regrade_anchors',changed=set(),new=ok,kind='point')
        for m in (QW,IV):
            study='bridge_ground' if m==IV else 'phase_B_ground'
            self.simple('ground_link',study,m,'main',['O','R','V1','Inline'],set(ground),'ground_inputs.csv.gz',
                        strategy='regrade_anchors',changed=set(),new=ok,kind='point')
            self.simple('ground_link','paired_mcq',m,'main',['mcq_O','mcq_V1'],set(ground),'linked.csv.gz',new=ok)
            self.simple('auto_scope','phaseB+bridge_scope',m,'dev',['original','proposed','options_only','stem_options'],
                        self.index['dev'],'linked.csv.gz',note='same sampling frame as controls_auto, join not additive')
        for name,values in SUMMARY['pilot'].items():
            for a,g in values.items():
                if a=='proceed':continue
                self.add('pilot_protocol',name,IV,'pilot',a,g['n'],calls=g['n'],kind='point',strategy='format_only',ref='rel_bridge/summary.json')
        inventory=list(csvrows(D/'phaseB_batch_audit.csv'))
        for r in inventory:
            split={'development':'dev','heldout':'follow'}[r['split']]
            ids=self.index[split]
            assert int(r['n'])==len(ids)==int(r['raw_this_run'])+int(r['previous_batch'])
            self.simple('phaseB_'+split,r['ordered_batch_hash'][:16],r['model'],split,[r['arm']],ids,
                       'phaseB_batch_audit.csv',calls=r['raw_this_run'],note='physical here is newly logged rows in the archived run')
        for a in {r['arm']for r in inventory if r['model']==QW and r['split']=='development'}-{
                  r['arm']for r in inventory if r['model']==IV and r['split']=='development'}:
            partial=a in ('options_only','stem_options')
            self.add('phaseB_dev','not_in_phaseB',IV,'dev',a,0,pop=4740,status='not_in_run',
                     strategy='see auto_scope' if partial else 'not_run',ref='phaseB_batch_audit.csv')
        group=defaultdict(set)
        for e,m,k,arms,v in objs(PROOF/'early_editors.jsonl.gz'):
            assert len(arms)==len(v)
            for a in arms:group[e,m,a].add(k)
        docs=list(csvrows(D/'early_editor_contracts.csv'))
        idx={(v['experiment'],v['model']):v for v in docs}
        for (e,m,a),ids in group.items():
            b=idx.get((e,m))
            if b:assert int(b['per_arm'])==len(ids)
            self.simple(e,'legacy4' if not b else b['attempts'][:16],m,'four_main'if not b else e.split('_')[1],
                        [a],ids,'early_editor_contracts.csv' if b else 'early_editors.jsonl.gz',
                        note='O is a reused comparison; P1 uses changed inputs only')
        for r in docs:
            if int(r['per_arm']):continue
            for a in ('VS','VH'):
                self.add(r['experiment'],'no_archive',r['model'],'dev',a,0,pop=4740,status='not_found',
                         strategy='unconfirmed, no labeled inference assigned',ref='early_editor_contracts.csv')
        studies=defaultdict(set)
        for e,k,arms,vals in objs(PROOF/'designs.jsonl.gz'):
            assert len(arms)==len(vals)
            for a in arms:studies[e,a].add(k)
        for row in csvrows(D/'designs.csv'):
            e,a=row['experiment'],row['arm']
            ids=studies[e,a]; assert len(ids)==int(row['n'])
            changed={k for k in ids if self.u[k]['v1']['R'][Q]!=self.u[k]['v2']['R'][Q]} if a=='R_stem' else set()
            assert int(row['changed'])==len(changed)
            self.simple(e,row['queue'][:16],row['model'],'pilot', [a],ids,'designs.csv',strategy=row['stage'],changed=changed)
        keys_set={r[1]for r in objs(PROOF/'qgo_labels.jsonl.gz')}
        self.simple('qgo_pilot24','base','QGO-8B','pilot',['QGO'],keys_set,'early_studies.csv.gz')
        self.simple('thinking_pilot24','thinking','Qwen3-VL-8B-Thinking','pilot',['O','V1'],keys_set,'early_studies.csv.gz')
        for model,metric,arms,rows in objs(PROOF/'retired_precision.jsonl.gz'):
            if metric!='generated':continue
            self.simple('retired_translation_precision','retired',model,'pilot',arms,{k for k,_ in rows},'retired_v1.csv.gz',
                      strategy='supplement_only' if model!=QW else 'conditional on old 233')
        base={(x['experiment'],x['arm']):x for x in csvrows(D/'legacy_population.csv')}
        for e,a,case in objs(PROOF/'legacy_conditions.jsonl.gz'):
            row=base.pop((e,a))
            ids={v[0]for v in case}
            old=ids&self.index['dev']-{'rel::5/forest_9.jpg::zh::ru'}
            assert len(ids)==int(row['rows']) and len(old)==int(row['legacy_main']) and len(old&self.keep)==int(row['keep'])
            affected={k for k in ids if self.u[k]['v1']['R'][Q]!=self.u[k]['v2']['R'][Q]} if int(row['changed']) else set()
            # The original search oracle sees spans. Surface equality alone
            # does not prove an identical editor call for a changed boundary.
            if int(row['changed']):
                import old_search
                if not hasattr(self,'legacy_pairs'):self.legacy_pairs=old_search.inputs(self.u)[1]
                affected={k for k in ids if self.legacy_pairs[k][0]!=self.legacy_pairs[k][1]}
                assert len(affected)==int(row['changed'])
            self.add('legacy_search',e,row['model'],row['split'],a,ids,old=old,new=old&self.keep,changed=affected,
                 ref=row['source'],strategy='supplement_replay'if int(row['changed'])else 'reuse_regrade',
                 note='actual changed='+row['changed']+'; keep pilot separate; contracts in legacy_population.csv')
        assert not base
        for fn in ('ugif_check.csv','venus_check.csv'):
            for row in csvrows(D/fn):
                n=int(row['records'])
                self.add(row['experiment'],row['sha'][:16],row['model'],'external',row['condition'],n,old=n,new=n,
                     calls=row['requests'],strategy='independent inputs, verify own scorer',
                     screens='external image/box or XML',ref=fn,note='for ZoomClick the call unit is a crop; primary strict')
        from margin_review import m as marg
        jobs=read(marg.OUT/'plan.json')
        p=set(jobs['order'])-set(jobs['fillers'])
        for r in csvrows(D/'margin_changed_check.csv'):
            assert len(p)==int(r['logical'])
            self.simple('margin_changed',r['plan_sha'][:16],r['model'],'changed',[r['arm']],p,'margin_changed.csv.gz',
                   calls=r['executed'],note='two fillers kept for batching only; estimated union is separate')
        for r in csvrows(D/'ranking_proxy.csv'):
            if r['sample']!='v1':continue
            keys_set=self.index['dev']
            assert len(keys_set)==int(r['n'])
            self.simple('ranking','phaseC','shared','dev',[r['arm']],keys_set,'ranking_proxy.csv',
                        strategy='recalculate proxy, no new solver',kind='retrieval')
        old,new=self.admissible('rel',self.mis)
        self.add('retrieval','frozen_V1','shared','mismatch','LaBSE',self.mis,old=old,new=new,kind='retrieval',strategy='recompute proxy',ref='retrieval_summary.csv')
        fn=D/'point_pilot.csv'
        if fn.is_file():
            for r in csvrows(fn):
                self.add('ground_protocol',r['run'],r['model'],'pilot',r['arm'],int(r['n']),
                   kind='point',strategy='format_only',ref=fn.name, note='original protocol pilot')
    def replay(self):
        u=self.u
        for model in (IV,QW):
            ids={k for k in self.index['follow']if self.u[k]['primary1']}
            for a in ['O','RR','RT','TR','TT']:
                changes={k for k in ids if u[k]['v2']['T'] and self.five(k,a,'v1')!=self.five(k,a,'v2')}
                self.add('bridge_old','bridge_5',model,'follow',a,ids,old=ids,
                    new={k for k in ids if u[k]['primary2']},changed=changes,
                    ref='rel_bridge/summary.json',strategy='same slots and alias checks')
                for version in (23,24):
                    f=bridgefile(model,version)
                    if version==23:
                        mask={r['id']for r in objs(X/'final/pairs.jsonl.gz')if r['split']=='follow'and r['primary2']}
                    else:mask={k for k in self.index['follow'] if u[k]['primary2']}
                    assert mask<=ids or version==24
                    done=f.is_file()
                    self.add('bridge_corrected','audit'+str(version),model,'follow',a,mask if done else set(),pop=len(mask),
                             old=(mask&ids)if done else None,new=mask if done else None,kind='paired_replay',
                             status='verified'if done else 'pending',strategy='paired_controlled',ref=f.name)
        for m in MODELS:
            f=rawfile(m)
            done=f.is_file()
            condition='verified' if done else 'pending'
            box=self.real_new
            plan=read(box/m/'plan.json')
            n=plan['physical']
            self.add('panel_unique','paired_B200',m,'layers','all',n if done else 0,pop=n,kind='unique_input',
                  calls=n if done else '',strategy='new hardware, no RTX answer imported',status=condition,
                  ref=f.name,note='includes prompt validation strata. Original batch controls separately logged')
            for (t,a),v in self.arm_keys.items():
                ids={k for k,(_,c)in v.items()if c is not None}
                old,new=self.admissible(t,ids)
                ch={k for k in ids if v[k][0]!=v[k][1]}
                self.add('panel_'+t,'paired_B200',m,{'rel':'all','expa':'dev','OT':'follow','stem':'dev'}[t],a,
                         ids if done else set(),pop=len(ids),old=old if done else None,new=new if done else None,
                         kind='logical_new',changed=ch if done else None,status=condition,nrf=len(v)-len(ids),
                         strategy='replay both, inspect mixed and symmetric',ref=f.name)
            for t,ids in [('follow',self.index['follow']),('retry',self.index['dev'])]:
                old,new=self.admissible(t,ids)
                self.add('panel_'+t,'paired_B200',m,t,'OTR' if t=='follow'else'T_retry',ids if done else set(),
                    pop=len(ids),old=old if done else None,new=new if done else None,kind='derived_comparison',
                    status=condition,strategy='v2 masks include translation validity',ref=f.name)
    def appendix(self):
        from diagnosis_run import jobs as regression
        complete=Counter(keys(k)[0]for k in self.keep)
        gl={(r['model'],r['sample'],r['analysis']):int(r['n'])for r in csvrows(D/'glmm.csv')}
        for m,v,f in regression('all'):
            ids=self.all if v=='v1'else self.keep
            if v=='complete_grid':ids={k for k in ids if complete[keys(k)[0]]==36}
            if v=='no_pending':ids={k for k in ids if not self.u[k]['pending']}
            tag={'REL':'REL_GLMM','GEE':'new_GEE'}.get(f,f)
            grid=f in ('RQ1','RQ2')
            n=len(ids)+(65844 if grid else 0)
            done=(m,v,tag)in gl
            if done:assert n==gl[m,v,tag],(m,v,tag,n,gl[m,v,tag])
            self.add('fit_'+tag,'refit',m,v,'O', (n if grid else ids) if done else 0,
                pop=n,kind='refit_row',strategy='fixed_original_outcomes'if v in ('v1','common_v1')else 'reviewed_keys',
                ref='glmm.csv',status='verified'if done else 'pending')
        for folder,jobs_file,end_file,arm,model,key in [
               ('precision','jobs.csv','translation_check.csv','phase','gemma-3-12b-it BF16','key'),
               ('legacy1944','name_calls.csv','name_calls_final.csv','task','Qwen3-8B','id')]:
            root=OUT/folder
            jobs=list(csvrows(root/jobs_file));done=(root/end_file).exists()
            by=defaultdict(set)
            for r in jobs:
                subset=(r.get('cohort','710'),r.get('condition','T'),r[arm])
                assert r[key]not in by[subset]
                by[subset].add(r[key])
            for (group,a,stage),ids in by.items():
                self.add('calls_'+folder,stage,model,group,a,ids if done else 0,pop=len(ids),
                    kind='editor_request',strategy='before_after_diagnostic',ref=folder+'/'+jobs_file,
                    status='verified'if done else 'pending')
        def supplementary(tag,model,keys_by_arm,source):
            f=rawfile(tag)
            measured=f.exists()
            for (t,a),values in keys_by_arm.items():
                matched=set(values)
                prev=matched
                if t.startswith(('GUI_EXACT_','TS_screen')):
                    prev=matched & self.index['dev']-{'rel::5/forest_9.jpg::zh::ru'}
                if tag=='qwen25_vl_7b':
                    prev,reviewed=self.admissible('rel',matched)
                else:reviewed=prev&self.keep
                changes={k for k,v in values.items() if v[0]!=v[-1]}
                self.add('panel_'+t,tag,model,'supplement',a,matched if measured else 0,pop=len(matched),
                         old=prev if measured else None,new=reviewed if measured else None,
                         changed=changes if measured else None,kind='logical_new',strategy='paired_replay',
                         status='verified'if measured else 'pending',ref=source)
        extra=defaultdict(dict)
        for k,v in objs(PROOF/'slots4.jsonl.gz'):
            for j,a in enumerate('ORCF'):extra['initial4',a][k]=(v[0][j],v[1][j])
        supplementary('qwen25_vl_7b','qwen25_vl_7b',extra,'slots4.jsonl.gz')
        extra=defaultdict(dict)
        for k,v in objs(PROOF/'slots112.jsonl.gz'):
            for a,col in zip(['O','R_stem','F_stem','LaBSE','Gemma_D','Hybrid','LaBSE_no_margin'],v,strict=True):
                extra['stem112',a][k]=col
        supplementary('Qwen3_112',QW,extra,'slots112.jsonl.gz')
        for model in (QW,'qwen3_vl_4b'):
            f=PROOF/('slot_extra_'+model+'.jsonl.gz')
            if not f.is_file():continue
            extra=defaultdict(dict)
            for k,t,a,cols in objs(f):extra[t,a][k]=cols
            supplementary('extra_'+model,model,extra,f.name)
        for f in sorted(PROOF.glob('*_control.jsonl.gz')):
            m=f.name.removesuffix('_control.jsonl.gz')
            for check,n in Counter(row[2]for row in objs(f)).items():
                self.add('control_native','paired_B200',m,'native','adapter'if check else'history',n,
                   kind='validation',calls=n,strategy='exclude_from_endpoint',ref=f.name)
    def five(self,k,a,version):
        w=self.u[k][version]
        return w['O'] if a=='O' else {c:w[a[int(c!=Q)]][c]for c in F}
    def finalize(self):
        coverage=sorted(self.rows,key=lambda r:tuple(r[k]for k in ('experiment_id','run_id','model','split','condition')))
        for r in coverage:
            assert all(x not in str(r)for x in ('/home/','/root/','/Users/'))
            for p in ('v1','v2','present'):
                if r[p+'_seed100']!='':
                    n=r[p+'_eligible'] if p!='present' else r['n_present']
                    assert sum(r[p+'_'+k]for k in KNOWN+['other_task'])==n
        writecsv(self.dest/'coverage.csv',coverage)
        print(now(),len(coverage),Counter(r['status']for r in coverage))
def main():
    c=Catalogue('--partial'in sys.argv)
    c.grids();c.historical();c.other();c.replay();c.appendix();c.finalize()
if __name__=='__main__':main()
