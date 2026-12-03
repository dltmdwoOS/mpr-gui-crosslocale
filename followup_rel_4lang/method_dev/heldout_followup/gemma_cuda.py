"""Text-only Gemma 3 BF16 editor for the B200 comparison."""
import time

from followup_rel_4lang.method_dev.editor_matrix import LIMITS
from mpr_crosslocale.inference.runtime import hardware_metadata, software_versions
from mpr_crosslocale.methods.selective_alignment.schemas import digest

from .archive import write_json
from .editor import local_snapshot
from .gemma_mlx import user_turn

GEMMA_CUDA = {'model_id': 'google/gemma-3-12b-it', 'revision': '96b6f1eccf38110c56df3a15bffe176da04bfd80',
              'dtype': 'bfloat16', 'runtime': 'transformers-cuda', 'attention': 'eager'}


class GemmaCudaEditor:
    def __init__(self, snapshot, cache):
        self.snapshot = local_snapshot(snapshot, GEMMA_CUDA)
        self.cache = cache
        self.hardware, self.software = hardware_metadata(), software_versions()
        if not self.hardware['cuda_available']:
            raise RuntimeError('CUDA is unavailable')
        self.model = None

    def __call__(self, stage, role, system, user, image=None):
        if stage not in LIMITS or role != 'text' or image is not None:
            raise ValueError('Gemma editor accepts only the existing text-only stages')
        import json
        from pathlib import Path

        key = digest([GEMMA_CUDA, self.hardware, self.software, stage, LIMITS[stage], system, user,
                      Path(__file__).read_text(encoding='utf-8')])
        path = self.cache / (key + '.json')
        if path.exists():
            return {**json.loads(path.read_text(encoding='utf-8')), 'cache_hit': True}
        import torch
        from transformers import AutoProcessor, Gemma3ForConditionalGeneration, set_seed

        if self.model is None:
            free, _ = torch.cuda.mem_get_info()
            if free < 32 * 2**30:
                raise RuntimeError('Gemma BF16 needs at least 32 GiB free for this runner')
            set_seed(42)
            self.processor = AutoProcessor.from_pretrained(self.snapshot, local_files_only=True)
            self.model = Gemma3ForConditionalGeneration.from_pretrained(
                self.snapshot, local_files_only=True, dtype=torch.bfloat16,
                device_map='cuda:0', attn_implementation='eager').eval()
        text = user_turn(system, user)[0]['content']
        message = [{'role': 'user', 'content': [{'type': 'text', 'text': text}]}]
        # Native multimodal template on an exclusively text turn.
        inputs = self.processor.apply_chat_template(message, tokenize=True, add_generation_prompt=True,
                                                     return_dict=True, return_tensors='pt')
        tokens = inputs['input_ids'].shape[-1]
        if set(inputs) - {'input_ids', 'attention_mask', 'token_type_ids'} or tokens > 4096:
            raise ValueError('Gemma inputs contain vision data or exceed the 4096-token budget')
        inputs = inputs.to('cuda:0')
        generation = {'do_sample': False, 'num_beams': 1, 'max_new_tokens': LIMITS[stage],
                      'use_cache': True, 'logits_to_keep': 1}
        torch.cuda.synchronize()
        started = time.perf_counter()
        with torch.inference_mode():
            output = self.model.generate(**inputs, **generation)
        generated = output[0, tokens:].tolist()
        record = {**GEMMA_CUDA, 'stage': stage, 'role': role, 'generation': generation,
                'hardware': self.hardware, 'software': self.software,
                'raw_output': self.processor.tokenizer.decode(generated, skip_special_tokens=True,
                                                             clean_up_tokenization_spaces=False).strip(),
                'input_tokens': tokens, 'output_tokens': len(generated),
                'output_limit_reached': len(generated) >= LIMITS[stage],
                'runtime_ms': (time.perf_counter() - started) * 1000, 'cache_hit': False,
                'execution_mode': 'gpu', 'vision_tokens': 0}
        self.cache.mkdir(parents=True, exist_ok=True)
        write_json(path, record)
        return record
