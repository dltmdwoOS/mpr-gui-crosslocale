"""Download only the pinned transfer VLM into the personal Hugging Face cache."""
import argparse
import json
import os
from pathlib import Path
import shutil


def main():
    root = Path(__file__).resolve().parent.parent
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', type=Path, default=root/'configs/transfer_qwen3_vl_4b_e1m0.json')
    p.add_argument('--download', action='store_true', help='Explicitly fetch checkpoint files; default only checks the local cache')
    a = p.parse_args()
    cache_root = Path(os.environ.get('MPR_CACHE_ROOT', '/home/jovyan/seungjae/.cache')).resolve()
    hf_home = cache_root / 'huggingface'
    cache = (hf_home / 'hub').resolve()
    if not cache.is_relative_to(cache_root):
        raise ValueError('HF Hub cache must remain inside the selected cache directory')
    os.environ['XDG_CACHE_HOME'] = str(cache_root)
    os.environ['HF_HOME'] = str(hf_home)
    os.environ['HF_HUB_CACHE'] = str(cache)
    os.environ['HUGGINGFACE_HUB_CACHE'] = str(cache)
    os.environ.pop('TRANSFORMERS_CACHE', None)
    os.environ['TORCH_HOME'] = str(cache_root / 'torch')
    os.environ['PIP_CACHE_DIR'] = str(cache_root / 'pip')
    spec = json.loads(a.config.read_text())['vlm']
    if len(spec['revision']) != 40 or spec['family'] != 'qwen3_vl':
        raise ValueError('Pinned Qwen3-VL revision required')
    if a.download:
        os.environ['HF_HUB_OFFLINE'] = '0'
        os.environ['TRANSFORMERS_OFFLINE'] = '0'
    from huggingface_hub import snapshot_download
    kwargs = dict(repo_id=spec['model_id'], revision=spec['revision'], cache_dir=str(cache),
                  allow_patterns=['*.json', '*.safetensors', '*.jinja', '*.txt', '*.model'], max_workers=3)
    try:
        existing = Path(snapshot_download(**kwargs, local_files_only=True))
        index = existing/'model.safetensors.index.json'
        complete = index.exists() and all((existing/n).exists() for n in set(json.loads(index.read_text())['weight_map'].values()))
    except FileNotFoundError:
        existing, complete = None, False
    if not complete and a.download:
        # A shared filesystem's free space is only an instantaneous check, not a personal quota.
        existing_parent = next(p for p in (cache, *cache.parents) if p.is_dir())
        free = shutil.disk_usage(existing_parent).free
        if free < 12*2**30:
            raise RuntimeError('Less than 12GiB filesystem free; stop before model download')
        existing = Path(snapshot_download(**kwargs, local_files_only=False))
        index = existing/'model.safetensors.index.json'
        complete = index.exists() and all((existing/n).exists() for n in set(json.loads(index.read_text())['weight_map'].values()))
    print(json.dumps({'model_id': spec['model_id'], 'revision': spec['revision'], 'snapshot': str(existing) if existing else None,
                      'weights_present': complete, 'download_requested': a.download}, ensure_ascii=False, indent=2))
    if a.download and not complete:
        raise RuntimeError('Pinned download incomplete')


if __name__ == '__main__':
    main()
