from base import *
import sys
frozen=['PROTOCOL_KO.md','patches.jsonl','source_decisions.csv','gold_overlay.csv','source_index.json','correct.py','decisions.py','KIT.sha256','wrappers.py','ADDENDUM_KO.md']
def lock(create=False):
    path=N/'review_v2_1.lock.json'
    hashes={p:filehash(N/p) for p in frozen}
    hashes.update({p:filehash(X/p) for p in ['map1','sources.jsonl','keys.jsonl','mappings_v2.jsonl','translator_jobs.jsonl']})
    if create and not path.exists():
        save(path,dict(time=now(),dev=DEV,arc=ARC,dist=DIST,inputs=hashes))
    assert read(path)['inputs']==hashes
    return filehash(path)
if __name__=='__main__':print(now(),lock('--init' in sys.argv))
