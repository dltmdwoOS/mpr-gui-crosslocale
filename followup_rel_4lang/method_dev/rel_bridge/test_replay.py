"""CPU checks without producing any solver outputs in the study directory."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from .analyze import mcq, references, report
from .estimates import source_effects
from .models import IV, QW, WORK
from .protocol import score
from .queue import digest, plan_batches, reassemble, rows_for


class TestReplay(unittest.TestCase):
    def test_geometry(self):
        row={'image_size':[500,250],'gt_bbox':[50,25,150,75]}
        for raw in ['(100, 100)','(300,300)']:
            self.assertTrue(score('pilot_point',raw,row)['point_in_gt_box'])
        for raw in ['(999, 0)','[[100, 100, 300, 300]]','(300,300) (300,300)','(300,3000)']:
            self.assertFalse(score('pilot_point',raw,row)['point_in_gt_box'])
        self.assertEqual(score('pilot_box','label[[100,100,300,300]]',row)['iou'],1.0)
        for raw in ['[[1,2,3,1001]]','[[1,2,1,3]]','[[1,2,3,4],[5,6,7,8]]']:
            self.assertFalse(score('pilot_box',raw,row)['valid_output'])

    def test_interaction(self):
        # O, RR, RT, TR, TT. The first three examples isolate the two main effects and the interaction.
        x=np.array([[0,1,1,0,0],[0,1,0,1,0],[0,1,0,0,0]])
        d=source_effects(x)
        self.assertEqual(d['stem'].tolist(),[1,0,.5])
        self.assertEqual(d['options'].tolist(),[0,1,.5])
        self.assertEqual(d['interaction'].tolist(),[0,0,1])

    def test_replay(self):
        dev=rows_for('scope')
        q,_,opt=references(rows_for('ground'),dev)
        self.assertEqual(q['all']['ground_by_mcq_00_01_10_11'][1],[61,44,8,141])
        output=dict(ground={QW:q},scope={QW:opt},factorial={},inferences=0,protocol='test')
        for stage,expected in [('factorial',14637),('scope',9136)]:
            rows=rows_for(stage)
            jobs,aliases,old=plan_batches(stage,rows)
            self.assertEqual(sum(map(len,jobs)),expected)
            with TemporaryDirectory(dir=WORK) as d:
                with closing(sqlite3.connect(Path(d)/'predictions.sqlite')) as db:
                    db.execute('CREATE TABLE batches(n INTEGER PRIMARY KEY, key TEXT, answers TEXT)')
                    for j,batch in enumerate(jobs):
                        dummy=[{'raw':'ABCD'[n%4],'first':'A'} for n in range(len(batch))]
                        db.execute('INSERT INTO batches VALUES (?,?,?)',(j,digest(rows,batch),json.dumps(dummy)))
                    db.commit()
                    answers=reassemble(stage,rows,Path(d))
                    for (i,a),(k,b) in aliases.items():
                        self.assertEqual(answers[i][a]['label'],answers[k][b]['label'])
                    for (i,a),v in old.items():
                        self.assertEqual(answers[i][a],v)
                    output[stage][IV]=mcq(stage,IV,rows,answers)
                    db.execute("UPDATE batches SET key='incorrect' WHERE n=0")
                    db.commit()
                    with self.assertRaises(AssertionError):
                        reassemble(stage,rows,Path(d))
        self.assertIn('4,174',report(output))


if __name__=='__main__':
    unittest.main()
