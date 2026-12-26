"""Frozen VenusBench-GD spatial transfer. No labels or paired text in model requests."""
from collections import Counter
from pathlib import Path
import math
import os
import shutil
from .review_controls import CONFIG, OUT, READ, a, p, q, w, prepare
from .phase_b_inputs import bank
from .phase_b_extract import timed_batch
from .additional_models import checkpoint, text_generator
from .phase_b import check_space

DATA = "inclusionAI/VenusBench-GD"
REV = "7e5714566f912203c9989b06ef4c08bdf913e3fa"
OPTIONS = {k:k for k in "ABCD"}  # dormant compatibility fields for the frozen string editor


HUB = Path("/home/jovyan/seungjae/.cache/huggingface/hub")
DATA_CACHE = HUB / ("datasets--" + DATA.replace("/", "--"))


def image_name(filename):
    if not filename or Path(filename).is_absolute() or ".." in Path(filename).parts:
        raise ValueError("Unsafe dataset image name")
    return "images/" + filename


def checked_path(path):
    path = Path(path)
    if not path.resolve().is_relative_to(DATA_CACHE):
        raise ValueError("External file outside personal VenusBench cache")
    return path


def fetch(name):
    from huggingface_hub import hf_hub_download
    checked_path(DATA_CACHE / "snapshots" / REV / name)
    return checked_path(hf_hub_download(DATA,name,revision=REV,repo_type="dataset",cache_dir=HUB))


def visible_bbox(row):
    """Audit the visible intersection without changing the annotation used for scoring."""
    width, height = row["size"]
    box = row["bbox"]
    if len(box) != 4 or not all(type(v) in (int, float) and math.isfinite(v) for v in box):
        raise ValueError(f"Malformed bbox for {row['file']}: {box}")
    x, y, u, v = box
    clipped = [max(0, x), max(0, y), min(width, u), min(height, v)]
    if clipped[0] >= clipped[2] or clipped[1] >= clipped[3]:
        raise ValueError(f"No positive visible bbox area for {row['file']}: {box} on {width}x{height}")
    return clipped


def metadata():
    meta = {}
    for x in q.read_json(fetch("meta.json")):
        key = x["img_filename"]
        if key in meta and meta[key]["language"] != x["language"]:
            raise ValueError("Conflicting image languages")
        meta[key] = x
    rows = []
    for i, item in enumerate(q.read_json(fetch("instruction/spatial_grounding.json"))):
        path = item["img_filename"]
        image_name(path)
        info = meta[path]
        gui = info["language"]
        assert gui in ("en","zh") and item["data_type"] == "bbox"
        other = "zh" if gui=="en" else "en"
        text = dict(en=item["instruction"],zh=item["instruction_zh"])
        assert all(t.strip() for t in text.values())
        rows.append(dict(id=str(i),file=path,gui_language=gui,source_language=other,
                         question_stem=text[other],matched=text[gui],bbox=item["bbox"],
                         platform=info["platform"],app=info["application"]))
    assert len(rows)==1029 and len(set(r["file"] for r in rows))==755
    print("Spatial",len(rows),Counter(r["gui_language"] for r in rows))
    return rows


def images():
    from PIL import Image
    from huggingface_hub import HfApi
    if shutil.disk_usage(OUT).free < 6*2**30:
        raise RuntimeError("Insufficient disk space")
    info = HfApi().dataset_info(DATA,revision=REV,files_metadata=True)
    sizes = {x.rfilename:x.size for x in info.siblings}
    files = {}
    partial = []
    rows = metadata()
    if (OUT/"spatial.jsonl.gz").exists():
        old = READ(OUT/"spatial.jsonl.gz")
        for sample in old:
            checked_path(sample["image_path"])
            files[image_name(sample["file"])] = {k:sample[k] for k in ("image_path","image_sha256","size")}
        if not all(Path(v["image_path"]).is_file() and q.file_hash(Path(v["image_path"]))==v["image_sha256"]
                   for v in files.values()):
            files.clear()
    for row in rows:
        name = image_name(row["file"])
        if name not in files:
            path = fetch(name)
            assert path.stat().st_size == sizes[name]
            with Image.open(path) as im:
                size = im.size
                im.verify()
            files[name] = dict(image_path=str(path),image_sha256=q.file_hash(path),size=size)
            if len(files)%50==0:
                print("Images",len(files))
        row.update(files[name])
        visible = visible_bbox(row)
        if visible != row["bbox"]:
            partial.append(dict(id=row["id"],file=row["file"],size=row["size"],
                                bbox=row["bbox"],visible=visible))
    a.write_json(OUT/"bbox_audit.json",dict(total=len(rows),partial=partial))
    print("Partially visible boxes", len(partial), "of", len(rows))
    p.store_gzip(OUT/"spatial.jsonl.gz",rows)
    jobs = {p.ocr_key(r):{k:r[k] for k in ("image_path","image_sha256","gui_language")} for r in rows}
    with p.journal(OUT) as db:
        if not p.records(db,"ocr_input"):
            p.save(db,"ocr_input",jobs)
        assert p.records(db,"ocr_input")==jobs


