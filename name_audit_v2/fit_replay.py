"""Portable snapshots for refitting a single GLMM/GEE without remote archives or model weights.
Export only design variables, anonymized benchmark IDs, and binary outcomes. Never impute missing responses.
"""
from pathlib import Path
from collections import Counter,defaultdict
import argparse, gzip, csv, io, hashlib, json, os, sys, subprocess, tempfile, shutil, re, math
N=Path(__file__).resolve().parent
ROOT=N.parent
D=N/'reviewed/tables'
P=N/'reviewed/predictions'
B=N/'reviewed/resume/fits'
J=B/'index.json'
W=N/'work/v24'
GRID=W/'diagnosis'
C=W/'control_fits'
F=ROOT/'followup_rel_4lang'
SOURCES=dict(rel=F/'analysis/fit_glmm.R',stem=F/'analysis/rstem_ropts/glmm_rstem.R',
              expa=F/'artifacts/new_models_expA_20261115/translation/analysis/glmm_expA.R')
def sha(f):
    with f.open('rb')as s:return hashlib.file_digest(s,'sha256').hexdigest()
def js(f):return json.loads(f.read_bytes())
def split(p):return list(csv.DictReader(io.StringIO(p.decode('utf-8'),newline='')))
def tg(s):
    return hashlib.sha256(s).hexdigest()
def seal(dest,content):
    if dest.exists():assert dest.read_bytes()==content,dest
    else:
        tmp=dest.with_suffix('.part')
        tmp.write_bytes(content)
        tmp.replace(dest)
def publish():
    assert shutil.disk_usage(N).free>4*2**30
    B.mkdir(exist_ok=True,parents=True)
    a=js(GRID/'contract.json')
    assert sha(GRID/'frames.json')==a['config']['frames']
    assert a['config']['script']==sha(N/'diagnostic_models.R')
    assert a['config']['helper']==sha(ROOT/'01_code/analysis/glmm_utils.R')
    grid=js(GRID/'frames.json')
    for m,rec in grid.items():
        raw=(GRID/(m+'.csv.gz')).read_bytes()
        assert tg(raw)==rec['frame']
        seal(B/(m+'.csv.gz'),raw)
    frames=[]
    for path in sorted((C/'fits').glob('*/*/ok.json')):
        t=js(path)['task']
        tag=t['study']+'_'+t['tag']
        assert t['source']==sha(SOURCES[t['study']])
        doc=(C/t['v']/(tag+'.csv')).read_bytes()
        assert tg(doc)==t['input']
        dest=B/(tg(doc)+'.gz')
        if dest.exists():assert gzip.decompress(dest.read_bytes())==doc
        else:seal(dest,gzip.compress(doc,compresslevel=6,mtime=0))
        frames.append(t)
    temp=J.with_suffix('.tmp')
    temp.write_text(json.dumps(dict(grid=grid,setup=a,controls=frames),ensure_ascii=False,indent=2)+'\n')
    temp.replace(J)

def griddoc(m,ref,inclusion):
    p=B/(m+'.csv.gz')
    assert sha(p)==ref['frame']
    counts=Counter()
    seen=set()
    rel=set()
    k=changed=0
    with gzip.open(p,'rt',newline='') as stream:
        for r in csv.DictReader(stream):
            pid=r['parallel_id'];q=r['question_language'];g=r['gui_language']
            key=pid+'::'+q+'::'+g
            assert q in LANG and g in LANG and int(r['matched'])==int(q==g)
            assert key not in seen and pid.split('::',1)[0]==r['dimension']
            seen.add(key);counts[pid]+=1
            assert all(r[x]in ('0','1')for x in ('y','v2','pending','keep'))
            keep=bool(int(r['keep']))
            k+=keep;changed+=(keep and r['y']!=r['v2'])
            if r['dimension']=='rel':
                a=inclusion[key]
                assert (keep,int(r['pending']),r['text_dependency'])==(a['keep'],a['pending'],a['dep'])
                if a['gold1']==a['gold2']:assert r['y']==r['v2']
                else:assert int(r['y'])+int(r['v2'])<=1
                rel.add(key)
            else:
                assert r['y']==r['v2'] and keep and r['pending']=='0' and r['text_dependency']=='other'
    assert rel==inclusion.keys() and len(seen)==ref['n']==79020 and len(counts)==2195 and set(counts.values())=={36}
    assert k==ref['kept']==77578 and changed==ref['changed']
LANG={'en','ru','th','zh','fr','ja'}
def detailed(t):
    digest=t['input']
    assert re.fullmatch('[0-9a-f]{64}',digest)
    body=gzip.decompress((B/(digest+'.gz')).read_bytes())
    assert tg(body)==digest
    return body
