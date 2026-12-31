"""Case-level replay by pair ID. Default CLI hides keys and all model outcomes.
The short document has a fixed problem-driven case list. No example is picked by solver score.
"""
from replay_inputs import *
import argparse,html,io
Q='question_stem'
EXAMPLES=[
('3/clock_6.jpg::en::ja',Q,'취소를 기준으로 확인의 위치를 묻는 관계를 지킨다. 일본어에 먼저 등장한 대상을 그대로 첫 슬롯으로 간주하면 두 역할이 뒤집힌다.'),
('6/message_1.jpg::en::ja',Q,'최근 삭제한 메시지와 읽지 않은 메시지를 구별한다. 처음 제보된 100쌍의 바깥에서도 같은 순열 오류가 있었다.'),
('1/booking_5.jpg::en::ja',Q,'탭과 기준 두 개를 각각의 위치 관계에 연결한다. 명칭 개수와 왕복만 맞아도 역할 순환이 생길 수 있다.'),
('5/file_7.jpg::en::zh','A','앱의 버튼을 뜻한다. 앱 이름과 버튼 동작의 역할이 서로 다르다.'),
('5/file_3.jpg::en::zh','B','경고 문구를 그 문구가 들어 있는 섹션과 구별한다.'),
('1/booking_4.jpg::en::ja','D','부분 문구와 이를 포함하는 헤더를 구별한다. 문자열이 같아 보이는 부분이 있어도 지정된 구간을 따른다.'),
('2/calendar_5.png::fr::en','A',"프랑스어 아포스트로피 뒤까지 삭제 명칭에 포함한다. 별도로 화면 오른쪽 위의 Edit에 대해 오른쪽 요소라는 문항 자체에 문제가 있어 주 분석에는 넣지 않았다."),
('3/clock_7.jpg::fr::en',Q,"Nuit d’été와 같이 이름 안에 아포스트로피가 들어가는 사례다. 번역 배열에 넘길 원문 길이까지 바뀐다."),
('6/health_3.jpg::en::fr','A','가장 높은 막대가 월요일이다. 월요일은 영어의 A와 프랑스어의 C에 있다. 후보 요일 집합도 달라 보기 문자만 바꿔 같은 실험으로 만들 수 없다.'),
('6/camera_5.jpg::en::ja',Q,'기존 명시적 순서 대응이 있어 유지했다.'),
('2/clock_4.png::zh::en',Q,'같은 한자 표기가 서로 다른 위치를 가리킬 수 있어 기존 대응을 유지했다.'),
('6/sport_6.jpg::en::zh',Q,'수치와 활동명의 기존 명시적 대응은 그대로 보존했다.'),
('2/map_7.png::ja::en',Q,'일본어 지도 앱의 명칭과 동작 범위를 함께 본다.'),
('4/Youtube_5.jpg::fr::en','C','제목 내부의 따옴표로 인해 앞부분만 치환되던 문제를 고쳤다.'),
('2/weather_4.png::en::ja','A','인용부호가 없는 시간대별 예보 명칭을 다른 언어의 같은 절과 대응했다.'),
('6/sport_8.jpg::en::zh','D','화면의 지표 제목인 운동을 새로 대응했다. 일반 묘사로도 볼 수 있어 추가분을 뺀 민감도 분석을 함께 제공한다.')]
def photos():
    with (OUT/'media.csv').open('w',encoding='utf8',newline='')as stream:
        w=csv.writer(stream,lineterminator='\n')
        w.writerow('parallel_id locale asset image_sha256 width height'.split())
        n=0
        for r in contents(N/'work/sources.jsonl'):
            assert '..'not in Path(r['asset']).parts and not Path(r['asset']).is_absolute()
            w.writerow([r['id'],r['l'],r['asset'],r['sha'],*r['wh']])
            n+=1
        assert n==2196
def example(ids,partial):
    source=PARTIAL if partial else PROOF
    root=PARTIAL if partial else FINAL
    keep={}
    class Lookup:
        def write(self,line):
            obj=json.loads(line)
            if obj['key']in ids:keep[obj['key']]=obj
    proof(source,root,Lookup())
    a={r['pair_id']:r for r in contents(root/'audit.jsonl')if r['pair_id'] in ids}
    return a,keep
def field(v,c):
    return '—'if not v else v[c]
def label(v):
    return html.escape(str(v),quote=False).replace('|','&#124;').replace('\n','<br>')
