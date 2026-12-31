"""CPU regressions. No correctness direction is required of an experimental result."""
from base import *
import unittest, sqlite3,copy
import compile24,bridge24,revise,panel_replay,solver,paired,translate24
from build import stems,cross, FIVE,dup
from followup_rel_4lang.method_dev.rel_bridge.estimates import contrasts
import numpy as np
import permutation24 as pr
import topup
class Revision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        revise.lock()
        topup.lock()
        cls.old,cls.pre,cls.edge,cls.new=compile24.maps()
        cls.patch=list(objs(topup.FINAL/'patches.jsonl'))
    def test_inverse(self):
        self.assertEqual(list(objs(revise.Y/'mappings_v2.jsonl')),revise.change(self.old,self.patch[:189]))
        self.assertEqual(self.new,revise.change(self.old,self.patch))
        self.assertEqual(self.old,revise.change(self.new,self.patch,True))
        self.assertRaises(AssertionError,revise.change,self.new,self.patch)
        op=self.patch[-1]
        self.assertRaises(AssertionError,revise.change,self.old,[dict(op,source_hash='bad')])
        self.assertRaises(AssertionError,revise.change,self.old,[dict(op,evidence=dict(op['evidence'],screen_sha='bad'))])
    def test_labels(self):
        self.assertEqual(compile24.rejoin(self.new[38],'ja','en')[Q].count('Add to Maps'),1)
        self.assertNotIn('に追加',compile24.rejoin(self.new[38],'ja','en')[Q])
        self.assertEqual(compile24.rejoin(self.new[57],'fr','en')['B'],'Conversation view')
        self.assertEqual(compile24.rejoin(self.new[106],'en','fr')['C'],'Vidéos "J\'aime"')
        self.assertNotIn('Album',self.new[94]['spans']['fr']['A'][0]['text'])
        self.assertEqual(compile24.rejoin(self.new[211],'en','ja')['A'],'Enterキーをタップしてサブタスクを作成します text')
        self.assertEqual(compile24.rejoin(self.new[97],'en','ja')['C'],'開始 button')
        self.assertEqual(compile24.rejoin(self.new[88],'en','fr')['D'],'Filtrer les enregistrements text')
        self.assertEqual(self.old[287],self.new[287])
        self.assertEqual(compile24.rejoin(self.new[40],'en','ja')[Q],
            'What is the position of the "編集" option relative to the "保存済み" section in the ライブラリ menu on the interface?')
        en=self.new[167]
        self.assertEqual(revise.names(en,'en'),revise.names(self.old[167],'en'))
        self.assertIn('槲寄生花环',compile24.rejoin(en,'en','zh')['C'])
        z=self.new[134]['spans']['zh'][Q]
        self.assertLess(z[2]['start'],z[0]['start'])
        self.assertEqual(z[2]['ref_id'],Q+':2')
    def test_unquoted(self):
        self.assertEqual(compile24.rejoin(self.new[344],'en','ja')['D'],'The 日別の概要 section')
        self.assertEqual(compile24.rejoin(self.new[239],'en','ru')['A'],'The Почасовой прогноз')
        self.assertEqual(compile24.rejoin(self.new[11],'en','ja')['A'],'ムーブ graph')
        self.assertEqual(compile24.rejoin(self.new[11],'en','ja')['D'],'エクササイズ graph')
        self.assertEqual(compile24.rejoin(self.new[11],'en','ja')['C'],'Calendar icon')
    def test_paired(self):
        self.assertFalse(revise.invalid(5,'zh','ja'))
        self.assertTrue(revise.invalid(5,'th','ja'))
        self.assertTrue(revise.invalid(5,'en','fr'))
        self.assertEqual(revise.corrected(5,'ru','B'),'C')
        self.assertEqual(revise.corrected(269,'th','A'),'B')
        for i in range(366):
            for l in L:
                for g in L:
                    self.assertEqual(revise.invalid(i,l,g),revise.invalid(i,g,l))
                    self.assertFalse(revise.pending(i,l,g) and revise.invalid(i,l,g))
        for (i,l),mapping in revise.PERM.items():
            self.assertTrue(revise.invalid(i,l,'en'))
            self.assertCountEqual(mapping,list('ABCD'))
            a=self.new[i]['fields'][l]
            canon={k:a[pr.to_local(i,l,k)] for k in 'ABCD'}
            self.assertEqual({k:canon[pr.to_canonical(i,l,k)] for k in 'ABCD'},{k:a[k]for k in 'ABCD'})
        self.assertEqual(pr.remap(self.new[33],33,'en','zh')['A'],'收件人 field')
        self.assertEqual(pr.remap(self.new[138],138,'en','th')['A'],'ทำซ้ำ')
        self.assertEqual(pr.remap(self.new[79],79,'ru','en')['D'],'Add to Emergency Contacts')
        self.assertEqual(pr.remap(self.new[80],80,'en','zh')['D'],'拷贝')
        self.assertEqual(revise.PERM[138,'th'],'CABD')
    def test_mapping_variations(self):
        orig=dict(O='o',RR='r',RT='r',TR='t',TT='t')
        rows=[dict(id='k',sha256='h',texts=orig)]
        jobs,aliases=solver.batches(rows)
        existing={('k',a):('base','k',aliases.get((0,a),(0,a))[1]) for a in FIVE}
        frames={'new':{'k':dict(O='o',RR='x',RT='y',TR='x',TT='o')}}
        s=bridge24.assign(rows,jobs,aliases,frames,existing)
        self.assertEqual(s.nsets,2)
        self.assertEqual(s.ref['new','k','RR'],s.ref['new','k','TR'])
        self.assertEqual(s.ref['new','k','TT'],s.ref['new','k','O'])
        self.assertNotEqual(s.ref['new','k','RR'],s.ref['new','k','RT'])
        self.assertNotEqual(solver.old.digest(rows,jobs[0]),solver.old.digest(rows,jobs[0][::-1]))
    def test_resume(self):
        with sqlite3.connect(':memory:') as db:
            panel_replay.init(db,'contract-a')
            self.assertRaises(AssertionError,panel_replay.init,db,'contract-b')
            groups=[dict(n=i,digest=sha(str(i)),slots=[i])for i in range(3)]
            for i,r in enumerate(groups):
                self.assertEqual(panel_replay.validate(db,'paired',groups),i)
                panel_replay.record(db,'paired',r,{'rows':[{}]},'test')
            self.assertEqual(panel_replay.validate(db,'paired',groups),3)
            groups[2]['digest']='changed'
            self.assertRaises(AssertionError,panel_replay.validate,db,'paired',groups)
            self.assertRaises(sqlite3.IntegrityError,panel_replay.record,db,'paired',groups[0],{'rows':[{}]},'test')
    def test_cluster(self):
        pids=[revise.INDEX[i//4]for i in range(35)]
        m=np.random.default_rng(278).integers(0,2,(35,5))
        v=paired.source_effects(m)
        for mode,seed in [(True,20261113),(False,20261109)]:
            actual=paired.cluster(pids,v,seed,mode)
            want=contrasts(pids,v,seed=seed,equal=mode)
            for k in v:np.testing.assert_allclose([actual[k][a] for a in ('estimate','lo','hi')],want[k],atol=1e-7)
    def test_population(self):
        partial=not (compile24.output()/'counts.json').exists()
        scope=compile24.universe(partial)
        self.assertEqual(len(scope),13176)
        self.assertEqual(sum(not r['v1'] for r in scope.values()),33)
        self.assertEqual(sum(r['eligible1']for r in scope.values()),10714)
        self.assertEqual(sum(r['eligible2']for r in scope.values()),9566)
        self.assertEqual(sum(bool(r['v1']) and r['v1']['R']!=r['v2']['R']for r in scope.values()),938)
        for k,r in scope.items():
            for v in ('edge','v2'):
                if not r['v1']:continue
                _,q,g=keys(k)
                reverse=scope['::'.join((keys(k)[0],g,q))]
                self.assertEqual(r[v]['C'],reverse[v]['R'])
                for a in 'OF':self.assertEqual(r[v][a],r['v1'][a])
                if 'T' not in r[v] or r[v]['T'] is None:continue
                f=cross(r[v])
                self.assertEqual(f['RT'][Q],f['RR'][Q])
                self.assertEqual(f['TR'][Q],f['TT'][Q])
                self.assertEqual([f['TR'][a]for a in 'ABCD'],[f['RR'][a]for a in 'ABCD'])
        if not partial:
            self.assertEqual(len(translate24.allrows()),620)
            for m in (QW,IV):
                job=bridge24.plan(m)
                self.assertEqual(job.stamp,read(job.dest/'plan.json'))
if __name__=='__main__':unittest.main()
