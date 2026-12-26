"""UGIF test only. No model predictions or OCR in benchmark construction."""
import base64
import hashlib
import html
import io
import json
import os
import random
import re
import shutil
import tarfile
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

import requests
from PIL import Image

URL = "https://storage.googleapis.com/gresearch/ugif/ugif-dataset.tar.gz"
MD5 = "727412043804a90883a8a8c1fd78dab4"
SIZE = 4054556995
CACHE = Path(os.environ["XDG_CACHE_HOME"]) / "ugif"
OUT = Path(__file__).resolve().parents[2] / "artifacts/ugif_v1"
LANGS = dict(fr="fr", ja="ja", ru="ru", th="th", zh="zh-rCN")
# Options always name the English labels on the screenshot.
TEMPLATES = {
    "en": ("Which option is closest above {}?", "Which option is closest below {}?",
           "Which option is vertically between {} and {}?"),
    "fr": ("Quelle option se trouve le plus près au-dessus de {} ?",
           "Quelle option se trouve le plus près en dessous de {} ?",
           "Quelle option se trouve verticalement entre {} et {} ?"),
    "ja": ("{} より上にある選択肢のうち、最も近いものはどれですか？",
           "{} より下にある選択肢のうち、最も近いものはどれですか？",
           "縦方向に {} と {} の間にある選択肢はどれですか？"),
    "ru": ("Какой из вариантов находится выше и ближе всего к {}?",
           "Какой из вариантов находится ниже и ближе всего к {}?",
           "Какой из вариантов находится по вертикали между {} и {}?"),
    "th": ("ตัวเลือกใดอยู่เหนือ {} และใกล้ที่สุด", "ตัวเลือกใดอยู่ใต้ {} และใกล้ที่สุด",
           "ตัวเลือกใดอยู่ระหว่าง {} กับ {} ในแนวตั้ง"),
    "zh": ("哪个选项位于 {} 上方且距离最近？", "哪个选项位于 {} 下方且距离最近？",
           "哪个选项在垂直方向上位于 {} 和 {} 之间？"),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def download(preview=False):
    CACHE.mkdir(exist_ok=True)
    archive = CACHE / "ugif-dataset.tar.gz"
    part = CACHE / (archive.name + ".part")
    if not archive.exists():
        end = 16 * 2**20 if preview else SIZE
        offset = part.stat().st_size if part.exists() else 0
        if shutil.disk_usage(CACHE).free < end - offset + 3 * 2**30:
            raise RuntimeError("Insufficient space for UGIF")
        while offset < end:
            last = min(end, offset + 64 * 2**20) - 1
            with requests.get(URL, stream=True, timeout=(15, 120), headers={
                    "Range": f"bytes={offset}-{last}", "If-Match": f'"{MD5}"'}) as res:
                if (res.status_code != 206 or res.headers.get("Content-Range") !=
                        f"bytes {offset}-{last}/{SIZE}" or res.headers["ETag"].strip('"') != MD5):
                    raise ValueError("Unexpected UGIF version or range")
                with part.open("ab") as f:
                    for block in res.iter_content(2**20):
                        f.write(block)
            offset = part.stat().st_size
            if offset != last + 1:
                raise IOError("Truncated range, resume with the same command")
            print("UGIF bytes", offset, "/", SIZE)
        if preview and offset < SIZE:
            return part
        with part.open("rb") as f:
            if hashlib.file_digest(f, "md5").hexdigest() != MD5:
                raise ValueError("UGIF checksum mismatch")
        part.replace(archive)
    if archive.stat().st_size != SIZE:
        raise ValueError("Unexpected UGIF size")
    return archive


def tasks(path, preview):
    # Never extract archive paths. Only read task records, with a fixed size bound.
    with tarfile.open(path, "r|gz") as tar:
        for member in tar:
            match = re.fullmatch(r"(?:\./)?ugif-dataset/test/([0-9]+)/full.json", member.name)
            if not match:
                continue
            if not member.isfile() or member.size > 512 * 2**20:
                raise ValueError("Unexpected UGIF member")
            task = json.load(tar.extractfile(member))
            if task["datasetSplit"].lower() != "test" or str(task["howtoId"]) != match[1]:
                raise ValueError("Unexpected task identity")
            yield match[1], task["uiScreens"]
            if preview:
                return


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def clean(s):
    if not isinstance(s, str):
        return ""
    return html.unescape(s).replace("\\'", "'").strip()


def columns(screen, size):
    width, height = size
    tree = ET.fromstring(screen["uiXml"])
    lookup = {}
    for el in screen["uiElements"]:
        if el.get("uiStr") and el.get("uiBbox"):
            lookup[el["uiStr"].strip(), tuple(el["uiBbox"])] = el.get("uiStrI18n") or {}
    groups = defaultdict(list)
    counts = Counter()
    for node in tree.iter("node"):
        text = node.get("text", "").strip()
        if not text or node.get("visible-to-user") == "false":
            continue
        counts[norm(text)] += 1
        box = tuple(map(int, re.findall(r"-?\d+", node.get("bounds", ""))))
        if len(box) != 4 or (text, box) not in lookup:
            continue
        x, y, right, bottom = box
        package = node.get("package", "")
        if (node.get("resource-id", "").endswith("/summary") or not 0 <= x < right <= width or not .045 * height < y < bottom < .94 * height
                or package == "com.android.systemui" or node.get("password") == "true"
                or not any(c.isalpha() for c in text) or
                any(c.isalpha() and not c.isascii() for c in text)
                or len(text) > 64 or "\n" in text or "…" in text or "..." in text):
            continue
        mapping = lookup[text, box]
        names = {lang: clean(mapping.get(key)) for lang, key in LANGS.items()}
        names = {k: v for k, v in names.items() if v and norm(v) != norm(text)
                 and not re.search(r'[%{}<>“”\n\\]|\.\.\.|…', v) and len(v) <= 90}
        groups[package, node.get("resource-id"), node.get("class"), x].append(
            dict(en=text, names=names, bbox=box))
    for key, rows in sorted(groups.items(), key=lambda x: str(x[0])):
        rows = sorted((r for r in rows if counts[norm(r["en"])] == 1), key=lambda r:r["bbox"][1])
        if len(rows) < 5 or any(a["bbox"][3] >= b["bbox"][1] for a,b in zip(rows,rows[1:])):
            continue
        for lang in LANGS:
            freq = Counter(norm(r["names"][lang]) for r in rows if lang in r["names"])
            for r in rows:
                if lang in r["names"] and freq[norm(r["names"][lang])] > 1:
                    del r["names"][lang]
        yield key, rows


def questions(group, rows, info):
    """One task per relation per list. Paired typography and shared answer permutation."""
    rng = random.Random(group)
    for rel, kind in enumerate(("above", "below", "between")):
        indices = list(range(1, len(rows)-1))
        rng.shuffle(indices)
        for i in indices:
            anchors = [i] if rel < 2 else [i-1, i+1]
            target = [i-1, i+1, i][rel]
            other = [j for j in range(len(rows)) if j not in anchors and j != target]
            if len(other) < 3:
                continue
            if rel == 2:
                rng.shuffle(anchors)
            refs = [rows[j] for j in anchors]
            candidates = [target] + rng.sample(other, 3)
            rng.shuffle(candidates)
            opts = {k:rows[j]["en"] for k,j in zip("ABCD", candidates)}
            made = False
            for lang in LANGS:
                if not all(lang in r["names"] for r in refs):
                    continue
                source = [r["names"][lang] for r in refs]
                dest = [r["en"] for r in refs]
                if any(TEMPLATES[lang][rel].format(*source).count(x) != 1 for x in source):
                    continue
                for quoted in (False, True):
                    def stem(language, words):
                        return TEMPLATES[language][rel].format(*[f'“{x}”' if quoted else x for x in words])
                    item = f"{group}-{kind}-{int(quoted)}"
                    yield dict(info, id=f"{item}-{lang}", parallel_id=item, relation=kind,
                               quoted=quoted, source_language=lang, gui_language="en",
                               question_stem=stem(lang, source), matched=stem("en", dest),
                               reference=stem(lang, dest), source=source, target=dest,
                               anchors=anchors, choices=candidates, options=opts,
                               gold_answer="ABCD"[candidates.index(target)])
                made = True
            if made:
                break


def verify(r):
    # Recompute from boxes, independent of candidate selection and row order.
    def center(i):
        box = r["elements"][i]["bbox"]
        return box[1] + box[3]
    ys = [center(i) for i in r["anchors"]]
    pos = {k:center(i) for k,i in zip("ABCD", r["choices"], strict=True)}
    if r["relation"] == "between":
        answer, = [k for k,y in pos.items() if min(ys) < y < max(ys)]
    else:
        sign = 1 if r["relation"] == "below" else -1
        answer = min((sign*(y-ys[0]),k) for k,y in pos.items() if sign*(y-ys[0]) > 0)[1]
    if (answer != r["gold_answer"] or len(set(r["options"].values())) != 4
            or set(r["target"]) & set(r["options"].values())
            or any(r["options"][k] != r["elements"][j]["en"] for k,j in zip("ABCD",r["choices"]))):
        raise ValueError("Invalid answer or options")


def build(preview=False):
    import sqlite3
    from contextlib import closing
    from ..phase_b_inputs import p, a, q
    out = OUT / "sample" if preview else OUT
    images = out / "images"
    images.mkdir(exist_ok=True, parents=True)
    path = out / "items.jsonl.gz"
    marker = out / "dataset.json"
    if marker.exists() and not preview:
        meta = q.read_json(marker)
        if meta["sha"] != q.file_hash(path) or meta["code"] != q.file_hash(Path(__file__)):
            raise ValueError("Frozen dataset or builder changed")
        print(meta)
        return
    frozen = p.oi.OCR_RUN / "journal.sqlite"
    with closing(sqlite3.connect(f"{frozen.as_uri()}?mode=ro", uri=True)) as db:
        mpr = {v["image_sha256"] for v in p.records(db,"ocr_input").values()}
    if not mpr:
        raise ValueError("Missing MPR image hashes")
    seen, lists, ids = set(), set(), set()
    items, counts = [], Counter()
    for tid, screens in tasks(download(preview), preview):
        if tid in ids:
            raise ValueError("Duplicate UGIF task")
        ids.add(tid)
        if len(ids) % 25 == 0:
            print("UGIF tasks", len(ids), "rows", len(items))
        for index,s in enumerate(screens):
            counts["screens"] += 1
            if not all(s.get(key) for key in ("uiScreenshotPng","uiXml","uiElements")):
                counts["incomplete"] += 1
                continue
            raw = base64.b64decode(s["uiScreenshotPng"])
            key = sha(raw)
            if key in mpr or key in seen:
                counts["mpr_duplicate" if key in mpr else "repeat"] += 1
                continue
            seen.add(key)
            with Image.open(io.BytesIO(raw)) as image:
                size = image.size
                image.verify()
            try:
                cols = list(columns(s,size))
            except ET.ParseError:
                counts["invalid_xml"] += 1
                continue
            dest = images / (key + ".png")
            for attr,rows in cols:
                group = sha(p.compact([attr[0], [norm(x["en"]) for x in rows]]).encode())[:24]
                if group in lists:
                    counts["repeat_list"] += 1
                    continue
                info = dict(task=tid, screen=index, group=group, package=attr[0], elements=rows,
                            image_sha256=key, image_path=str(dest))
                new = list(questions(group,rows,info))
                if new:
                    for r in new:
                        verify(r)
                    lists.add(group)
                    if not dest.exists() or q.file_hash(dest) != key:
                        dest.write_bytes(raw)
                    items.extend(new)
    if not items or len({r["id"] for r in items}) != len(items):
        raise ValueError("Empty or duplicated benchmark")
    if not preview and len(ids) != 265:
        raise ValueError(f"Check official split, got {len(ids)} test tasks")
    p.store_gzip(path,items)
    meta = dict(sha=q.file_hash(path),code=q.file_hash(Path(__file__)), archive_md5=MD5, preview=preview,
                tasks=len(ids), counts=counts, mpr_hashes=len(mpr), lists=len(lists),
                screens=len({r["image_sha256"] for r in items}), rows=len(items),
                semantic_questions=len({(r["group"],r["relation"]) for r in items}),
                full_five_language_questions=sum(v==10 for v in Counter(
                    (r["group"],r["relation"]) for r in items).values()),
                distribution={k:Counter(str(r[k]) for r in items) for k in
                              ("package","relation","source_language","quoted","gold_answer")})
    a.write_json(marker,meta)
    print(meta)
