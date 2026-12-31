"""Additional source evidence, frozen before the first downstream v2 evaluation."""
from base import *
from screen_overlay import INDEX,invalid as invalid2,pending as pending2,corrected as key2,lock as lock2
from decisions import intersects
import sys
FULL={20,28,31,37,44,60,72,73,86,92,93,123,148,188,194,195,203,213,244,267,270,271,283,307,311,314,324,330,334,342,352,355,361}
EXCLUDE={
37:('*','QABC','B is below Project Manager. The preceding Account Manager is absent from choices except FR C. ZH list is empty.'),
60:('*','QABCD','Left neighbor of Video is Night. No option names Night.'),
73:('*','QB','Browse is in the next row below Home. To the right of the house icon is Home itself, missing from A–D.'),
86:('*','QAB','Two side by side buttons at bottom with no centered answer except in FR where Cancel is the bottom button.'),
92:('*','QABCD','Top up data is on the right in the same row as Top up minutes. All options assert a vertical offset.'),
188:('*','QABCD','Aspect ratio title is at the top left. PHOTO button at horizontal center below. Above-left missing.'),
213:('zh fr','Q','Status time in ZH reads 18:00, FR 18:58. Both ask about 16:01.'),
244:('*','QAC','Green check is below Exposure and aligned to its left edge. No listed control on the right on that line.'),
267:('ja','A','向きをロック denotes portrait lock in column 3. The other lock in column 1 is 画面ロック.'),
311:('*','QABCD','Play is below and to the left of the 15 min circle. Neither aligned nor above it. No choice for this.'),
361:('*','QABC','Calculator is the rightmost card. Clock is in the next row on the left. No card to the right.')}
KEYS={(37,'fr'):('C','Gestionnaire de comptes is the row immediately above Chef de projet.'),
      (86,'fr'):('A','Annuler is the last of two stacked buttons.')}
for i,a,why in [
 (267,'B','Location and Dark mode are in column 2. DND is one column to the right.'),
 (270,'B','Step Count occupies the left cell directly above Sessions. Activity Rings is two rows above.'),
 (307,'D','Playback bars mark song 3. The immediately preceding title is 0, followed by 3 then 4.')]:
    KEYS.update({(i,l):(a,why) for l in L})
OPEN={
1:'Title center versus line passing through field boundaries',20:'Badge above Hide, Lock screen farther up in same column',
28:'Sunrise title versus digits and close button at different heights',40:'Two visible Saved labels',
54:'Checkbox versus intervening group header',59:'All files or cloud tile above Videos',61:'Horizontal offset relative to whole row or row title',
76:'Time label versus ringtone on same row',82:'Workspace or editing region',93:'X is not an arrow, Overview centered. Check intended navigation meaning',
123:'Icon alignment with song title, artwork or full row',148:'Checkmark upper right and star lower right',
194:'Variable text and intervening bar before countdown',203:'Phone outline and two small in-banner circles above, checked circle below',
214:'Zoom menu and adjacent canvas',221:'Center of dates versus full strip',303:'Chevron not directly under the right edge of illustration',
324:'Study tag described as language control',352:'Play Store above left, offset by column from Chrome',
355:'Three-dot icon at top right, bottom Calls icon on left. Title versus keypad numeral requires interpretation'}
def invalid(i,q,g):
    return invalid2(i,q,g) or i in EXCLUDE and intersects(EXCLUDE[i],q,g)
def pending(i,q,g):
    return not invalid(i,q,g) and (pending2(i,q,g) or i in OPEN)
def corrected(i,l,v):
    return KEYS.get((i,l),(key2(i,l,v),))[0]
def ledger():
    for r in objs(X/'keys.jsonl'):
        i,l=r['i'],r['l']
        for issue,fields,reason,ans in [
            ('exclude',EXCLUDE[i][1],EXCLUDE[i][2], '') if i in EXCLUDE and intersects(EXCLUDE[i],l,l) else ('',)*4,
            ('unresolved','QABCD',OPEN[i],'') if i in OPEN else ('',)*4,
            ('answer','QABCD',KEYS[i,l][1],KEYS[i,l][0]) if (i,l) in KEYS else ('',)*4]:
            if not issue:continue
            assert r['id']==INDEX[i] and ans!=r['gold']
            yield dict(parallel_id=r['id'],locale=l,fields=fields,reason=reason,decision=issue,original=r['gold'],override=ans,
                       source_hash=r['key_sha'],screen_hash=r['sha'],reviewer='Codex-layout',version='2.3')
def lock(create=False):
    f=N/'layout_changes.csv'
    p=N/'review_v2_3.lock.json'
    if create and not p.exists():writecsv(f,ledger())
    assert list(csvrows(f))==list(ledger())
    d=dict(previous=lock2(),inputs={t:filehash(N/t) for t in ['layout_changes.csv','layout.py','overview.py','LAYOUT_KO.md']})
    if create and not p.exists():save(p,dict(time=now(),chain=d))
    assert read(p)['chain']==d
    return filehash(p)
if __name__=='__main__':print(now(),lock('--init' in sys.argv))
