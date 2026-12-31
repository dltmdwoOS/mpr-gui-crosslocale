"""Offline CPU test of real pinned processors and both paths on tiny random LMs.

Run after --fetch --processor-only. Uses zero-cost synthetic features for
InternVL/MiniCPM and genuine tiny visual modules for Qwen-VL. Never scored.
"""
from base import *
from panel_weights import require,REG
from types import SimpleNamespace
from panel_schedule import slots
import argparse
import torch
import prefix_panel as pp
from transformers import (Qwen3Config,Qwen3ForCausalLM, AutoProcessor, Qwen3VLConfig,
    Qwen3VLForConditionalGeneration,Qwen2_5_VLConfig,Qwen2_5_VLForConditionalGeneration)
from transformers.dynamic_module_utils import get_class_from_dynamic_module as cls
from mpr_crosslocale.models import internvl25, qwen25vl, minicpmv45

def tiny_text(vocab):
    return dict(vocab_size=vocab,hidden_size=48,intermediate_size=80,num_hidden_layers=2,
           num_attention_heads=2,num_key_value_heads=1,head_dim=24,max_position_embeddings=8192,
           eos_token_id=None,bos_token_id=1,pad_token_id=0)
def txt(n=152064):
    return Qwen3ForCausalLM(Qwen3Config(**tiny_text(n))).eval()
def sample(m,cfg):
    path,_=require(m,processor_only=True)
    f=cfg['model_family']
    path=str(path)
    meta=read(Path(path)/'config.json')
    if f.startswith('qwen'):
        obj=qwen25vl.Qwen25VLAdapter.__new__(qwen25vl.Qwen25VLAdapter)
        obj.processor=AutoProcessor.from_pretrained(path,min_pixels=cfg['min_pixels'],max_pixels=cfg['max_pixels'])
        obj.model_family=f
        v=meta['vision_config']
        v.update(hidden_size=32,out_hidden_size=48,intermediate_size=48,num_heads=2,depth=2,
                 fullatt_block_indexes=[0,1],deepstack_visual_indexes=[0,1],num_position_embeddings=64)
        config,model=(Qwen3VLConfig,Qwen3VLForConditionalGeneration) if f=='qwen3_vl' else (Qwen2_5_VLConfig,Qwen2_5_VLForConditionalGeneration)
        test=config(text_config=dict(tiny_text(152064),rope_scaling=dict(rope_type='default',mrope_section=[4,4,4])),
               vision_config=v,**{w:meta[w]for w in ['vision_start_token_id','vision_end_token_id','image_token_id','video_token_id']})
        obj.model=model(test).eval()
        return obj
    if f.startswith('intern'):
        obj=internvl25.InternVL25Adapter.__new__(internvl25.InternVL25Adapter)
        legacy=f=='internvl2_5'
        name=cfg['model_id'] if legacy else path
        obj.tokenizer=internvl25.load_internvl_tokenizer(name,cfg['revision'])
        obj.input_size=cfg['input_size']
        obj.dtype=torch.float32
        obj.min_num=1
        obj.max_num=cfg['max_num']
        obj.use_thumbnail=True
        tmp=cls('conversation.get_conv_template',path)(meta['template'])
        def feature(pixels):
            return pixels.mean((1,2,3))[:,None,None].expand(-1,256,48).contiguous()
        net=txt()
        if legacy:
            conf=cls('configuration_internlm2.InternLM2Config',path)
            make=cls('modeling_internlm2.InternLM2ForCausalLM',path)
            net=make(conf(**tiny_text(92553),rope_scaling={'type':'dynamic','factor':2.0})).eval()
        mock=SimpleNamespace(language_model=net,num_image_token=256,conv_template=tmp,device=net.device,
                       extract_feature=feature,system_message='default')
        internvl25.ensure_generation_mixin(mock)
        def generate(pixel_values,input_ids,attention_mask,**kwargs):
            x=net.get_input_embeddings()(input_ids)
            x[input_ids==mock.img_context_token_id]=feature(pixel_values).reshape(-1,48)
            return net.generate(inputs_embeds=x,attention_mask=attention_mask,use_cache=True,**kwargs)
        mock.generate=generate
    else:
        obj=minicpmv45.MiniCPMV45Adapter.__new__(minicpmv45.MiniCPMV45Adapter)
        obj.processor=AutoProcessor.from_pretrained(path,trust_remote_code=True,local_files_only=True)
        obj.tokenizer=obj.processor.tokenizer
        obj.label_ids={v:obj.tokenizer.encode(v,add_special_tokens=False)for v in 'ABCD'}
        obj.max_slice_nums=cfg['max_slice_nums']
        net=txt()
        def emb(batch):
            x=net.get_input_embeddings()(batch['input_ids'])
            for a,b in batch['image_bound'][0]:
                x[0,a:b]=.01
            return x,None
        def generate(input_ids,pixel_values,tgt_sizes,image_bound,temporal_ids,attention_mask,tokenizer,**kwargs):
            x,_=emb(locals())
            return net.generate(inputs_embeds=x,pad_token_id=0,
                 eos_token_id=[tokenizer.convert_tokens_to_ids(k) for k in mock.terminators],
                 attention_mask=attention_mask,**kwargs)
        mock=SimpleNamespace(llm=net,device=net.device,get_vllm_embedding=emb,generate=generate,
                         terminators=['<|im_end|>','<|endoftext|>'])
    obj.model=mock
    return obj
@torch.inference_mode()
def check(m,rows,prompts):
    cfg=read(X/'panel'/m/'plan.json')['model_spec']
    adapter=sample(m,cfg)
    direct=[pp.native(adapter,[r],cfg,True)[0] for r in rows]
    pref=pp.shared(adapter,rows,cfg,5,1300,[1])
    for old,r,h in zip(direct,pref['rows'],prompts,strict=True):
        if h:assert old['prompt']==h,(m,'historical')
        assert old['media']==pref['media']
        for key,v in old.items():
            if key!='media':assert v==r[key],(m,key,v,r[key])
    print(now(),m,len(rows),pref['prefix'],[r['length'] for r in direct],'OK',flush=True)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('models',nargs='*')
    args=ap.parse_args()
    assert not torch.cuda.is_available()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    t=slots()
    g=next(r for r in objs(X/'panel/screens.jsonl')if len(r['slots'])>=8)
    idx=[g['slots'][j] for j in [0,4,-1]]
    for m in args.models or REG:
        torch.manual_seed(42)
        hashes=dict(objs(X/f'panel/{m}/historic_prompts.jsonl'))
        check(m,[t[i]for i in idx],[hashes.get(i)for i in idx])
if __name__=='__main__':main()
