"""Draw the three separate contrasts from the machine-readable report using stdlib."""
from pathlib import Path
from html import escape
import json

OUT=Path(__file__).resolve().parents[1]/'reports/rel_bridge'
MODELS=[('qwen3_vl_8b','Qwen3-VL-8B','#006a77'),('internvl35_4b','InternVL3.5-4B','#a74a12')]
SECTIONS=[
 ('ground','A   Locating the reference and answering the question','158 items  /  1,896 pairs',
  [('Location hit rate, V1 − O','ground'),('MCQ accuracy, V1 − O','MCQ'),('Difference in gains','gap')]),
 ('factorial','B   Parallel names versus translated names','143 items  /  4,174 pairs',
  [('Both locations, RR − TT','RR_TT'),('Stem main effect','stem'),('Options main effect','options'),
   ('Stem × options interaction','interaction')]),
 ('scope','C   Automatic edits on the development set','158 items  /  4,740 pairs',
  [('Stem only, V1 − O','V1_O'),('Options only − O','options_O'),('Stem and options − V1','both_V1')])
]


def render(data):
    parts=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1140 942" width="1140" height="942" role="img">',
           '<title>Paired changes in multilingual GUI performance</title>',
           '<desc>Effects in percentage points and unadjusted 95% item bootstrap intervals.</desc>',
           '<rect width="1140" height="942" fill="#fff"/>',
           '<g font-family="DejaVu Sans,Arial,sans-serif">']
    def text(x,y,s,size=16,weight=400,anchor='start',color='#17283c'):
        parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(s)}</text>')
    def point(x,y,j):
        color=MODELS[j][2]
        if j:
            parts.append(f'<rect x="{x-5}" y="{y-5}" width="10" height="10" fill="{color}"/>')
        else:
            parts.append(f'<circle cx="{x}" cy="{y}" r="5.5" fill="{color}"/>')
    def pos(v):
        assert -4<=v<=16
        return round(416+v*26,2)
    text(28,37,'Reference alignment in multilingual GUI reasoning',26,700)
    text(28,71,'Paired changes in percentage points',17)
    for j,(_,label,color) in enumerate(MODELS):
        x=663+211*j
        point(x,65,j)
        text(x+15,71,label,17,700,color=color)
    y=92
    for name,title,subtitle,rows in SECTIONS:
        parts.append(f'<rect x="22" y="{y}" width="1096" height="40" rx="4" fill="#eaf1f5"/>')
        text(32,y+26,title,18,700)
        text(1106,y+26,subtitle,16,anchor='end')
        y+=40
        for tick in range(-4,17,2):
            x=pos(tick)
            color='#667687' if tick==0 else '#e5ebef'
            parts.append(f'<path d="M {x} {y} v {len(rows)*55}" stroke="{color}"/>')
            text(x,y+len(rows)*55+17,str(tick),13,anchor='middle',color='#40586b')
        for label,key in rows:
            text(32,y+33,label,16)
            for j,(m,_,color) in enumerate(MODELS):
                group=data[name][m]
                if name!='ground':
                    group=group['label']
                value,low,high=group['all']['pp'][key]
                a,b,c=map(pos,(value,low,high))
                z=y+17+21*j
                parts.append(f'<path d="M {b} {z} H {c} M {b} {z-4} v 8 M {c} {z-4} v 8" stroke="{color}" stroke-width="2.6"/>')
                point(a,z,j)
                text(1106,z+5,f'{value:+.2f}   [{low:+.2f}, {high:+.2f}]',15,anchor='end',color=color)
            y+=55
        y+=30
    text(28,883,'O is the original input. V1 aligns stem references. RR and TT use parallel and translated names, respectively.',15)
    text(28,909,'Bars show unadjusted 95% intervals from 10,000 item-cluster bootstrap draws. Panels use different tasks or samples.',15)
    return '\n'.join([*parts,'</g></svg>',''])


if __name__=='__main__':
    (OUT/'paired_effects.svg').write_text(render(json.loads((OUT/'summary.json').read_text())))
