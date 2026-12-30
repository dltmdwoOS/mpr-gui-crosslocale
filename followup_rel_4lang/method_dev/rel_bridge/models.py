"""Pinned models in the personal HF cache. Do not remove snapshots on failure."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import yaml

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[2]
WORK = BASE.parent / 'artifacts/rel_bridge_v1'
WORK.mkdir(exist_ok=True)
OLD = WORK.parent / 'rel_additional_v1_recovered'
PHASE = BASE.parent / 'reports/phase_b'
IV = 'internvl35_4b'
QW = 'qwen3_vl_8b'
SPEC = {IV: 'internvl3_5_4b_4090.yaml', QW: 'qwen3_vl_8b_4090_channels_last.yaml'}
GIB = 2**30
ARCHIVE = 'e312f66fd906d40cb456f36c24887cb3caa161d9'


def now():
    return datetime.now(ZoneInfo('Asia/Seoul')).isoformat(timespec='seconds')


def log(*msg):
    print(now(), *msg, flush=True)


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    tmp.replace(path)


def sha(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src, 'sha256').hexdigest()


def spec(name):
    data = yaml.safe_load((ROOT / '01_code/configs/models' / SPEC[name]).read_text())
    if data != read(OLD / name / 'contract.json')['model']:
        raise ValueError('Solver spec no longer matches the earlier run')
    return data


def memory():
    c = Path('/sys/fs/cgroup')
    used = int((c / 'memory.current').read_text())
    reclaim = int(dict(line.split() for line in (c / 'memory.stat').read_text().splitlines())['inactive_file'])
    cap = min(int((c / 'memory.max').read_text()), 45 * GIB)
    return {'used_gib': round(used/GIB, 3), 'headroom_gib': round((cap-used+reclaim)/GIB, 3),
            'disk_free_gib': round(shutil.disk_usage(WORK).free/GIB, 3)}


def snapshot(name, fetch=False):
    cfg = spec(name)
    model, rev = cfg['model_id'], cfg['revision']
    hub = Path(os.environ['HF_HUB_CACHE']).resolve()
    assert hub == ROOT.parent / '.cache/huggingface/hub'
    target = hub / ('models--' + model.replace('/', '--')) / 'snapshots' / rev
    receipt = WORK / (name + '.files.json')
    if fetch:
        from huggingface_hub import HfApi, snapshot_download
        for attempt in range(3):
            try:
                info = HfApi().model_info(model, revision=rev, files_metadata=True)
                assert info.sha == rev
                files = {v.rfilename: [v.size, v.lfs.sha256 if v.lfs else None] for v in info.siblings
                         if '/' not in v.rfilename and v.rfilename.endswith(('.safetensors','.json','.txt','.py','.jinja'))}
                assert len([k for k in files if k.endswith('.safetensors')]) == (2 if name == IV else 4)
                missing = sum(v[0] for k,v in files.items() if not (target/k).is_file())
                state = memory()
                log(name, 'download GiB', round(missing/GIB,3), state)
                if state['disk_free_gib'] < missing/GIB + 12 or state['headroom_gib'] < 8:
                    raise RuntimeError('Insufficient space for download')
                if missing:
                    snapshot_download(model, revision=rev, cache_dir=hub, allow_patterns=sorted(files),
                                      max_workers=2)
                break
            except (OSError, ConnectionError, TimeoutError) as exc:
                log('download problem', type(exc).__name__)
                if attempt == 2:
                    raise RuntimeError('Download failed') from None
                time.sleep(8*(attempt+1))
        for key, (size, checksum) in files.items():
            p = target / key
            assert p.is_file() and p.stat().st_size == size and p.resolve().is_relative_to(hub)
            if checksum and sha(p) != checksum:
                raise ValueError('Weight checksum mismatch')
        save(receipt, dict(model=model, revision=rev, files=files))
        log('verified', model, rev)
    meta = read(receipt)
    assert (meta['model'], meta['revision']) == (model,rev)
    for k, (n, _) in meta['files'].items():
        assert (target/k).stat().st_size == n
    return target


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('No -O mode')
    snapshot(sys.argv[1], True)
