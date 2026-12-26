"""CPU-only invariants for structured-label recall."""
import unittest
from followup_rel_4lang.method_dev.heldout_followup import poly_extract as pe


class PolyPilot(unittest.TestCase):
    def test_labels(self):
        doc = {"chart_data":[{"Stage":"A &amp; B","Value":100},{"Stage":"B","Value":"2019"}],
               "texts":{"title":"Company","legend_labels":["North","NORTH"],"category_labels":None}}
        labels = pe.candidates(doc)
        self.assertNotIn("2019",labels)
        self.assertNotIn("Company",labels)
        row = dict(question="North in A & B or Northwestern? North.",lang="en")
        self.assertEqual(pe.references(row,labels),["North","A & B"])

    def test_scripts(self):
        self.assertEqual(pe.references(dict(question="小売業の値は？",lang="ja"),["小売"]),["小売"])
        self.assertEqual(pe.references(dict(question="se termine",lang="fr"),["SE"]),[])

    def test_unit(self):
        x=pe.metrics([dict(refs=["foo","foo","bar"],names=["foo","other"]),
                      dict(refs=[],names=["extra"])])
        self.assertEqual((x["positive"],x["hits"],x["needed"],x["all_found"]),(1,1,2,0))
        self.assertEqual(x["recall"],50)
