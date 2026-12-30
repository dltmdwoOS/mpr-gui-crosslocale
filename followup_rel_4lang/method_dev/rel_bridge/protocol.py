"""Grounding gate, fixed alternatives and exclusive scoring rules."""
import re
from followup_rel_4lang.grounding_eval import run_qwen3_prompt_pilot as p
from followup_rel_4lang.grounding_eval.point_format import point_in_box
from .models import WORK,IV,read

ORDER = ('pilot','pilot_point','pilot_box')
TEMPLATES = {
    'pilot': p.PROMPT,
    'pilot_point': p.PROMPT.replace('marked by <ref>...</ref>', 'between START_TARGET and END_TARGET'),
    'pilot_box': 'Please provide the bounding box coordinate of the GUI element marked in this description: {text}',
}
BOX = re.compile(r'[^\[\]\n]*\[\[\s*([0-9]{1,4})\s*,\s*([0-9]{1,4})\s*,\s*([0-9]{1,4})\s*,\s*([0-9]{1,4})\s*\]\]')


def selected():
    for k in ORDER:
        f=WORK/IV/k/'complete.json'
        if not f.exists():
            return None
        if read(f)['proceed']:
            return k
    return None


def protocol(stage):
    k=selected() if stage=='ground' else stage
    assert k in ORDER
    return k


def render(stage,text):
    k=protocol(stage)
    assert text.count('<ref>') == text.count('</ref>') == 1
    if k=='pilot_point':
        assert 'START_TARGET' not in text and 'END_TARGET' not in text
        text=text.replace('<ref>','START_TARGET ').replace('</ref>',' END_TARGET')
    return TEMPLATES[k].format(text=text)


def score(kind,raw,row):
    if kind!='pilot_box':
        return p._score(raw,row)
    match=BOX.fullmatch(raw)
    invalid=dict(valid_output=False,point_1000=None,point_in_gt_box=False,iou=0.0)
    if not match:
        return invalid
    x,y,b,d = map(int,match.groups())
    if not (0<=x<b<=1000 and 0<=y<d<=1000):
        return invalid
    w,h=row['image_size']
    gt=row['gt_bbox']
    cx,cy=(x+b)/2,(y+d)/2
    x,y,b,d=x*w/1000,y*h/1000,b*w/1000,d*h/1000
    u,v,r,s=gt
    intersect=max(0,min(b,r)-max(x,u))*max(0,min(d,s)-max(y,v))
    iou=intersect/((b-x)*(d-y)+(r-u)*(s-v)-intersect)
    return dict(valid_output=True,point_1000=[cx,cy],iou=iou,
                point_in_gt_box=point_in_box((cx*w/1000,cy*h/1000),gt))
