"""Second-stage compact screen contact sheets. Key visible, no experiments or survey guesses."""
from base import *
from PIL import Image,ImageDraw,ImageFont
import textwrap
def run():
    records={r['i']:r for r in objs(X/'keys.jsonl') if r['l']=='en'}
    for k,r in sorted(records.items()):
        if not k%36:
            im=Image.new('RGB',(6*220,6*368),'white')
            paint=ImageDraw.Draw(im)
        x,y=k%6*220,(k%36)//6*368
        with Image.open(RAW/'images'/r['asset']) as img:
            img.thumbnail((218,254))
            im.paste(img,(x,y))
        cap=f"{k} {r['fields'][Q]}  {r['gold']} = {r['fields'][r['gold']]}"
        text='\n'.join(textwrap.wrap(cap,35))
        paint.multiline_text((x+3,y+255),text,fill='#101522',spacing=0)
        if k%36==35 or k==365:
            if k==365:im=im.crop((0,0,1320,368))
            im.save(X/f'en_{k//36}.jpg',quality=93)
if __name__=='__main__':run()
