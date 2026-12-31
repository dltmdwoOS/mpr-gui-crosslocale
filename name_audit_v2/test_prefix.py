"""Local FP32 tests, no checkpoint data and no GPU."""
import torch
from types import SimpleNamespace
from prefix_panel import pack_batch, branch, seq_len, blocks,cut_ids
import unittest

def check(lm,vision=None):
    ag=dict(do_sample=False,max_new_tokens=2,num_beams=1,pad_token_id=0,
            return_dict_in_generate=True,output_logits=True,use_cache=True)
    prefix=[1,2,3,4,5]
    extra={}
    if vision:
        extra=dict(image_grid_thw=torch.tensor([[1,4,4]]),pixel_values=torch.randn((16,3*2*4*4)))
        prefix=[1,2,3,120,121,121,121,121,122]
    cut=len(prefix)
    ids=[prefix+v for v in ([21,22,23,25,33],[21,22],[45,51,1,2,40,37,56,23,21,3])]
    mask=[[1]*len(t)for t in ids]
    ref=[]
    for x in ids:
        tok=torch.tensor([x])
        v=lm.generate(input_ids=tok,attention_mask=torch.ones_like(tok),**extra,**ag)
        ref.append((v.sequences[0,len(x):].tolist(),v.logits))
    inp=torch.tensor([prefix])
    feed=lm.prepare_inputs_for_generation(input_ids=inp,attention_mask=torch.ones_like(inp),
                cache_position=torch.arange(cut),use_cache=True,**extra)
    cache=lm(**feed,return_dict=True,logits_to_keep=1).past_key_values
    delta=lm.model.rope_deltas.item() if vision else None
    for g in [[2,1,0],[1],[1,0,2],[0,2]]:
        t,m,gaps=pack_batch(g,ids,mask,cut,0)
        if vision:lm.model.rope_deltas=torch.tensor([[delta-v]for v in gaps])
        y=lm.generate(input_ids=torch.tensor(t),attention_mask=torch.tensor(m),past_key_values=branch(cache,len(g)),**ag)
        assert seq_len(cache)==cut
        for j,i in enumerate(g):
            assert ref[i][0]==y.sequences[j,len(t[0]):].tolist()
            for a,b in zip(ref[i][1],y.logits,strict=True):
                torch.testing.assert_close(a[0],b[j],atol=1.e-5,rtol=1.e-5)

class Tests(unittest.TestCase):
    def setUp(self):
        torch.manual_seed(13)
        torch.set_num_threads(1)
        self.text=dict(vocab_size=128,hidden_size=96,intermediate_size=128,num_hidden_layers=3,
            num_attention_heads=4,num_key_value_heads=2,head_dim=24,max_position_embeddings=1024,
            eos_token_id=None,bos_token_id=1,pad_token_id=0)
        self.vision=dict(depth=2,hidden_size=64,intermediate_size=80,num_heads=4,patch_size=4,
                 spatial_merge_size=2,temporal_patch_size=2,out_hidden_size=96,num_position_embeddings=64,
                 deepstack_visual_indexes=[0,1],fullatt_block_indexes=[0,1])
    def test_prompt_guards(self):
        self.assertRaises(AssertionError,cut_ids,[[1,2,4],[1,3,4]],2)
        a=[[1,2,3],[1,2,3,4,5],[1,2,3,4]]
        self.assertEqual(list(blocks(a,2,4,5)),[[0,2],[1]])
    @torch.inference_mode()
    def test_qwen3(self):
        from transformers import Qwen3Config,Qwen3ForCausalLM
        check(Qwen3ForCausalLM(Qwen3Config(**self.text)).eval())
    @torch.inference_mode()
    def test_qwen3vision(self):
        from transformers import Qwen3VLConfig,Qwen3VLForConditionalGeneration
        config=Qwen3VLConfig(text_config=dict(self.text,rope_scaling=dict(rope_type='default',mrope_section=[4,4,4])),
                              vision_config=self.vision,vision_start_token_id=120,image_token_id=121,vision_end_token_id=122,video_token_id=123)
        check(Qwen3VLForConditionalGeneration(config).eval(),True)
    @torch.inference_mode()
    def test_qwen25vision(self):
        from transformers import Qwen2_5_VLConfig,Qwen2_5_VLForConditionalGeneration
        cfg=Qwen2_5_VLConfig(text_config=dict(self.text,rope_scaling=dict(rope_type='default',mrope_section=[4,4,4])),
                             vision_config=self.vision,vision_start_token_id=120,image_token_id=121,vision_end_token_id=122,video_token_id=123)
        check(Qwen2_5_VLForConditionalGeneration(cfg).eval(),True)
if __name__=='__main__':unittest.main()
