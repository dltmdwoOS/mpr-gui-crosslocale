import unittest
from followup_rel_4lang.method_dev.heldout_followup import poly_v2 as v


class Pilot(unittest.TestCase):
    def test_repeated_item(self):
        d=v.delta([("a",True,False),("a",False,True),("b",False,True)])
        self.assertEqual((d["gain"],d["loss"],d["pp"]),(2,1,33.33))
        self.assertEqual(d["ci"],[0.,100.])

    def test_extra_edit(self):
        h=dict(needed=True,available=True,source="cat",target="chat",kind="exact",aligned=True)
        x=dict(id="test",item="a",dst="fr",hits=[h],edits={"cat":"chat"})
        y=dict(x,edits={"cat":"chat","dog":"chien"})
        d=v.compare([x],[y])
        self.assertEqual(d["full"]["loss"],1)
        self.assertEqual(d["strict"]["loss"],0)

    def test_only_enclosing_fence(self):
        row=dict(lang="en",question="Cats or birds?")
        raw='```json\n{"referents":["Cats","Dogs"]}\n```'
        def replay(text):
            return v.replay(row,dict(calls=[dict(raw_output=text)]*2))
        self.assertEqual(replay(raw)["referents"],["Cats"])
        self.assertTrue(replay("Some text "+raw)["parse_failed"])
