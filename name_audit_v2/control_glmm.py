"""Small, per-study robustness fits. Never pool an old solver with a new one."""
from legacy_frames import *
from diagnosis_run import R
import time,fcntl,sys,platform
root=PRE/'fits'
VERSIONS=('historical','paired_v1','common_v1','common_v2','v2')
def script(t):
    return {'rel':M.parent/'analysis/fit_glmm.R','stem':M.parent/'analysis/rstem_ropts/glmm_rstem.R',
             'expa':FOLD/'translation/analysis/glmm_expA.R'}[t]
def check(t,tag,p):
    rows=list(csvrows(p))
    k='pair_id' if t=='rel'else 'pair'
    y='generation_correct' if t=='rel'else 'correct'
    cells=defaultdict(set)
    for x in rows:
        assert x[y] in ('0','1') and suff(x[k]) and x['query_language']!=x['gui_language']
        assert keys(x[k])[1:]==(x['query_language'],x['gui_language']) or list(keys(x[k])[1:])==[x['query_language'],x['gui_language']]
        a=x['condition']
        if t=='rel':
            assert x['model']==tag and x['text_dependency']in ('dependent','independent')
            assert int(x['reference_alignment'])==(a in 'RF') and int(x['context_localization'])==(a in 'CF')
        if t=='stem':assert int(x['stem_gui'])==(a in ('R_stem','R'))and int(x['opts_gui'])==(a in ('R_opts','R'))
        assert a not in cells[x[k]]
        cells[x[k]].add(a)
    assert cells and all(arms==set(ARMS[t])for arms in cells.values())
    return len(cells)
def fit(v,t,tag,d,st):
    inp=PRE/v/f'{t}_{tag}.csv'
    s=script(t)
    count=check(t,tag,inp)
    task=dict(v=v,study=t,tag=tag,pairs=count,source=filehash(s),input=filehash(inp),R=filehash(R),R_lib=st)
    d.mkdir(exist_ok=True,parents=True)
    ok=d/'ok.json'
    if ok.exists():
        complete=read(ok)
        assert complete['task']==task and all(filehash(d/p)==dig for p,dig in complete['out'].items())
        return
    save(d/'run.json',task)
    old=s.read_text()
    cmd=[str(R),'--vanilla',str(s),str(inp),str(d)]
    if t=='rel':
        # One model at a time, change only the two input size guards.
        assert old.count('34336L')==1 and old.count('17168L')==1
        new=old.replace('34336L',str(count*4)+'L').replace('17168L',str(count*4)+'L')
        (d/'single.R').write_text(new)
        cmd[2]=str(d/'single.R')
        cmd.append(tag)
        required=[tag+'_diagnostics.csv',tag+'_contrasts.csv']
    elif t=='stem':required=['glmm_diagnostics_correct.txt','glmm_terms_correct.csv','glmm_lrt_correct.csv']
    else:required=['glmm_contrasts.csv']
    with (d/'fit.log').open('w') as f:
        start=time.monotonic()
        print(now(),'control GLMM',v,t,tag,count,flush=True)
        try:subprocess.run(cmd,check=True,stdout=f,stderr=subprocess.STDOUT)
        except subprocess.CalledProcessError:
            print((d/'fit.log').read_text()[-700:],flush=True)
            raise
    duration=time.monotonic()-start
    assert all((d/p).stat().st_size>30 for p in required)
    save(ok,dict(task=task,elapsed_s=duration,out={p:filehash(d/p)for p in required}))
def metrics(t,tag,d):
    if t=='rel':
        diag,=csvrows(d/(tag+'_diagnostics.csv'))
        for a in csvrows(d/(tag+'_contrasts.csv')):
            yield dict(name=a['dependency']+'_'+a['contrast'],logOR=a['log_odds'],OR=a['odds_ratio'],lo=a['or_ci_low'],
                 hi=a['or_ci_high'],p=a['p_value_wald'],method='Wald',singular=diag['singular'],
                 specification='item + pair random intercepts',warning=diag['convergence_message'])
    if t=='stem':
        desc=(d/'glmm_diagnostics_correct.txt').read_text()
        spec,=[v.split(': ',1)[1] for v in desc.splitlines() if v.startswith('random effects:')]
        assert 'convergence messages:' in desc
        status=dict(singular='TRUE'if 'singular: TRUE'in desc else 'FALSE',specification=spec,
                    warning=' '.join(desc.split('convergence messages:',1)[1].split()))
        for a in csvrows(d/'glmm_terms_correct.csv'):
            yield dict(name=a['term'],logOR=a['log_or'],OR=a['or'],lo=a['or_lo'],hi=a['or_hi'],p=a['wald_p'],
                method='Wald',**status)
        for a in csvrows(d/'glmm_lrt_correct.csv'):
            yield dict(name=a['test'],p=a['p'],method='LRT',chi=a['chisq'],**status)
    if t=='expa':
        for a in csvrows(d/'glmm_contrasts.csv'):
            yield dict(name=a['term'],logOR=a['log_or'],OR=a['or'],lo=a['lo'],hi=a['hi'],p=a['p'],method='Wald',
                singular=a['singular'],specification=a['spec'],warning='')
def report():
    rows=[]
    for d in sorted(root.glob('*/*/ok.json')):
        cfg=read(d)['task'];v,t,tag=cfg['v'],cfg['study'],cfg['tag']
        ref={}
        if v=='historical' and t in ('rel','stem'):
            comparison=GRID/'glmm'if t=='rel'else GRID/'rstem_ropts_20261110'/tag/'analysis_out/glmm'
            ref={y['name']:y for y in metrics(t,tag,comparison)}
        for q in metrics(t,tag,d.parent):
            field='chi'if q['method']=='LRT'else 'logOR'
            drift=abs(float(q[field])-float(ref[q['name']][field]))if ref else ''
            rows.append(dict(version=v,experiment=t,archive=tag,n_pairs=cfg['pairs'],input_sha=cfg['input'],**q,old_abs_delta=drift,
                             full_fit_flag='review' if q['warning'] or q['singular']=='TRUE' else 'ok'))
    if not rows:return
    writecsv(D/'control_glmm.csv',rows,keys=list(dict.fromkeys(k for r in rows for k in r)))
    print(now(),'rows',len(rows),'largest old log-odds drift',max([r['old_abs_delta'] for r in rows if r['old_abs_delta']!=''and r['method']=='Wald']or[0]),flush=True)
def run(versions):
    root.mkdir(exist_ok=True,parents=True)
    lock=(root/'refit.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    st=subprocess.check_output([str(R),'--vanilla','-e','cat(R.version.string,as.character(packageVersion("lme4")))']).decode()
    path=Path(os.environ['RUN'])
    save(path/'run.json',dict(start=now(),cpu=1,versions=versions,R=st,source=filehash(Path(__file__))))
    tasks=[(v,t,tag)for v in versions for t,tag in actual_files()if (PRE/v/f'{t}_{tag}.csv').is_file()]
    assert tasks
    for i,(v,t,tag)in enumerate(tasks):
        save(path/'status.json',dict(time=now(),processed=i,total=len(tasks),stage=[v,t,tag]))
        fit(v,t,tag,root/v/(t+'_'+tag),st)
        report()
    save(path/'status.json',dict(time=now(),processed=len(tasks),total=len(tasks),status='complete'))
if __name__=='__main__':
    if '--report'in sys.argv:report()
    else:
        assert sys.argv[1:]and all(s in VERSIONS for s in sys.argv[1:])
        run(sys.argv[1:])
