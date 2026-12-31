"""Outcome-independent source adjudication. Item numbers resolve only through the frozen PID index."""
from base import *
INDEX=read(N/'source_index.json')
# A bad source locale invalidates either side of a crossed comparison. A question
# whose geometry has no admissible choice invalidates the whole item.
RULES={
14:('ja','Q','The Japanese quoted About My Files is the top title, not the central application label above Version.'),
22:('*','Q','Currency suggestions change by country. First row is AUD in EN and CAD in FR versus EUR in ZH/RU/JA/TH. Same B does not identify a common first row.'),
23:('zh ru th fr','Q','Spaces above Monetization vs chat, jobs or bookmarks on cropped menus. Only EN and JA expose Lists directly above Spaces.'),
33:('zh','AC','To/From fields exchange A and C. Subject stays D.'),
36:('fr','QABCD','FR names are Japanese, FR and JA assets are byte-identical.'),
48:('zh fr ja','AC','Call me back and I will call are exchanged. The penultimate response is C in these menus.'),
62:('zh ru th','QABCD','ZH screenshot is a profile, TH a different settings tree, RU screenshot and options in French.'),
79:('ru','BD','Emergency Contacts above Block Caller is D in RU. Create New Contact is B.'),
80:('zh','AD','A is Copy, D Print, reversed in other locales.'),
84:('th','AB','The upper truncated capacity label and warning below the bar are inverted in the Thai premise of option B.'),
104:('zh','AD','Macro and Sticker reversed. Pano immediately below Movie is B in all six images.'),
109:('zh','Q','摘要 labels the Summary back control. The Sessions header reads 训练与练习.'),
113:('th','Q','The TH screenshot is the exact FR asset and quotes French text.'),
128:('ru zh','BCD','Hail in B vs Fog. RU has Smog in C rather than the Descriptions entry.'),
138:('th','ABC','All day, Reminders, Repeat cycle. The field after To is Repeat at C.'),
140:('ru zh','BC','Deactivate replaced by duplicate password or subtitle, the RU choices B/C are identical.'),
152:('th','D','Wallpaper replaces Display and Brightness in D.'),
195:('th','Q','TH menu lacks Scan Text. The anchor is Scan Documents, followed by Choose Photo or Video.'),
196:('th','QA','Highways and tolls switched between anchor and choice A in the two driving switches.'),
227:('th','QA','All day instead of Repeat in the question, Repeat instead of Alert in A.'),
233:('zh','CD','The two choices for Greeting point to Play in Chinese. Distinct controls on the screen.'),
238:('fr th','ABCD','Seven bars Jun 7–13, tallest is Mon Jun 9, third from left. Monday is C in FR/TH, A elsewhere.'),
244:('zh','B','Show more data replaces Back. Different positions on the same chart.'),
251:('zh','Q','Deep focus instead of Current Allow List. The headings occupy different lines.'),
276:('*','Q','Edit occupies the top right corner. The date is lower left and no listed element is directly to its right.'),
286:('fr','D','A header for all holiday rentals replaces the Bungalows label inside the image.'),
288:('th','QAB','Alarm (third) is replaced by Call (first) in the stem and by Alarm in B. The item below Call is Message at A.'),
301:('zh','BCD','Select Notes omitted, View Attachments moves to B. Both C and D say Default (Date Edited).'),
309:('th','CD','Duplicate missing. Hide Grid in C and Export as PDF in D.'),
319:('ja','BCD','Three empty icon strings, choices B, C, D identical.'),
362:('ja','BC','Two empty labels inside the Japanese button and icon choices.')}
# No modifications inferred from scores, OCR, translations or isolated lexical differences.
PENDING={
40:('ja','Q','Library section phrasing and non-unique edit placement'),
46:('th','A','portrait mode alias'),
49:('*','QABCD','Which of multiple vertically true alternatives is intended'),
73:('ja fr th','B','Browse vs Discover official label'),
76:('th','D','Radar vs alert ringtone'),
95:('ru','QABCD','Notes and Notices'),
108:('fr','QB','Both say air quality, visible suffix belongs to partially occluded map heading'),
120:('th','A','Alarm wording'),
128:('fr ja','BD','Fog, smoke and haze terminology'),
132:('th ja zh','Q','Achievement names and grade'),
135:('th','C','Long localized statement'),
164:('ru','B','Short period label'),
212:('ru','Q','Notices vs Notes'),
225:('zh','B','Portable hotspot alias'),
230:('ru','D','Security Scan alias'),
244:('*','Q','Checkmark appears below heading on multiple screenshots'),
253:('zh th','QB','Alarm duration vs auto-silence'),
269:('*','ABCD','Ringtone inventory and order differ by locale'),
303:('th','D','Header fragment paraphrased'),
324:('ja','D','Plant vs Start'),
347:('ja','Q','Quoted generic add control'),
365:('*','Q','Share vs menu direction and icon interpretation')}
# Corrections ONLY for literal original monolingual QA or same-locale-index comparison after a screen check.
# Cross-locale invalid comparisons remain excluded. arm-specific relabelling is prohibited.
NEW_KEYS={(104,l):'B' for l in L}
NEW_KEYS.update({(79,'ru'):'D',(138,'th'):'C',(238,'fr'):'C',(238,'th'):'C',(195,'th'):'D',(288,'th'):'A',
                 (22,'fr'):'C',**{(48,l):'C' for l in ['fr','ja','zh']}})
