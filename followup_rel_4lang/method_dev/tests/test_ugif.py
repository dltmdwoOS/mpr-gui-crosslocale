"""Offline checks for the derived task, parser, frozen rewrite and paired analysis."""
import unittest

import numpy as np

from followup_rel_4lang.method_dev.heldout_followup.ugif import data, run


class TestUGIF(unittest.TestCase):
    def setUp(self):
        nodes, elements = [], []
        for i in range(7):
            y = 100 + 100*i
            name = "Setting " + chr(97+i)
            nodes.append(f'<node text="{name}" resource-id="id/title" bounds="[10,{y}][90,{y+50}]"/>')
            elements.append(dict(uiStr=name,uiBbox=[10,y,90,y+50],uiStrI18n={"fr":"Option "+chr(97+i)}))
        nodes.append('<node text="" content-desc="Hidden" bounds="[10,820][90,850]"/>')
        elements.append(dict(uiStr="Hidden",uiBbox=[10,820,90,850]))
        screen = dict(uiXml="<hierarchy>"+"".join(nodes)+"</hierarchy>",uiElements=elements)
        (_,column), = data.columns(screen,(100,1000))
        self.assertEqual(len(column),7)
        self.rows = list(data.questions("list",column,dict(elements=column,image_sha256="test",image_path="test.png")))

    def test_inputs(self):
        self.assertEqual(len(self.rows),6)
        for r in self.rows:
            data.verify(r)
            self.assertEqual(run.p.quoted(r["question_stem"]),r["source"] if r["quoted"] else [])
            with self.assertRaises(ValueError):
                data.verify(dict(r,gold_answer="Z"))

    def test_end_to_end(self):
        prepared = []
        for r in self.rows:
            vec = {}
            for i,(s,t) in enumerate(zip(r["source"],r["target"])):
                vec[s] = vec[t] = np.eye(2)[i]
            rec = dict(extract=dict(referents=r["source"],parse_failed=False),
                       translation=dict(strings=r["target"],failed=False))
            item = run.edits(r,rec,run.w.inventory_labels(r["target"]),vec)
            self.assertEqual(item["texts"]["proposed"],r["reference"])
            self.assertEqual(item["texts"]["translation"],r["reference"])
            self.assertEqual(item["texts"]["quoted"],r["reference"] if r["quoted"] else r["question_stem"])
            self.assertEqual(item["diagnostics"]["correct"],len(r["target"]))
            prepared.append(item)
        jobs,refs = run.batches(prepared)
        self.assertEqual({len(batch) for batch in jobs.values()},{2,4})
        fake = {k:[dict(input_id=x["input_id"],response=x["gold_label"]) for x in batch]
                for k,batch in jobs.items()}
        k,j = refs[prepared[0]["id"],"original"]
        fake[k][j]["response"] = "?"
        result,_ = run.summarize(prepared,fake,refs)
        self.assertEqual(result["all"]["unparsed"]["original"],1)
        self.assertEqual(result["all"]["recovery_regression"]["V1-O"],[1,0])
        self.assertEqual(result["all"]["n_screens"],1)
        self.assertEqual(result["all"]["n_pairs"],6)

    def test_parse_fallback(self):
        tr = run.translate(lambda *args:["oops"],self.rows[0],["x"])
        self.assertTrue(tr["failed"])
        self.assertEqual(tr["strings"],["x"])
        self.assertEqual(len(tr["raw"]),2)

    def test_stage_resume(self):
        from contextlib import nullcontext, redirect_stdout
        from unittest.mock import patch
        from types import SimpleNamespace
        from pathlib import Path
        import tempfile
        import io

        import json
        rows = json.loads(json.dumps(self.rows))
        jobs = {run.p.ocr_key(rows[0]):{"image_path":"test.png"}}
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp, redirect_stdout(io.StringIO()):
            out = Path(tmp)
            run.a.write_json(out/"dataset.json",{})
            with patch.object(run,"OUT",out), patch.object(run,"load",return_value=(rows,jobs)), patch.object(run,"build"):
                run.init()
                with run.p.journal(out) as db:
                    run.p.save(db,"ocr",{k:dict(status="empty",visible_strings=[]) for k in jobs})
                def predict(batch):
                    return [SimpleNamespace(raw_output="A",output_token_count=1) for _ in batch]
                def generate(prompts,cap):
                    return ['{"referents":[]}']*len(prompts)
                with (patch.object(run.b,"check_space"), patch.object(run,"checkpoint",return_value=nullcontext("fake")),
                      patch.object(run,"text_generator",return_value=generate),
                      patch.object(run.p,"vectors",side_effect=lambda a,b,texts,d:{t:np.ones(2) for t in texts}),
                      patch.object(run,"solver_predictor",return_value=predict) as loader,
                      patch.object(run.prev,"hardware_metadata",return_value={})):
                    run.language()
                    run.finish()
                    for model in run.MODELS:
                        run.solve(model)
                        run.solve(model)
                        run.score(model)
                        self.assertTrue((out/model/"results.json").is_file())
                    self.assertEqual(loader.call_count,2)
