"""Cross-locale numeric chart pilot. Only pixels and the rendered question reach Qwen."""
import json
from decimal import Decimal
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unicodedata

from . import poly_match as m
from . import additional as prev
from .poly_match import a, p, q, CONFIG

OUT = a.ARTIFACTS / "poly_solver"
DATA = a.ARTIFACTS.parent / "reports/poly_pilot"
GEMMA = CONFIG["extractor"]
QWEN = prev.load_yaml(a.ROOT/"01_code/configs/models"/prev.MODELS["qwen3_vl_8b"])
GEN = dict(do_sample=False, num_beams=1, max_new_tokens=64)
PROMPT = "Answer the question using a word or phrase in {} or a number in digits. {}"
TRANS = p.TRANSLATE.replace("in a GUI", "in a chart")
ARMS = ("O","T","M","Rot")


def snapshot(spec):
    from huggingface_hub import snapshot_download
    path = Path(snapshot_download(spec["model_id"],revision=spec["revision"],local_files_only=True))
    assert path.resolve().is_relative_to(Path(os.environ["HF_HUB_CACHE"]).resolve())
    assert path.name == spec["revision"]
    index = q.read_json(path/"model.safetensors.index.json")
    for filename in set(index["weight_map"].values()):
        if not (path/filename).is_file():
            raise FileNotFoundError(filename)
    return path


def guard(minimum):
    import torch
    import shutil
    cg=Path("/sys/fs/cgroup")
    stat={k:int(v) for k,v in (x.split() for x in (cg/"memory.stat").read_text().splitlines())}
    # Discount only clean, unmapped file cache and reserve another 2 GiB.
    reclaim=max(0,stat["file"]-sum(stat[k] for k in
                ("shmem","file_mapped","file_dirty","file_writeback","unevictable"))-2*2**30)
    ram=int((cg/"memory.max").read_text())-int((cg/"memory.current").read_text())+reclaim
    torch.cuda.set_per_process_memory_fraction(.90)
    free=torch.cuda.mem_get_info()[0]+torch.cuda.memory_reserved()-torch.cuda.memory_allocated()
    if min(free,ram)<minimum*2**30 or shutil.disk_usage(OUT).free<3*2**30:
        raise RuntimeError(f"Need {minimum} GiB free GPU and RAM, 3 GiB disk. GPU {free/2**30:.1f}, RAM {ram/2**30:.1f}")


def inputs(fetch=False):
    rows=p.oi.read_rows(DATA/"sources.jsonl.gz")
    assert len(rows)==len({r["id"] for r in rows})==240
    assert len({r["item"] for r in rows})==48
    for r in rows:
        path=m.OUT/"images"/r["lang"]/r["image"]
        if fetch and not path.exists():
            m.fetch(r)
        assert path.resolve().is_relative_to((m.OUT/"images").resolve())
        assert q.file_hash(path)==r["sha"]
    edits={(x["id"],x["dst"],x["arm"]):x for x in p.oi.read_rows(DATA/"outputs.jsonl.gz")
           if x["arm"] in ("v1_base","v1_cw")}
    assert len(edits)==1920
    jobs, pairs={}, []
    for r,t in m.pairs(rows):
        assert r["image"]==t["image"] and r["gold"]==t["gold"]
        src,dst=r["lang"],t["lang"]
        names=r["names"]
        key=None
        if names:
            prompt=TRANS.format(source=p.NAMES[src],target=p.NAMES[dst])
            key=p.jrequest(jobs,"t_stem_auto",prompt,len(names),{"strings":names})
        stems={"O":r["question"]}
        for arm,old in [("M","v1_base"),("Rot","v1_cw")]:
            rec=edits[r["id"],dst,old]
            assert rec["original"]==r["question"] and rec["src"]==src and rec["item"]==r["item"]
            stems[arm]=rec["stem"]
        pairs.append(dict(id=r["id"],item=r["item"],level=r["level"],src=src,dst=dst,
                          image=t["image"],sha=t["sha"],names=names,job=key,stems=stems,gold=r["gold"]))
    assert len(pairs)==len({(r["id"],r["dst"]) for r in pairs})==960
    return pairs,jobs


def check():
    for spec in (GEMMA,QWEN):
        print("Local checkpoint",snapshot(spec))
    pairs,jobs=inputs(True)
    print("Pairs",len(pairs),"Gemma jobs",len(jobs),"empty extraction pairs",sum(not x["job"] for x in pairs))
    print("Rotation changes",sum(x["stems"]["M"]!=x["stems"]["Rot"] for x in pairs))
    guard(32)