def translate(generate,row,names):
    if not names:
        return dict(strings=[],raw=[],failed=False)
    prompt = p.TRANSLATE.format(source=p.NAMES[row["source_language"]],target=p.NAMES[row["gui_language"]])
    prompt += p.compact({"strings":names})
    raw = []
    for suffix in ("","\nReturn only the requested valid JSON object."):
        raw.append(generate([prompt+suffix],512)[0])
        result = p.parse_text(raw[-1],dict(family="t_stem_auto",n=len(names)))
        if result:
            return dict(strings=result,raw=raw,failed=False)
    return dict(strings=names,raw=raw,failed=True)


def gemma():
    rows = READ(OUT/"spatial.jsonl.gz")
    spec = CONFIG["extractor"]
    with p.journal(OUT) as db:
        assert not p.pending(db,"ocr") and p.records(db,"ocr")
        done = p.records(db,"language")
        if len(done)==len(rows):
            return
        check_space()
        with checkpoint(spec,OUT/"gemma") as path:
            generate = text_generator(spec,path)
            for r in rows:
                key = r["id"]
                if key in done:
                    continue
                results,sec = timed_batch(generate,spec,[p.source_payload(r)])
                ext = results[0]
                tr = translate(generate,r,ext["referents"])
                full = translate(generate,r,[r["question_stem"]])
                p.save(db,"language",{key:dict(extract=ext,translation=tr,full=full,seconds_extract=sec)})
                if int(key)%25==0:
                    print("Gemma",int(key)+1,len(rows))


def build_text(row,names,translation,labels,vectors,full):
    stem = row["question_stem"]
    r = dict(question_stem=stem,options=OPTIONS)
    def edit(ns):
        return w.rewrite(r,ns,labels,vectors,.10)["question_stem"]
    return dict(original=stem, matched=row["matched"], proposed=edit(names), full_gui=full,
                translate_test_en=full if row["source_language"]=="zh" else stem,
                quoted=edit(p.quoted(stem)), translation=p.with_edits(r,names,translation),
                ocr=("Visible GUI text: "+p.compact(list(labels.values()))+"\n"+stem) if labels else stem)


def finish():
    rows = READ(OUT/"spatial.jsonl.gz")
    with p.journal(OUT) as db:
        lang = p.records(db,"language")
        ocr = p.records(db,"ocr")
    assert len(rows)==len(lang)==1029 and all(x["status"] in ("success","empty") for x in ocr.values())
    labels = {k:w.inventory_labels(x["visible_strings"]) for k,x in ocr.items()}
    _,_,_,_,ext,inv,_,_ = p.load_data()
    texts = {t for x in inv.values() for t in w.inventory_labels(x["visible_strings"]).values()}
    texts.update(t for ls in labels.values() for t in ls.values())
    for row in rows:
        texts.update(p.quoted(row["question_stem"]))
        texts.update(lang[row["id"]]["extract"]["referents"])
    texts.update(t for x in ext.values() for t in x["referents"])
    vectors = bank("labse")
    if missing := texts-vectors.keys():
        vectors.update(p.vectors(OUT,"labse",missing,False))
    for row in rows:
        rec = lang[row["id"]]
        row["texts"] = build_text(row,rec["extract"]["referents"],rec["translation"]["strings"],
                                  labels[p.ocr_key(row)],vectors,rec["full"]["strings"][0])
    p.store_gzip(OUT/"external.jsonl.gz",rows)
    print("Failures",sum(x["extract"]["parse_failed"] for x in lang.values()),
          sum(x["translation"]["failed"] for x in lang.values()),
          sum(x["full"]["failed"] for x in lang.values()))
    print("Changed",Counter(k for r in rows for k,t in r["texts"].items() if t!=r["question_stem"]))
    prepare(vectors)
    a.write_json(OUT/"ready.json",{k:q.file_hash(OUT/k) for k in
                 ("external.jsonl.gz","same_family.jsonl.gz","other_family.jsonl.gz","donors.jsonl.gz")})


def preflight():
    from huggingface_hub import HfApi, get_hf_file_metadata, hf_hub_url
    from . import phase_b as b
    from ..stem_only import pipeline as pp
    pp.require_versions(CONFIG["packages"]["inference"])
    check_space()
    info = HfApi().dataset_info(DATA,revision=REV,files_metadata=True)
    sizes = {x.rfilename:x.size for x in info.siblings}
    files = {"images/"+r["file"] for r in metadata()}
    print("Images",len(files),"bytes",sum(sizes[k] for k in files))
    spec = CONFIG["extractor"]
    get_hf_file_metadata(hf_hub_url(spec["model_id"],"config.json",revision=spec["revision"]))
    bundle = Path(q.read_json(b.OUT/"ready.json")["bundle"])
    prev = b.prev
    for model in prev.MODELS:
        _,seed = b.controls(model)
        orig,known,_ = b.restore(model,"heldout",seed)
        print(model,len(orig),"archive rows,",len(known),"batch keys")
    prev.load_localized_inputs(b.OLD/"heldout/original.jsonl.gz",bundle,"original")
    folder = Path(os.environ["XDG_CACHE_HOME"])/CONFIG["ocr"]["model_dir"]
    pp.prepare_ocr(pp.ocr_config(CONFIG,folder,{"en","zh"}),False)
    print("Verified OCR hashes, solver contracts, Gemma access and local screenshots")
