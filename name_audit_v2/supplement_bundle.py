"""Pack a compact self-contained scoring witness. Each row retains actual letter predictions."""
from tables24 import *
from autos24 import REPORT,pred
from linked24 import short
from historical import MODELS

def run():
    def full():
        for m in MODELS:
            o,v=pred(m,'O'),pred(m,'V1')
            assert set(o)<=set(v) and len(v)==13176
            for k,b in sorted(v.items()):
                a=o.get(k)
                assert b[2]==(b[1]==b[0])
                if a:
                    assert a[2]==(a[1]==a[0]) and b[0]==a[0]
                yield [m,k,b[0], [a[1] or None,a[3] or None] if a else None,[b[1]or None,b[3]or None]]
    def phase():
        for m in ('qwen3_vl_8b','internvl35_4b'):
            for split in ['development','heldout']:
                src=jsonz(REPORT/(m+'_'+split+'.json.gz'))
                donors=list(objs(PROOF/(m+'_screen.jsonl.gz')))if split=='heldout'else None
                arms=src['arms']+(['same_family','other_family']if donors else [])
                yield [m,split,arms]
                for i,r in enumerate(src['rows']):
                    k='::'.join(r[:3])
                    if donors:assert donors[i][0]==k
                    yield [m,split,k,r[4],[x[:2]for x in r[5]+(donors[i][1:] if donors else [])]]
    def points():
        for k,v in sorted(short().items()):
            first=v['O']
            assert all(first['image_size']==b['image_size'] and first['gt_bbox']==b['gt_bbox'] for b in v.values())
            yield [k,first['image_size'],first['gt_bbox'],[v[a]['point_1000']for a in 'ORCF']]
    rowsz(PROOF/'automatic.jsonl.gz',full())
    rowsz(PROOF/'controls.jsonl.gz',phase())
    rowsz(PROOF/'points.jsonl.gz',points())
    s=jsonz(A/'decisions.json.gz')
    savejsonz(PROOF/'links.json.gz',{k:s[k]for k in ('ground','scope')})
    print(now(),len(s['ground']),len(s['scope']),'paired letters and coordinates packed')
if __name__=='__main__':run()
