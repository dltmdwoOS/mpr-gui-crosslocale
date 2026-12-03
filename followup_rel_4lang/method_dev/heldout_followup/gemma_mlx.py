"""Pinned text-only Gemma editor using the existing MLX Language Model checkpoint."""
import importlib.metadata
import json
import platform
import time

from followup_rel_4lang.method_dev.editor_matrix import LIMITS
from .archive import text_hash, write_json
from .editor import GEMMA, local_snapshot

MLX_LM_VERSION = '0.32.2'


def user_turn(system, user):
    return [{'role': 'user', 'content': system + '\n\n' + user}]


class GemmaTextEditor:
    def __init__(self, snapshot, cache):
        self.snapshot = local_snapshot(snapshot, GEMMA)
        if platform.system() != 'Darwin' or platform.machine() != 'arm64':
            raise RuntimeError('The pinned Gemma MLX pilot uses an Apple Silicon Mac')
        if importlib.metadata.version('mlx-lm') != MLX_LM_VERSION:
            raise ValueError(f'Use the archived mlx-lm version {MLX_LM_VERSION}')
        self.software = {pkg: importlib.metadata.version(pkg) for pkg in ('mlx', 'mlx-lm', 'transformers')}
        self.model = None
        self.cache = cache

    def __call__(self, stage, role, system, user, image=None):
        if stage not in LIMITS or role != 'text' or image is not None:
            raise ValueError('The editor accepts only the existing text-only stages')
        from mlx_lm import load, stream_generate
        from mlx_lm.sample_utils import make_sampler

        messages = user_turn(system, user)
        key = text_hash(json.dumps([GEMMA, self.software, stage, messages, LIMITS[stage]], ensure_ascii=False))
        path = self.cache / (key + '.json')
        if path.exists():
            return {**json.loads(path.read_text(encoding='utf-8')), 'cache_hit': True}
        if self.model is None:
            self.model, self.tokenizer = load(str(self.snapshot), tokenizer_config={'local_files_only': True})
        start = time.perf_counter()
        token_ids = self.tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                                       return_dict=False)
        if len(token_ids) > 4096:
            raise RuntimeError(f'Input budget exceeded ({len(token_ids)}); no truncation')
        pieces = []
        for response in stream_generate(self.model, self.tokenizer, token_ids,
                                        max_tokens=LIMITS[stage], sampler=make_sampler(temp=0.0)):
            pieces.append(response.text)
        if not pieces or response.finish_reason not in ('stop', 'length'):
            raise RuntimeError('MLX stream did not return a terminal response')
        record = {'raw_output': ''.join(pieces).strip(), 'stage': stage, 'role': role,
                'system_prompt': system, 'user_prompt': user, 'messages': messages, **GEMMA,
                'generation': {'temperature': 0.0, 'max_new_tokens': LIMITS[stage]},
                'input_tokens': len(token_ids), 'output_tokens': response.generation_tokens,
                'output_limit_reached': response.finish_reason == 'length',
                'ended_with_eos': response.finish_reason == 'stop', 'visual_forward_calls': None, 'vision_input': False,
                'vision_tokens': 0, 'runtime_ms': (time.perf_counter() - start) * 1000,
                'execution_mode': 'mlx', 'cache_hit': False, 'software': self.software}
        self.cache.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix('.tmp')
        write_json(partial, record)
        partial.replace(path)
        return record
