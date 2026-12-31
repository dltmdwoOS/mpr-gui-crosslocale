"""Regression tests use fixed positive AND negative examples, no accuracy-based assertion."""
from base import *
from correct import apply,render
from build import setv,cross
from layout import lock,invalid,corrected
from solver import batches,validate,init,record,old
from collections import Counter
import unittest,sqlite3,copy
class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lock()
        cls.before=list(objs(X/'map1'))
        cls.patches=list(objs(N/'patches.jsonl'))
        cls.new=apply(cls.before,cls.patches)
        cls.by={pid(r)[5:]:r for r in cls.new}
    def test_guard(self):
        self.assertEqual(self.before,apply(self.new,self.patches,undo=True))
        self.assertEqual(self.new,apply(self.before[::-1],self.patches)[::-1])
        self.assertRaises(AssertionError,apply,self.new,self.patches)
        self.assertRaises(AssertionError,apply,self.before,[dict(self.patches[0],source_hash='x')])
        self.assertRaises(AssertionError,apply,self.before,self.patches*2)
    def test_subjects(self):
        r=self.by['3/clock_6.jpg']
        d=setv(r,'en','ja')
        self.assertEqual(d['R'][Q],"Where is the 'OK' button located relative to the 'キャンセル' button?")
        self.assertEqual(d['C'][Q],'「Cancel」ボタンに対して「OK」ボタンはどこにありますか？')
        self.assertEqual(d['R'],setv(r,'ja','en')['C'])
        self.assertEqual(d['C'],setv(r,'ja','en')['R'])
        self.assertIn("'最近削除した項目' folder located in relation to '未開封メッセージ'",render(self.by['6/message_1.jpg'],'en','ja')[Q])
        self.assertIn('"キャンセル無料" tab in relation to the "並べ替え" and "絞り込み"',render(self.by['1/booking_5.jpg'],'en','ja')[Q])
        self.assertTrue(invalid(36,'fr','ja'))
    def test_options(self):
        r=self.by['5/file_7.jpg']
        for l,t in [('zh','The "前往" button for "微信专清"'),('ja','The "実行" button for "WeChat クリーナー"')]:
            out=render(r,'en',l)
            self.assertEqual(out['A'],t)
            self.assertNotEqual(out['A'],out['D'])
        r=self.by['5/file_3.jpg']
        self.assertIn('"云空间已满，无法上传新内容" text in the "我的云空间" section',render(r,'en','zh')['B'])
        self.assertIn('「My cloud storage」セクションの「Cloud storage is full」',render(r,'ja','en')['B'])
        self.assertIn("'…思い出をつくりましょう' in the '旅して心に残る思い出をつくりましょう'",render(self.by['1/booking_4.jpg'],'en','ja')['D'])
    def test_ranges(self):
        r=self.by['2/calendar_5.png']
        self.assertIn('Delete Event',render(r,'fr','en')['A'])
        self.assertNotIn('événement',render(r,'fr','en')['A'])
        self.assertEqual(r['spans']['fr']['A'][0]['text'],"Supprimer l'événement")
        self.assertIn("Nuit d'été",[s['text'] for s in self.by['3/clock_7.jpg']['spans']['fr'][Q]])
        self.assertEqual(self.before[238],self.new[238])
        for l in ('th','fr'):
            self.assertTrue(invalid(238,'en',l) and invalid(238,l,'en'))
            self.assertEqual(corrected(238,l,'A'),'C')
        self.assertFalse(invalid(238,'en','zh'))
    def test_preserve(self):
        for i in (287,210,348):self.assertEqual(self.before[i],self.new[i])
        out=render(self.new[210],'zh','en')
        self.assertIn('Sound',out[Q])
        self.assertIn('Ringtones',out['C'])
        self.assertIn('1x button located relative to the 自然光',render(self.new[287],'en','ja')[Q])
        self.assertIn('0.90KM compared to the activity labeled スイミング（プール） with 375M',render(self.new[348],'en','ja')[Q])
    def test_resume(self):
        rows=[dict(id=str(i),sha256='secret-free-test',texts=dict(O='a',R='a',T='b')) for i in range(8)]
        b,a=batches(rows,'ORT')
        self.assertEqual(len(a),8)
        db=sqlite3.connect(':memory:')
        init(db)
        keys=list(range(len(b)))
        for j in keys:
            self.assertEqual(validate(db,'q',keys,rows,b),j)
            record(db,'q',j,old.digest(rows,b[j]),[], 'test')
        self.assertEqual(validate(db,'q',keys,rows,b),len(b))
        rows[1]['texts']['T']='c'
        self.assertRaises(AssertionError,validate,db,'q',keys,rows,b)
        rows[2]['texts']['R']='b'
        self.assertEqual(len(batches(rows,'ORT')[1]),8)
        rows[2]['texts']['R']='c'
        self.assertEqual(len(batches(rows,'ORT')[1]),7)
        rows[2]['texts']['R']='a'
        self.assertEqual(batches(rows,'ORT'),(b,a))
        db.close()
if __name__=='__main__':unittest.main()