def batches(keys):
    keys=list(keys)
    for i in range(0,len(keys),4):
        yield keys[i:i+4]


def translate():
    pairs,jobs=inputs()
    lock(OUT/"translation.json",dict(inputs=p.digest(pairs),jobs=p.digest(jobs),spec=GEMMA,
                                    batch=4,cap=512,code=q.file_hash(Path(__file__)),software=prev.software_versions()))
    with p.journal(OUT) as db:
        todo=sorted(jobs.keys()-p.records(db,"translation").keys(),key=lambda k:(len(jobs[k]["prompt"]),k))
        if todo:
            guard(32)
            generate=p.text_generator(GEMMA,snapshot(GEMMA))
            for i,keys in enumerate(batches(todo)):
                guard(4)
                prompts=[jobs[k]["prompt"] for k in keys]
                replies=generate(prompts,512)
                records={}
                for k,raw in zip(keys,replies,strict=True):
                    calls=[raw]
                    val=p.parse_text(raw,jobs[k])
                    if val is None:
                        calls+=generate([jobs[k]["prompt"]+"\nReturn only the requested valid JSON object."],512)
                        val=p.parse_text(calls[-1],jobs[k])
                    records[k]=dict(value=val,calls=calls)
                p.save(db,"translation",records)
                if i%10==0:
                    print("Translation",4*i+len(keys),"/",len(todo))
        done=p.records(db,"translation")
    assert done.keys()==jobs.keys()
    fill_translation(pairs,done)
    print("Translation fallback pairs",sum(r["fallback"] for r in pairs))
    if not any(r["stems"]["T"]!=r["stems"]["O"] for r in pairs):
        raise ValueError("No translated edits")
    p.store_gzip(OUT/"ready.jsonl.gz",pairs)
    print("Unique solver inputs",len(requests(pairs)[0]))


def requests(rows):
    jobs,refs={},{}
    for row in rows:
        for arm,stem in row["stems"].items():
            text=PROMPT.format(p.NAMES[row["src"]],stem)
            key=p.digest([row["sha"],text])
            jobs[key]=(m.OUT/"images"/row["dst"]/row["image"],text)
            refs[row["id"],row["dst"],arm]=key
    return jobs,refs


def predictor():
    import torch
    from transformers import set_seed
    from qwen_vl_utils import process_vision_info
    from mpr_crosslocale.inference.run_cross_locale import _build_model_adapter
    guard(26)
    set_seed(42)
    adapter=_build_model_adapter(SimpleNamespace(attn_implementation=None,device_map="cuda:0"),
                                 dict(QWEN,model_id=str(snapshot(QWEN))))
    proc=adapter.processor
    proc.tokenizer.padding_side="left"

    def predict(batch):
        guard(5)
        msgs=[[dict(role="user",content=[
            dict(type="image",image=str(path),min_pixels=QWEN["min_pixels"],max_pixels=QWEN["max_pixels"]),
            dict(type="text",text=text)])] for path,text in batch]
        rendered=[proc.apply_chat_template(x,tokenize=False,add_generation_prompt=True) for x in msgs]
        images,videos=process_vision_info(msgs,image_patch_size=16)
        inp=proc(text=rendered,images=images,videos=videos,padding=True,return_tensors="pt").to("cuda:0")
        assert len(images)==len(batch) and inp.input_ids.shape[1]<=4096
        with torch.inference_mode():
            ids=adapter.model.generate(**inp,**GEN)
        return proc.batch_decode(ids[:,inp.input_ids.shape[1]:],skip_special_tokens=True)
    return predict


def smoke():
    jobs,_=requests(inputs()[0])
    batch=list(jobs.values())[:4]
    answers=predictor()(batch)
    assert len(answers)==4 and any(s.strip() for s in answers)
    for (_,text),answer in zip(batch,answers):
        print(text,repr(answer))

def lock(path, data):
    if path.exists():
        if q.read_json(path)!=json.loads(json.dumps(data)):
            raise ValueError(f"Contract changed: {path}")
    else:
        a.write_json(path,data)


def fill_translation(pairs,translations):
    for row in pairs:
        val=translations[row["job"]]["value"] if row["job"] else []
        row["fallback"]=val is None
        stem=row["stems"]["O"]
        row["stems"]["T"]=stem if not val else p.with_edits(dict(question_stem=stem,options={x:x for x in "ABCD"}),
                                                            row["names"],val)


