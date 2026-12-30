"""Read only the latest run metadata and complete stage receipts."""
from datetime import datetime,timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo

root=Path(__file__).resolve().parent.parent/'artifacts/rel_bridge_v1'


def get(path):
    return json.loads(path.read_text())


def describe():
    run=root/get(root/'latest.json')['run_id']
    state=get(run/'status.json')
    progress=get(run/'progress.json') if (run/'progress.json').exists() else {}
    jobs=get(root/'plan.json')['jobs']
    iv='internvl35_4b'
    qw='qwen3_vl_8b'
    costs={iv:1.21,qw:1.42}
    stages=[(iv,'ground'),(iv,'factorial'),(iv,'scope'),(qw,'factorial')]
    done=total=eta=0
    for model,stage in stages:
        total+=jobs[stage]
        receipt=root/model/stage/'complete.json'
        if receipt.exists():
            done+=jobs[stage]
            continue
        rate=costs[model] if stage!='ground' else 1.1
        processed=0
        if progress.get('stage')==stage and progress.get('model')==model:
            processed=progress['processed']
            rate=progress['rows_per_s']
            if stage!='ground':
                costs[model]=rate
        done+=processed
        eta+=(jobs[stage]-processed)/rate
    pilots=sum(get(f)['fresh_plan'] for f in (root/iv).glob('pilot*/complete.json'))
    print(state['state'],run.name,state.get('task'),state.get('heartbeat'))
    print(f'{done}/{total} main rows, {pilots} pilot rows')
    if progress:
        print(progress['time'],progress['model'],progress['stage'],progress['processed'],'/',progress['total'],
              progress['rows_per_s'],'rows/s, VRAM peak reserved GiB',progress['peak_reserved_gib'])
    if state['state']=='RUNNING' and total>done:
        stamp=datetime.now(ZoneInfo('Asia/Seoul'))
        print('Approximate inference end excluding downloads and loads', (stamp+timedelta(seconds=eta)).isoformat(timespec='minutes'))
    print(run/'console.log')


if __name__=='__main__':
    describe()
