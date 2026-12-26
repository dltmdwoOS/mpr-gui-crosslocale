import unittest
from followup_rel_4lang.method_dev.heldout_followup.review_rescore import decode


class Scoring(unittest.TestCase):
    def test_recover_single(self):
        self.assertEqual(decode("[20,40]"), ("strict", [.02,.04]))
        self.assertEqual(decode('```json\n[[20,40]]\n```'), ("point", [.02,.04]))
        self.assertEqual(decode('[{"point_2d":[20,40],"label":"a"}]'), ("point", [.02,.04]))
        self.assertEqual(decode('[[10,30,30,50]]'), ("center", [.02,.04]))

    def test_reject(self):
        for raw in ('There are none.', '[[0,0],[1,1]]', '[3,4,1,6]', '[0,0,1001,4]',
                    '[true,2]', '[NaN,3]', 'x [1,2]', '{"bbox_2d":[1,2]}',
                    '{"point_2d":[1,2],"point_2d":[3,4]}'):
            self.assertEqual(decode(raw), ("invalid", None))
