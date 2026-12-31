"""Two separate offline views. Only the second reads the answer key for display."""
from base import *
import html,sys
from PIL import Image, ImageDraw
from urllib.parse import quote
def run(second=False):
    src=sources()
    known=read(RAW/'CORE_IMAGES_SHA256.json')
    rows={l:list(objs(RAW/f'qas/rel_el_{l}.jsonl')) for l in L}
    records=[]
    cards=[]
    for i,m in enumerate(origin()):
        name=pid(m)
        ss=[]
        for l in L:
            a=src[name][l]
            raw=rows[l][a['source_line']-1]
            path=RAW/'images'/a['asset']
            assert path.resolve().is_relative_to(RAW)
            assert raw['image_path']=='../images/'+a['asset']
            assert ' '.join(raw['question'].split())==' '.join(join(fields(a)).split())
            assert fields(a)==m['fields'][l],(i,l,fields(a),m['fields'][l])
            sh=filehash(path)
            assert known[a['asset']]==sh
            with Image.open(path) as image:
                wh=image.size
                image.verify()
            title=l.upper()
            if second:
                assert raw['answer']==a['gold_answer']
                title+=' · '+a['gold_answer']
            rec=dict(i=i,id=name,l=l,asset=a['asset'],sha=sh,wh=wh,raw_sha=sha(raw['question']),fields=fields(a),
                     key_sha=sha(pack(fields(a))),line=a['source_line'])
            if second:rec['gold']=a['gold_answer']
            records.append(rec)
            url=quote(os.path.relpath(path,X))
            text=[]
            for f,v in fields(a).items():
                cur=0
                vs=''
                for s in sorted((m['spans'][l] or {}).get(f,[]),key=lambda x:x['start']):
                    vs+=html.escape(v[cur:s['start']])+'<mark>'+html.escape(s['text'])+'</mark><sup>'+s['ref_id'].split(':')[1]+'</sup>'
                    cur=s['end']
                text.append('<p><b>'+f[0]+'</b> '+vs+html.escape(v[cur:])+'</p>')
            ss.append(f'<article><b>{title}</b><a href="{url}"><img loading="lazy" src="{url}"></a>'+''.join(text)+f'<small>{sh}</small></article>')
        cards.append(f'<section id="i{i}"><h2>{i} · {name}</h2><div>'+''.join(ss)+'</div></section>')
    assert len(records)==2196
    writejsonl(X/('keys.jsonl' if second else 'sources.jsonl'), records)
    (X/('stage2.html' if second else 'blind.html')).write_text("""<!DOCTYPE html><meta charset=utf-8><title>REL</title>
<style>body{font:15px sans-serif}section{content-visibility:auto;contain-intrinsic-size:auto 920px}div{display:flex;gap:10px}article{width:16%;min-width:206px;overflow-wrap:anywhere}img{display:block;object-fit:contain;width:100%;height:450px;background:#eee}sup{color:blue}small{color:#667}</style>"""+''.join(cards))
    print(now(),len(records),'second',second)
def sheet(indices,w):
    from inspect_items import maps
    data=pics()
    h=round(w*1.75)
    out=Image.new('RGB',(len(L)*w,len(indices)*(h+18)),'white')
    for row,i in enumerate(indices):
        for j,l in enumerate(L):
            with Image.open(RAW/'images'/data[pid(maps[i]),l]['asset']) as im:
                im.thumbnail((w-1,h),Image.Resampling.LANCZOS)
                top=row*(h+18)
                out.paste(im,(j*w,top+18))
                ImageDraw.Draw(out).text((j*w+3,top+1),str(i)+' '+l,fill='black')
    out.save(X/'sheet.jpg',quality=94)
if __name__=='__main__':
    if len(sys.argv)>2:sheet(list(map(int,sys.argv[1].split(','))),int(sys.argv[2]))
    else:run('--keys' in sys.argv)
