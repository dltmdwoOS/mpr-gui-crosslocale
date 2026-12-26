"""Qwen3 point grounding with paired screenshot-clustered analysis, plus REL controls."""
from pathlib import Path
from types import SimpleNamespace
import math
import json
import time
from PIL import Image
from .review_controls import OUT, a, p, q, READ, stats, mcq
from . import phase_b as b
from .additional_models import checkpoint

PROMPT = ("Locate the requested target in the screenshot. Return only a JSON array [x,y] "
          "with one point inside the target, coordinates from 0 to 1000 relative to this image.\n")
ARMS = ["original","matched","proposed","quoted","translation","ocr","full_gui","translate_test_en","zoomclick"]


def parse(text):
    try:
        x,y = json.loads(text)
        if all(type(n) in (int,float) and 0<=n<=1000 for n in (x,y)):
            return [x/1000,y/1000]
    except (ValueError,TypeError):
        pass
    return None


def zoom(image, direct, ask):
    """ZoomClick default spatial search, shared Qwen backend and parser."""
    width,height = image.size
    points = []
    for y in (0,1):
        for x in (0,1):
            box = (x*width//2,y*height//2,(x+1)*width//2,(y+1)*height//2)
            u,v = ask(image.crop(box)) or (.5,.5)
            points.append(((x+u)/2,(y+v)/2))
    if direct is None:
        point = points[0]
    else:
        def distance(z):
            return math.hypot(width*(z[0]-direct[0]),height*(z[1]-direct[1]))
        nearest = min(points,key=distance)
        point = nearest if distance(nearest)<50 else direct
    left = top = 0
    for _ in range(2):
        w,h = image.size
        cw,ch = (min(n,max(round(n/2),768)) for n in (w,h))
        if (cw,ch)==(w,h):
            break
        x,y = (max(0,min(n-c,round(round(v*n)-c/2))) for v,n,c in zip(point,(w,h),(cw,ch)))
        crop = image.crop((x,y,x+cw,y+ch))
        refined = ask(crop)
        if refined is None:
            break
        left += x
        top += y
        point,image = refined,crop
    return [(left+point[0]*image.width)/width,(top+point[1]*image.height)/height]


def hit(point,row):
    if point is None:
        return 0
    x,y = (u*n for u,n in zip(point,row["size"]))
    l,t,r,bottom = row["bbox"]
    return int(l<=x<=r and t<=y<=bottom)


def point_backend(adapter):
    import torch
    from qwen_vl_utils import process_vision_info
    processor = adapter.processor

    def infer(image,text):
        b.check_space(3)
        messages = [{"role":"user","content":[
            {"type":"image","image":image,"min_pixels":262144,"max_pixels":2097152},
            {"type":"text","text":PROMPT+text}]}]
        rendered = processor.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
        images,videos = process_vision_info(messages,image_patch_size=16)
        inp = processor(text=[rendered],images=images,videos=videos,return_tensors="pt").to(adapter.model.device)
        with torch.inference_mode():
            ids = adapter.model.generate(**inp,do_sample=False,num_beams=1,max_new_tokens=64)
        return processor.batch_decode(ids[:,inp.input_ids.shape[1]:],skip_special_tokens=True)[0].strip()
    return infer


def evaluate(row,image,infer):
    raw,points,cache = {},{},{}
    def ask(im,text,arm):
        t = time.monotonic()
        output = infer(im,text)
        raw.setdefault(arm,[]).append(dict(response=output,seconds=time.monotonic()-t,size=im.size))
        return parse(output)
    for arm in ARMS[:-1]:
        text = row["texts"][arm]
        if text not in cache:
            cache[text] = ask(image,text,arm)
        points[arm] = cache[text]
    points["zoomclick"] = zoom(image,points["original"],lambda im: ask(im,row["texts"]["original"],"zoomclick"))
    return dict(raw=raw,points=points,correct=[hit(points[k],row) for k in ARMS])


def ground(adapter,work):
    rows = READ(OUT/"external.jsonl.gz")
    infer = point_backend(adapter)
    with p.journal(work) as db:
        done = p.records(db,"spatial")
        if len(done)>=12 and not any(x["points"]["original"] for x in done.values()):
            raise RuntimeError("No parseable answers in saved pilot")
        for row in rows:
            key = row["id"]
            if key in done:
                continue
            path = Path(row["image_path"])
            if q.file_hash(path)!=row["image_sha256"]:
                raise ValueError("Image hash mismatch")
            with Image.open(path) as img:
                result = evaluate(row,img.convert("RGB"),infer)
            done[key] = result
            p.save(db,"spatial",{key:result})
            if len(done)%25==0 or len(done)==1:
                print("Spatial",len(done),len(rows))
            if len(done)==12 and all(v["points"]["original"] is None for v in done.values()):
                raise RuntimeError("No parseable full-image answer in first 12 rows")
    assert len(done)==len(rows)==1029
    report = dict(arms=ARMS)
    report["shared_input_count"] = {k:sum(r["texts"][k] == r["question_stem"] for r in rows)
                                      for k in ARMS[:-1]}
    report["generation_calls"] = {k:sum(len(x["raw"].get(k,[])) for x in done.values()) for k in ARMS}
    report["zoom_total_calls_including_direct"] = len(rows)+report["generation_calls"]["zoomclick"]
    for lang in ("all","en","zh"):
        items = {r["id"]:r["image_sha256"] for r in rows if lang=="all" or lang==r["gui_language"]}
        comparisons = {"V1-"+k:(2,j) for j,k in enumerate(ARMS) if j!=2}
        comparisons["zoomclick-O"] = (ARMS.index("zoomclick"),0)
        report[lang] = stats(items,{i:done[i]["correct"] for i in items},comparisons)
        report[lang]["invalid"] = {k:sum(done[i]["points"][k] is None for i in items) for k in ARMS}
    a.write_json(work/"spatial.json",report)


def solve(model):
    import torch
    from transformers import set_seed
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    hashes = q.read_json(OUT/"ready.json")
    assert all(q.file_hash(OUT/k)==h for k,h in hashes.items())
    work = OUT/model
    work.mkdir(exist_ok=True)
    spec,_ = b.controls(model)
    contract = dict(inputs=hashes,spec=spec,prompt=PROMPT,code=q.file_hash(Path(__file__)),
                    control_code=q.file_hash(Path(mcq.__code__.co_filename)))
    lock = work/"contract.json"
    if lock.exists() and q.read_json(lock)!=contract:
        raise RuntimeError("Changed campaign inputs or code")
    a.write_json(lock,contract)
    if (work/"complete.json").exists():
        return
    b.check_space()
    with checkpoint(spec,work) as path:
        b.check_space(12)
        if torch.cuda.mem_get_info()[0]<32*2**30:
            raise RuntimeError("Insufficient VRAM")
        set_seed(42)
        adapter = _build_model_adapter(SimpleNamespace(attn_implementation=None,device_map="cuda:0"),
                                       {**spec,"model_id":str(path)})
        mcq(model,adapter,spec)
        if model=="qwen3_vl_8b":
            ground(adapter,work)
        a.write_json(work/"complete.json",contract)