def check(available=False):
    index=js(J)
    models=index['grid']
    assert len(models)==8 and 'internvl35_8b'not in models
    with gzip.open(P/'inclusion.jsonl.gz','rt',encoding='utf-8')as f:
        data={r['id']:r for r in map(json.loads,f)}
    assert len(data)==13176
    for m,path in models.items():griddoc(m,path,data)
    frames=index['controls']
    refs={}
    for r in split((D/'control_glmm.csv').read_bytes()):
        item=(r['version'],r['experiment'],r['archive'])
        assert refs.setdefault(item,r['input_sha'])==r['input_sha']
    if not available:assert len(frames)==50
    assert len(frames)==len(refs)
    for t in frames:
        v,a,m=t['v'],t['study'],t['tag']
        assert refs.pop((v,a,m))==t['input']
        rows=split(detailed(t))
        keys=defaultdict(set)
        phases={'rel':set('ORCF'),'expa':set('OTR'),'stem':{'O','R_stem','R_opts','R'}}[a]
        for r in rows:
            k=r.get('pair',r.get('pair_id'))
            assert k in data and k.rsplit('::',2)[1:]==[r['query_language'],r['gui_language']]
            assert r['query_language']!=r['gui_language'] and set(k.rsplit('::',2)[1:])<={'en','zh','th','ru'}
            assert r.get('correct',r.get('generation_correct'))in ('0','1')
            if a=='rel':assert r['text_dependency']==data[k]['dep']
            if a=='stem':assert r['scoring_correct']in ('0','1')
            x=data[k]
            one=x['eligible1']if a=='rel'else x['primary1']if a=='expa'else True
            two=x['eligible2']if a=='rel'else x['primary2']if a=='expa'else x['keep']
            assert (one if v in ('historical','paired_v1')else two if v=='v2'else one and two)
            assert r['condition']not in keys[k]
            keys[k].add(r['condition'])
        assert len(keys)==t['pairs'] and all(z==phases for z in keys.values())
    assert not refs
    table=split((D/'glmm.csv').read_bytes())
    units=defaultdict(set)
    for r in table:
        key=r['model'],r['sample'],r['analysis']
        assert key[0]in models and r['contrast']not in units[key]
        units[key].add(r['contrast'])
        assert all(math.isfinite(float(r[x]))for x in ('estimate','lo','hi'))
        assert float(r['lo'])<=float(r['hi'])
    if not available:assert len(units)==94 and len(table)==306
    print('Checked',len(models),'diagnostic grids,',len(units),'diagnostic fits and',len(frames),'controlled fits')
def refit(cmd,args):
    assert len(args)==3
    model,sample,job=args
    index=js(J)
    isgrid=job in ('GEE','REL','RQ1','RQ2')
    W0=N/'work'
    W0.mkdir(exist_ok=True)
    assert shutil.disk_usage(W0).free>2*2**30
    with tempfile.TemporaryDirectory(dir=W0,prefix='refit_one.')as t:
        temp=Path(t)
        env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
                 READR_NUM_THREADS='1',R_DATATABLE_NUM_THREADS='1',TMPDIR=t,MC_CORES='1',TZ='Asia/Seoul')
        if isgrid:
            label={'GEE':'new_GEE','REL':'REL_GLMM'}.get(job,job)
            saved=[r for r in split((D/'glmm.csv').read_bytes())if (r['model'],r['sample'],r['analysis'])==(model,sample,label)]
            assert saved
            src=N/'diagnostic_models.R';cfg=index['setup']['config']
            assert sha(src)==cfg['script']and sha(ROOT/'01_code/analysis/glmm_utils.R')==cfg['helper']
            f=B/(model+'.csv.gz')
            assert sha(f)==index['grid'][model]['frame']
            shutil.copyfile(f,temp/f.name);(temp/'tables').mkdir()
            call=[cmd,'--vanilla',src,temp,model,sample,job]
        else:
            rec,=[r for r in index['controls']if (r['tag'],r['v'],r['study'])==(model,sample,job)]
            src=SOURCES[job]
            assert sha(src)==rec['source']
            raw=temp/'source.csv';raw.write_bytes(detailed(rec))
            out=temp/'fit';out.mkdir()
            call=[cmd,'--vanilla',src,raw,out]
            if job=='rel':
                s=src.read_text()
                assert s.count('34336L')==1 and s.count('17168L')==1
                call[2]=temp/'single.R'
                length=str(4*rec['pairs'])+'L'
                call[2].write_text(s.replace('34336L',length).replace('17168L',length))
                call.append(model)
        subprocess.run(call,check=True,env=env,cwd=ROOT)
        if isgrid:
            actual=split((temp/'tables'/('.'.join([*args,'csv']))).read_bytes())
            ref={r['contrast']:r for r in saved}
            for r in actual:
                s=ref.pop(r['contrast'])
                assert [r[x]for x in ('n','items')]==[s[x]for x in ('n','items')]
                assert all(abs(float(r[x])-float(s[x]))<.003 for x in ('estimate','lo','hi'))
            assert not ref
        else:
            saved=[r for r in split((D/'control_glmm.csv').read_bytes())if
                (r['archive'],r['version'],r['experiment'])==(model,sample,job)]
            ref={r['name']:r for r in saved if r['method']=='Wald'}
            f={'expa':'glmm_contrasts.csv','stem':'glmm_terms_correct.csv','rel':model+'_contrasts.csv'}[job]
            for r in split((out/f).read_bytes()):
                name=r['term'] if job!='rel'else r['dependency']+'_'+r['contrast']
                est=r['log_or']if job!='rel'else r['log_odds']
                assert abs(float(est)-float(ref.pop(name)['logOR']))<.0005
            assert not ref
        print('Reproduced',model,sample,job)
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--pack',action='store_true')
    a.add_argument('--available',action='store_true')
    a.add_argument('--refit',nargs=3,metavar=('MODEL','SAMPLE','JOB'))
    a.add_argument('--rscript',default='Rscript')
    ns=a.parse_args()
    assert __debug__
    if ns.pack:publish()
    if ns.refit:refit(ns.rscript,ns.refit)
    else:check(ns.available)
