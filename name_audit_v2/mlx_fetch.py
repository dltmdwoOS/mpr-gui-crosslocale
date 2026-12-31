"""Fetch public files for the pinned T run into the personal hub. No research records are sent."""
from base import *
import shutil
from huggingface_hub import HfApi, hf_hub_download
a=json.loads(archive(FOLLOW+'translations_gemma_meta.json'))
model,rev=a['model_id'],a['revision']
assert model=='mlx-community/gemma-3-12b-it-4bit' and rev=='86cc6a8dedbc456dd0e4af01a9d09f396f77e558'
hub=Path(os.environ['HF_HUB_CACHE'])
assert hub.resolve()==ROOT.parent/'.cache/huggingface/hub'
info=HfApi(token=False).model_info(model,revision=rev,files_metadata=True)
assert rev==info.sha
checks={}
for f in info.siblings:
    if not f.rfilename.endswith(('.json','.model','.safetensors')):continue
    assert shutil.disk_usage(hub).free>f.size+17*2**30
    print(now(),f.rfilename,f.size,flush=True)
    p=Path(hf_hub_download(model,filename=f.rfilename,revision=rev,token=False,cache_dir=hub))
    assert p.stat().st_size==f.size and p.resolve().is_relative_to(hub)
    checks[p.name]=filehash(p)
    if f.lfs:assert checks[p.name]==f.lfs.sha256
save(X/'mlx_files.json',checks)
