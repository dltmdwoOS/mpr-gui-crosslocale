"""Blinded side-by-side view. Source assets remain unchanged and outside the evidence package."""
from base import *
from inspect_items import view
from PIL import Image,ImageDraw
import sys
def photo(t,s):
    path=RAW/'images'/s['asset']
    assert s['sha']==filehash(path) and t['fields'][s['l']]==s['fields']
    img=Image.open(path)
    assert img.size==tuple(s['wh'])
    return img
def page(ids,w=302,h=535,languages=L,box=None):
    assert len(ids)*h<=4000 and w*len(languages)<=5100
    src=pics()
    maps=list(objs(X/'mappings_v2.jsonl'))
    out=Image.new('RGB',(len(languages)*w,len(ids)*(h+17)),'#e4e6ea')
    brush=ImageDraw.Draw(out)
    offset=0
    for i in ids:
        bottom=0
        t=maps[i]
        print(i,pid(t)[5:])
        for x,l in enumerate(languages):
            print(l,' | '.join(view(t,l,f) for f in F))
            s=src[pid(t),l]
            with photo(t,s) as raw:
                if box:
                    a,b,c,d=box
                    raw=raw.crop((int(a*raw.width),int(b*raw.height),int(c*raw.width),int(d*raw.height)))
                raw.thumbnail((w-2,h-1),Image.Resampling.LANCZOS)
                brush.text((x*w+4,offset+1),str(i)+' '+l,fill='black')
                out.paste(raw,(x*w+(w-raw.width)//2,offset+17))
                bottom=max(bottom,raw.height)
        offset+=17+bottom
    out.crop((0,0,out.width,offset)).save(X/'crosscheck.jpg',quality=94)
if __name__=='__main__':
    ids=[int(v)for v in sys.argv[1].split(',')]
    w,h=map(int,sys.argv[2:4])
    langs=sys.argv[4].split(',')
    box=list(map(float,sys.argv[5].split(','))) if len(sys.argv)>5 else None
    page(ids,w,h,langs,box)