def ready():
    rows=p.oi.read_rows(OUT/"ready.jsonl.gz")
    original,jobs=inputs()
    with p.journal(OUT) as db:
        translations=p.records(db,"translation")
    assert jobs.keys()==translations.keys()
    fill_translation(original,translations)
    assert rows==original
    return rows


def solve():
    rows=ready()
    jobs,_=requests(rows)
    lock(OUT/"solver.json",dict(inputs=p.digest(rows),jobs=p.digest(sorted(jobs)),spec=QWEN,
                                prompt=PROMPT,generation=GEN,batch=4,seed=42,software=prev.software_versions(),
                                code=q.file_hash(Path(__file__))))
    with p.journal(OUT) as db:
        done=p.records(db,"pred")
        todo=[]
        for keys in batches(sorted(jobs)):
            count=sum(k in done for k in keys)
            if not count:
                todo.append(keys)
            elif count!=len(keys):
                raise ValueError("Partial batch in journal")
        print("Unique inputs",len(jobs),"pending batches",len(todo))
        if not todo:
            return
        predict=predictor()
        for i,keys in enumerate(todo,1):
            raw=predict([jobs[k] for k in keys])
            p.save(db,"pred",dict(zip(keys,raw,strict=True)))
            if i%10==0 or i==1 or i==len(todo):
                print("Solver batch",i,"/",len(todo))


def number(raw,lang):
    # Compare in displayed units. Do not extract one convenient number from prose.
    s=unicodedata.normalize("NFKC",raw).strip().replace("−","-")
    s=re.sub(r"\s*%$","",s)
    if lang in ("fr","ru") and re.fullmatch(r"[+-]?\d{1,3}(?: \d{3})+(?:[.,]\d+)?",s):
        s=s.replace(" ","")
    if lang in ("fr","ru") and re.fullmatch(r"[+-]?\d+,\d+",s):
        s=s.replace(",",".")
    elif re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?",s):
        s=s.replace(",","")
    if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)",s):
        return Decimal(s)
    return None


def grades(raw,gold,lang):
    x,y=number(raw,lang),number(gold,"en")
    assert y is not None
    return dict(parsed=x is not None,exact=x==y,
                relaxed=x is not None and abs(x-y)<=abs(y)*Decimal(".05"))


def summarize(rows):
    import numpy as np
    result={"n":len(rows)}
    for arm in ARMS:
        result[arm]={key:sum(r["grades"][arm][key] for r in rows) for key in ("parsed","exact","relaxed")}
    for left,right in [("O","M"),("T","M"),("M","Rot"),("O","T"),("O","Rot")]:
        group={}
        for r in rows:
            c=group.setdefault(r["item"],[0,0,0])
            x,y=(r["grades"][k]["relaxed"] for k in (left,right))
            c[0]+=1
            c[1]+=int(y and not x)
            c[2]+=int(x and not y)
        arr=np.array(list(group.values()))
        n,g,l=map(int,arr.sum(0))
        draw=np.random.default_rng(20261222).integers(len(arr),size=(10000,len(arr)))
        boot=arr[draw].sum(1)
        result[right+"-"+left]=dict(gain=g,loss=l,pp=100*(g-l)/n,
            ci=np.percentile(100*(boot[:,1]-boot[:,2])/boot[:,0],[2.5,97.5]).tolist())
    return result


def score():
    rows=ready()
    jobs,refs=requests(rows)
    assert q.read_json(OUT/"solver.json")["jobs"]==p.digest(sorted(jobs))
    with p.journal(OUT) as db:
        pred=p.records(db,"pred")
    if jobs.keys()!=pred.keys():
        raise ValueError("Incomplete inference. Resume solve first.")
    for r in rows:
        r["raw"]={arm:pred[refs[r["id"],r["dst"],arm]] for arm in ARMS}
        r["grades"]={arm:grades(v,r["gold"],r["src"]) for arm,v in r["raw"].items()}
    p.store_gzip(OUT/"outcomes.jsonl.gz",rows)
    report=dict(all=summarize(rows),unique=len(jobs),translation_fallback=sum(r["fallback"] for r in rows))
    for field in ("level","src","dst"):
        report[field]={k:summarize([r for r in rows if r[field]==k]) for k in sorted({r[field] for r in rows})}
    report["rotation_changed"]=summarize([r for r in rows if r["stems"]["Rot"]!=r["stems"]["M"]])
    a.write_json(OUT/"results.json",report)
    print(report["all"])


if __name__=="__main__":
    dict(check=check,smoke=smoke,translate=translate,solve=solve,score=score)[sys.argv[1]]()
