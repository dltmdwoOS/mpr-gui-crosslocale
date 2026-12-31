"""Construct independent 6x6 response frames for the language-adjusted analysis.

A changed localized QA is never used to fit an original-query concordance model.
A diagnostic view applies the common source-quality policy to the whole REL family.
"""
from autos24 import *
from revise import INDEX
GL=Y/'diagnosis'
def prepare():
    GL.mkdir(parents=True,exist_ok=True)
    u=meta(True)
    labels={pid(x):x['text_dependency']for x in csvrows(REP/'diagnosis/annotations.csv')}
    assert len(labels)==366 and Counter(labels.values())=={'dependent':302,'independent':64}
    src={x['model']:x['derived']for x in csvrows(E/'A3_B3_runs.csv')if x['arm']=='O'and x['derived']}
    assert len(src)==8 and MODELS[2] not in src
    outputs={}
    for m,path in src.items():
        decomp=gzip.decompress(archive(path,DIST if path.startswith('data/')else ARC))
        content=csv.DictReader(io.StringIO(decomp.decode('utf-8-sig')))
        rel=pred(m,'O')
        frame=[]
        for r in content:
            p,q,g,d=(r[k]for k in ['parallel_id','question_language','gui_language','dimension'])
            k='::'.join([p,q,g])
            y=int(r['generation_correct'])
            assert y in [0,1] and p.startswith(d+'::')
            vst=y;include=True;pending=False;group='other'
            if d=='rel':
                a=u[k];v=rel[k]
                assert labels[p]==a['dep']and v[0]==a['gold1'] and int(v[2])==y
                vst=int(v[1]==a['gold2'])
                include=a['keep'];pending=a['pending'];group=a['dep']
            frame.append(dict(parallel_id=p,question_language=q,gui_language=g,dimension=d,
                           matched=int(q==g),text_dependency=group,y=y,v2=vst,keep=int(include),pending=int(pending)))
        assert len(frame)==79020 and len({(pid(r),r['question_language'],r['gui_language']) for r in frame})==79020
        pp=GL/(m+'.csv.gz')
        gzrows(pp,sorted(frame,key=lambda r:(pid(r),r['question_language'],r['gui_language'])))
        outputs[m]=dict(source=path,source_sha=sha(decomp),frame=filehash(pp),n=len(frame),kept=sum(r['keep']for r in frame),
                        changed=sum(r['keep']*(r['v2']!=r['y'])for r in frame))
        print(now(),m,outputs[m]['kept'],outputs[m]['changed'],flush=True)
    save(GL/'frames.json',outputs)
def summarize():
    paths=sorted((GL/'tables').glob('*.csv'))
    old={(r['model'],r['effect']):r for r in csvrows(E/'A3_fits.csv')}
    full=[]
    for q in paths:
        t=list(csvrows(q))
        for r in t:
            analysis=r['analysis']
            key=(r['model'],r['contrast'])
            r['prior_pp']=r['refit_minus_prior_pp']=''
            if key in old and r['sample']=='v1' and analysis in ('REL_GLMM','RQ1','RQ2') and (analysis!='RQ2'or key[1]=='REL'):
                r['prior_pp']=old[key]['pp']
                r['refit_minus_prior_pp']=pa.r7(float(r['estimate'])-float(r['prior_pp']))
            full.append(r)
    assert full
    writecsv(D/'glmm.csv',full)
    print('fits',len(paths),'cells',len(full))
    print(Counter((r['analysis'],r['sample'])for r in full))
    print('v1 max refit drift pp',max([abs(r['refit_minus_prior_pp'])for r in full if r['prior_pp']]or[0]))
if __name__=='__main__':
    (summarize if '--summary'in sys.argv else prepare)()
