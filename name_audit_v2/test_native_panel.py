"""CPU checks for the last-resort InternVL2.5 pipeline."""
from types import SimpleNamespace
import unittest
import torch
from native_panel import full_question

CFG = dict(model_family='internvl2_5', prompt_profile='fixed',
           generation=dict(do_sample=False, num_beams=1, max_new_tokens=2))
ROWS = [(str(i), 'same', str(i), 'placeholder') for i in range(3)]


class Adapter:
    training = False
    num_image_token = 2
    img_context_token_id = 11

    def __init__(self):
        self.tokenizer = self.model = self
        self.features = None
        self.history = []
        self.noise = False

    def _prepare_images(self, paths):
        assert self.features is None
        return torch.ones(1,2), (1,)

    def extract_feature(self, pixels):
        assert self.features is None
        self.features = pixels+5
        return self.features

    def _build_model_inputs(self, req, profile, sys, counts):
        assert req['gold_label']=='A'
        i=int(req['question_raw'])
        x=torch.tensor([[100+i*self.noise,11,11,9,12,i]])
        return str(i),x,torch.ones_like(x),8,'<end>'

    def _mcq_generation_kwargs(self, config, eos, enabled):
        assert enabled and eos==8
        return config

    def generate(self, pixel_values, visual_features, input_ids, attention_mask, **cfg):
        assert visual_features is self.features and cfg==CFG['generation']
        assert attention_mask.sum()==input_ids.numel()==6
        self.history.append(input_ids.tolist())
        i=input_ids[0,-1].item()
        z=torch.tensor([[float(k==i) for k in range(4)]])
        return SimpleNamespace(logits=(z,),sequences=torch.tensor([[i,8]]))

    def _summarize_label_logits(self, value, req):
        return SimpleNamespace(label_logprobs=dict(zip('ABCD',value.log_softmax(0).tolist())),
                               scored_predicted_label='ABCD'[value.argmax().item()])

    def batch_decode(self, seq, **opts):
        return ['ABCD'[seq[0,0].item()]+'<end>']


class Test(unittest.TestCase):
    def test_full_sequence(self):
        x=Adapter()
        result=full_question(x,ROWS,CFG,1,0,[0])
        self.assertEqual([r['raw'] for r in result['rows']],list('ABC'))
        self.assertEqual([r['first'] for r in result['rows']],list('ABC'))
        self.assertEqual(result['parts'],[[0],[1],[2]])
        self.assertEqual(result['prefix'],4)
        self.assertTrue(result['media'])
        self.assertEqual(result['lm_prefix_reuse'],0)
        self.assertEqual(x.history,[[[100,11,11,9,12,i]] for i in range(3)])

    def test_fail_closed(self):
        with self.assertRaises(AssertionError):
            full_question(Adapter(),ROWS,CFG,2,0,[])
        with self.assertRaises(AssertionError):
            full_question(Adapter(),ROWS+[('4','different','4','other')],CFG,1,0,[])
        malformed=Adapter()
        malformed.noise=True
        with self.assertRaises(AssertionError):
            full_question(malformed,ROWS,CFG,1,0,[])


if __name__=='__main__':
    unittest.main()
