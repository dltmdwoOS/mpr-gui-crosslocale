"""Package labels, normalized ground points, counts and contracts without screenshots or MCQ text."""
import gzip
import json
from pathlib import Path
from .models import WORK, PHASE, IV, QW, read, save, sha
from .queue import rows_for
from .prepare import FIVE, POINT, SCOPE


def compact(pred):
    return [pred['label'],pred['first']]


def export(out):
    from .analyze import results, qwen_ground, prior_scope, report, grounding_groups
    target=PHASE.parent/'rel_bridge'
    dev,ground,factorial=map(rows_for,('scope','ground','factorial'))
    scope={QW:prior_scope(dev), IV:results(IV,'scope',dev)}
    prev={r['id']:r for r in dev}
    interventions={m:results(m,'factorial',factorial) for m in [QW,IV]}
    position={QW:qwen_ground(ground)}
    if out['protocol']:
        position[IV]=results(IV,'ground',ground)
    ledger={'ground':[], 'scope':[], 'factorial':[],
            'ground_masks':{k:mask.tolist() for k,mask in grounding_groups(ground,dev).items()}}
    for j,r in enumerate(ground):
        scores={}
        for m,values in position.items():
            points=[values[j][a]['point_1000'] for a in POINT]
            mcq=[prev[r['id']]['prior'][m][a][0] for a in SCOPE[:2]]
            scores[m]=[points,mcq]
        ledger['ground'].append([r['id'],r['gold'],r['image_size'],r['gt_bbox'],scores])
    for j,r in enumerate(factorial):
        columns={m:[compact(values[j][a]) for a in FIVE] for m,values in interventions.items()}
        ledger['factorial'].append([r['id'],r['gold'],r['change'],columns])
    for j,r in enumerate(dev):
        columns={m:[compact(values[j][a]) for a in SCOPE] for m,values in scope.items()}
        ledger['scope'].append([r['id'],r['gold'],r['texts']['original']!=r['texts']['options_only'],columns])
    tx=target/'decisions.json.gz'
    tmp=tx.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(ledger,separators=(',',':')).encode(),mtime=0))
    tmp.replace(tx)
    save(target/'summary.json',out)
    (target/'RESULTS_KO.md').write_text(report(out))
    stages={}
    for m in (IV,QW):
        for receipt in sorted((WORK/m).glob('*/complete.json')):
            stages[f'{m}/{receipt.parent.name}']=dict(contract=read(receipt.parent/'contract.json'),
                                                       receipt=read(receipt))
    src=Path(__file__).parent
    save(target/'provenance.json',dict(stages=stages, plan=read(WORK/'plan.json'),
                                       analysis={p.name:sha(p) for p in sorted(src.glob('*.py'))},
                                       decisions=sha(tx),summary=sha(target/'summary.json')))


if __name__=='__main__':
    export(read(WORK/'summary.json'))
