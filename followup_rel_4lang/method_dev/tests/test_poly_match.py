import unittest
import numpy as np
from followup_rel_4lang.method_dev.heldout_followup import poly_match as m


class Matching(unittest.TestCase):
    def test_alignment(self):
        table=m.align_fields([dict(name="Cats",value=2)],[dict(name="Chats",value=2)])
        self.assertEqual(table["cats"],{"Chats"})
        with self.assertRaises(AssertionError):
            m.align_fields({"values":[1,2]},{"values":[2,1]})

    def row(self,name,score):
        source=dict(id="1",item="cat",lang="en",question="Which Cats group?")
        vec={"Cats":np.array([1.,0.]),"Cats group":np.array([1.,0.]),
             "Chats":np.array([1.,0.]),"Chiens":np.array([score,0.])}
        return m.diagnose(source,dict(lang="fr"),{"Cats":"Chats"},
                          m.w.inventory_labels(["Chats","Chiens"]),[name],vec,"chart")

    def test_boundary(self):
        row=self.row("Cats group",.1)
        self.assertEqual(row["stem"],"Which Chats?")
        self.assertEqual(m.measures([row])["boundary_correct"],1)
        self.assertEqual(m.measures([row])["exact_correct"],0)

    def test_abstain(self):
        row=self.row("Cats",.98)
        self.assertEqual(row["edits"],{})
        self.assertEqual(row["no_margin"],{"Cats":"Chats"})
        self.assertEqual(m.measures([row])["gap_good"],1)