def render(a,db,part):
    s=['# 화면과 원문으로 확인하는 명칭 대응','',
       '아래 방향은 지시서의 오류 사례, 보존해야 하는 반례, 전수 검사에서 찾은 추가 유형으로 정했다. 모델이 맞힌 사례와 틀린 사례의 비율을 추정하는 표본으로 쓸 수 없다. 영어·일본어 등 실제 언어는 각 키의 마지막 두 칸을 질문 → 화면 순으로 읽는다. 번호는 원문 배열의 0부터 센 위치다.',
       '', '각 표의 셀은 MCQ의 해당 필드 전체다. R은 병렬 QA 명칭, T는 화면 없이 번역한 명칭, C는 반대 조합이다. 긴 문구, 화면 원본, 패치 이유는 README의 cases.py로 다시 확인할 수 있다. 교정으로 변하지 않은 정상 대조와 입력을 고쳤더라도 주 분석에 넣을 수 없는 사례를 함께 싣는다.','']
    for p,f,note in EXAMPLES:
        k='rel::'+p
        z=a[k];obj=db[k]
        before=obj['old'];after=obj['new']
        q='본문'if f==Q else '보기 '+f
        s.extend([f"## {z['i']} · {k}",'',f"{note} ({q}, {z['category']}, {z['status_v2']})",'',
          '| 조건 | 기존 | 교정 |','|---|---|---|'])
        for c in 'ORCTF':
            if not before.get(c) and not after.get(c):continue
            b=field(before.get(c),f);e=field(after.get(c),f)
            s.append('| '+' | '.join(map(label,[c,b,e if b!=e else '동일']))+' |')
        s.extend(['',f"문항 근거는 items24.jsonl {z['i']+1}행, 화면 판정은 source_checks.csv {', '.join(map(str,z['source_checks_lines']))}번 레코드에 있다. " +
           ('패치 번호는 '+', '.join(map(str,z['patch_lines']))+'이다.' if z['patch_lines'] else '명칭 구간 패치 없음.'),''])
    ((PARTIAL if part else FINAL)/'CASES_KO.md').write_text('\n'.join(s))
def main():
    p=argparse.ArgumentParser()
    p.add_argument('pair',nargs='?')
    p.add_argument('--examples',action='store_true')
    p.add_argument('--images',action='store_true')
    p.add_argument('--show-key',action='store_true')
    p.add_argument('--model')
    p.add_argument('--partial',action='store_true')
    p.add_argument('--media-index',action='store_true',help='export relative names and digests only')
    o=p.parse_args()
    if o.media_index:photos()
    if not o.examples and not o.pair:p.error('specify a pair ID or --examples')
    ids=['rel::'+e[0]for e in EXAMPLES] if o.examples else []
    if o.pair:ids.append(o.pair)
    a,db=example(set(ids),o.partial)
    if o.examples:render(a,db,o.partial)
    if not o.pair:return
    key=o.pair
    if key not in a:raise SystemExit('Unknown REL pair')
    case=a[key]
    name,q,g=key.rsplit('::',2)
    b=next(row for row in contents((PARTIAL if o.partial else FINAL)/'items24.jsonl')if row['parallel_id']==name)
    assets={(v['parallel_id'],v['locale']):v for v in rows(OUT/'media.csv')}
    print('\n',key,'#',case['i'],case['category'])
    for l in dict.fromkeys((q,g)):
        im=assets[name,l];path=N.parent/'01_code/data/raw/mpr_gui_bench/images'/im['asset']
        if o.images:assert filehash(path)==im['image_sha256']
        print(l,im['width'],im['height'],im['asset'],im['image_sha256'])
        for f,field_specs in b['locales'][l]['fields'].items():
            print(f,field_specs['outside_spans'],field_specs['ordered_spans'])
    if key in db:
        for t in ('O','F','R','C','T','R_stem','R_opts','RT','TR'):
            x=db[key]['old'].get(t);y=db[key]['new'].get(t)
            if not x and not y:continue
            if x:print('prior',t,combine(x))
            if y:print('after',t,combine(y)if x!=y else '=')
    else:print('Unavailable manual construction')
    if o.show_key:
        print('Original, reviewed',case['answer'],case['status_v2'])
        print('Evidence',case['source_checks_lines'],'Patch',case['patch_lines'])
    if o.model:
        if not o.show_key:raise SystemExit('Solver inspection requires --show-key')
        if o.partial or not re.fullmatch('[a-z0-9_]+',o.model):raise SystemExit('Use a complete audited model')
        m=o.model
        matches=[r for r in contents(PROOF/'slots.jsonl.gz')if r[0]==key]
        need={j for _,_,s,_ in matches for row in s[:2]for j in row}
        lab={j:label for j,label,*_ in contents(PROOF/(m+'_panel.jsonl.gz'))if j in need}
        for _,study,v,_ in matches:
            for i,cols in enumerate(v[:2]):print('paired_B200',study,'v'+str(i+1),[(j,lab.get(j))for j in cols])
        bridge=PROOF/(m+'_bridge24.jsonl.gz')
        if bridge.exists():
            for r in contents(bridge):
                if r['id']==key:print('source O RR RT TR TT',[(k,d[0])for k,d in r['v'].items()])
if __name__=='__main__':main()
