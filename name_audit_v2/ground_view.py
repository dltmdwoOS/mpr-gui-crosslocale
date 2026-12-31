"""Render original labelled anchor crops (without model predictions or gold) for local inspection only."""
from base import *
from PIL import Image,ImageDraw,ImageFont
from decisions import INDEX
def run():
    data=read(M.parent/'grounding_eval/annotations_20261103/grounding_gt_draft_170.json')
    screens=pics()
    ordered=sorted(data['annotations'].items(),key=lambda r:INDEX.index(r[0]))
    for k,(p,locations) in enumerate(ordered):
        if k%25==0:
            page=Image.new('RGB',(1280,25*69),'#cfd2d4')
            brush=ImageDraw.Draw(page)
        y=k%25*69
        brush.text((3,y+3),str(INDEX.index(p))+'  '+locations['en']['element_role']+'  '+locations['en']['anchor_phrase'][:35],fill='black')
        for j,l in enumerate(L[:4]):
            b=locations[l]
            screen=screens[p,l]
            assert b['image_sha256']==screen['sha'] and b['image_size']==screen['wh']
            with Image.open(RAW/'images'/screen['asset']) as img:
                crop=img.crop(b['bbox']).convert('RGB')
                crop.thumbnail((253,67))
                x=250+j*257
                page.paste(crop,(x,y))
        if (k+1)%25==0 or k+1==len(ordered):page.save(X/f'anchors_{k//25}.jpg',quality=92)
if __name__=='__main__':run()