# Additional blind review based on the older translation audit and identical whole QA strings.
RULES.update({
77:('th','C','Sync with another account changes to importing from another device.'),
228:('ru th','QABCD','Russian QA copied verbatim from English. Thai D identifies SIM messages, distinct from the service center number.'),
282:('ru','D','Provision is the start of an information sharing row. Does not identify Privacy.'),
60:('ru','Q','Whole stem copied in English.'),
89:('th','Q','Whole stem copied in English.'),
165:('ru','Q','Whole stem copied in English.'),
281:('ru','Q','Whole stem copied in English.'),
285:('ja','Q','Whole stem copied in English.'),
318:('th','Q','Whole stem copied in English.')})
PENDING.update({
6:('th','D','China label also has a Thai classifier'),
20:('ru','D','Badge vs icons'),
67:('*','BC','Storage line and generic descriptions'),
68:('zh','Q','Back vs no ringtone'),
88:('*','D','Whole option label includes text'),
97:('*','C','Whole option label includes button'),
169:('zh','Q','Localized achievement'),
211:('zh','A','Enter vs instruction'),
286:('ru','D','Category vs property type')})
def intersects(rule,q,g):
    return rule[0]=='*' or bool({q,g}.intersection(rule[0].split()))
def invalid(i,q,g):return i in RULES and intersects(RULES[i],q,g)
def pending(i,q,g):return i in PENDING and intersects(PENDING[i],q,g)
def corrected(i,lang,old):return NEW_KEYS.get((i,lang),old)
def adjudicate():
    m=origin()
    screen=pics()
    orig={(r['i'],r['l']):r['gold'] for r in objs(X/'keys.jsonl')}
    out=[]
    for label,d in [('exclude',RULES),('unresolved',PENDING)]:
        for i,(langs,f,why) in d.items():
            for l in L if langs=='*' else langs.split():
                r=screen[INDEX[i],l]
                out.append(dict(parallel_id=INDEX[i],locale=l,fields=f,decision=label,reason=why,
                           source_hash=r['key_sha'],screen_hash=r['sha'],reviewer='Codex',version='2.1'))
    writecsv(N/'source_decisions.csv',out)
    writecsv(N/'gold_overlay.csv',[dict(parallel_id=INDEX[i],locale=l,original=orig[i,l],v2=k,
          label=m[i]['fields'][l][k],scope='diagonal original, or same source key if equivalent',screen_hash=screen[INDEX[i],l]['sha'],evidence=RULES[i][2])
          for (i,l),k in NEW_KEYS.items()])
    assert all(orig[i,l]!=k for (i,l),k in NEW_KEYS.items())
if __name__=='__main__':adjudicate()
