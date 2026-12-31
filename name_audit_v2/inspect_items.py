"""Read-only text view. No scores, options key or answer."""
import sys,json,re
from pathlib import Path
root=Path(__file__).parent
maps=list(map(json.loads,(root/'work/map1').open()))
def view(m,l,f):
 v=m['fields'][l][f]
 if m['spans'][l] is None:return 'X'+v
 for s in sorted(m['spans'][l][f],key=lambda x:-x['start']):
  v=v[:s['start']]+'['+s['ref_id'].split(':')[-1]+'='+s['text']+']'+v[s['end']:]
 return v
def multi():
 for i,m in enumerate(maps):
  for f in m['fields']['en']:
   if len(m['spans']['en'][f])>=2:
    print(i,m['parallel_id'][5:],f[0], ' | '.join('/'.join(s['text'] for s in m['spans'][l][f]) if m['spans'][l] else '-' for l in ['en','zh','ja','fr','ru','th']))
def show(items,langs,fs):
 for i in items:
  m=maps[int(i)]
  print(i,m['parallel_id'][5:])
  for l in langs.split(','):
   print(l,' | '.join(view(m,l,'question_stem' if f=='q' else f) for f in fs))
if __name__=='__main__':
 if sys.argv[1]=='multi':multi()
 else: show(sys.argv[1].split(','),sys.argv[2] if len(sys.argv)>2 else 'en,zh,ja,fr,ru,th',sys.argv[3] if len(sys.argv)>3 else 'qABCD')
