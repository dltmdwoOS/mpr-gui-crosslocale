import unittest
import numpy as np
from PIL import Image
from followup_rel_4lang.method_dev.heldout_followup.review_external import build_text, translate, visible_bbox, checked_path, image_name
from followup_rel_4lang.method_dev.heldout_followup.review_solver import evaluate, hit, parse, zoom


class Transfer(unittest.TestCase):
    def test_partial_annotation(self):
        r = dict(file="desktop/Yuque/46.png", size=[2160,1380], bbox=[2120,362,2141,1394])
        visible = visible_bbox(r)
        self.assertEqual(visible, [2120,362,2141,1380])
        self.assertEqual(r["bbox"][-1], 1394)
        for point in ([.99,1], [.99,.25], [0,0], [1,1], None):
            self.assertEqual(hit(point,r), hit(point,dict(r,bbox=visible)))
        self.assertEqual(visible_bbox(dict(r,bbox=[-1,-1,10,15])), [0,0,10,15])
        for bad in ([10,0,10,4], [2160,1,3000,20], [1,2,float("nan"),4]):
            with self.assertRaises(ValueError):
                visible_bbox(dict(r,bbox=bad))

    def test_cache_boundary(self):
        for name in ("../46.png", "/46.png", "desktop/../../46.png"):
            with self.assertRaises(ValueError):
                image_name(name)
        with self.assertRaises(ValueError):
            checked_path("/home/jovyan/seungjae/.cache")

    def test_text(self):
        row = dict(question_stem='Find "Search".', matched="找到搜索", source_language="en", gui_language="zh")
        v = {k:np.array(x) for k,x in {"Search":[1.,0.],"搜索":[.99,.1],"首页":[0.,1.]}.items()}
        x = build_text(row,["Search"],["搜寻"],{"搜索":"搜索","首页":"首页"},v,"寻找搜索")
        self.assertEqual(x["proposed"],'Find "搜索".')
        self.assertEqual(x["quoted"],x["proposed"])
        self.assertEqual(x["translate_test_en"],row["question_stem"])
        self.assertEqual(x["full_gui"],"寻找搜索")
        self.assertEqual(x["translation"],'Find "搜寻".')
        self.assertTrue(translate(lambda *a:["{}"],row,["Search"])["failed"])
        v["首页"] = np.array([.95,.15])
        self.assertEqual(build_text(row,["Search"],["搜寻"],{"搜索":"搜索","首页":"首页"},v,"寻找搜索")["proposed"],row["question_stem"])

    def test_zoom(self):
        image=Image.new("RGB",(2048,2048))
        calls=[]
        def ask(im):
            calls.append(im.size)
            return [.5,.5]
        self.assertEqual(zoom(image,[.25,.25],ask),[.25,.25])
        self.assertEqual(calls,[(1024,1024)]*5+[(768,768)])
        self.assertEqual(zoom(image,[.99,.99],ask),[.75,.75])
        self.assertEqual(zoom(image,[.5,.5],lambda im:None),[.5,.5])

    def test_invalid(self):
        for bad in ["[1001,0]","[true,0]","NaN","[1,2,3]","[1,2] ok"]:
            self.assertIsNone(parse(bad))
        r=dict(size=[500,300],bbox=[249,149,251,151],
               texts=dict.fromkeys(["original","matched","proposed","quoted","translation","ocr","full_gui","translate_test_en"],"Test"))
        self.assertEqual(hit(None,r),0)
        x=evaluate(r,Image.new("RGB",r["size"]),lambda im,t:"[500,500]")
        self.assertEqual(x["correct"],[1]*9)
        self.assertEqual(len(x["raw"]["zoomclick"]),4)
