"""Full, single-question language forward when KV reuse fails both fixed probes.
For InternVL2.5 only. Never load an answer or reuse a rejected prediction.
"""
import argparse
import math
import os
from pathlib import Path
from unittest.mock import patch

import panel
from base import X, filehash, now, read, save, pack, sha

MODEL = 'internvl25_8b'
BASE_CONFIG = panel.config


def full_config(z, limit, budget):
    assert limit == 1 and z.m == MODEL
    c = BASE_CONFIG(z, limit, budget)
    c.update(version='native_full_internvl25_v1', language_cache_between_questions=False,
             image_cache='InternVLChatModel.generate visual_features per exact image',
             prefix_meaning='end of image markup in the prompt only', suffix_token_budget=None)
    c['source']['native_panel.py'] = filehash(Path(__file__))
    return c


def full_question(adapter, rows, cfg, limit, budget, checks):
    """Use the native solver unchanged. Reuse its image tiles and ViT output, never LM states."""
    import prefix_panel as pp
    import torch
    assert len(rows)>0 and len({r[1] for r in rows})==1 and limit==1
    assert cfg['model_family']=='internvl2_5' and cfg['generation']['max_new_tokens']==2
    assert cfg['generation']['do_sample'] is False and cfg['generation']['num_beams']==1
    m = adapter.model
    assert not m.training
    answers = []
    with torch.inference_mode():
        pixels, counts = adapter._prepare_images(pp.req(rows[0])['image_paths'])
        features = m.extract_feature(pixels)
        media = pp.pixel_hash({'pixel_values':pixels}) if checks else None
        image_ids = None
        for row in rows:
            req = pp.req(row)
            shown, idx, attention, eos, stop = adapter._build_model_inputs(req, cfg['prompt_profile'], pp.SYS, counts)
            assert row[2] in shown and idx.shape == attention.shape and idx.shape[0] == 1
            ids = idx[0].tolist()
            mask = attention[0].long().tolist()
            assert all(v==1 for v in mask)
            image_token = m.img_context_token_id
            assert ids.count(image_token)==sum(counts)*m.num_image_token
            end = len(ids)-ids[::-1].index(image_token)+1
            assert 0 < end < len(ids)
            if image_ids is None:
                image_ids = ids[:end]
            assert ids[:end]==image_ids
            options = adapter._mcq_generation_kwargs(cfg['generation'], eos, True)
            assert 'past_key_values' not in options and 'inputs_embeds' not in options
            out = m.generate(pixel_values=pixels, visual_features=features, input_ids=idx,
                             attention_mask=attention, **options)
            assert len(out.logits)>0 and len(out.sequences)==1
            pred = out.sequences[0].tolist()
            assert 1<=len(pred)<=2
            summary = adapter._summarize_label_logits(out.logits[0][0], req)
            logp = [summary.label_logprobs[v] for v in 'ABCD']
            assert all(math.isfinite(x) for x in logp)
            first = summary.scored_predicted_label
            assert 'ABCD'[logp.index(max(logp))]==first
            raw = adapter.tokenizer.batch_decode(out.sequences,skip_special_tokens=True,
                      clean_up_tokenization_spaces=False)[0].split(stop,1)[0].strip()
            del out
            answers.append(dict(raw=raw,label=pp.parse_label(raw),first=first,logp=logp,generation=pred,
                                prompt=sha(shown),length=len(ids),ids=sha(pack(ids)),mask=sha(pack(mask))))
        if checks:
            assert media == pp.pixel_hash({'pixel_values':pixels})
    return dict(rows=answers, parts=[[i] for i in range(len(rows))], prefix=len(image_ids),
                lm_prefix_reuse=0, delta=None, media=media)


def run(args, ready=None):
    assert __debug__ and args.model==MODEL and args.limit==1 and args.edition=='p03'
    # These are local bindings only, in the dedicated child interpreter. Keep all hashed
    # panel sources immutable for p01 and p02 and give p03 its own versioned contract.
    with patch.object(panel, 'config', full_config):
        if not args.run:
            return panel.go(args,ready)
        import prefix_panel
        with patch.object(prefix_panel,'shared',full_question):
            return panel.go(args,ready)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('model', choices=(MODEL,))
    p.add_argument('--run', action='store_true')
    p.add_argument('--probe', action='store_true')
    p.set_defaults(edition='p03',limit=1,budget=1792,reviewed=True)
    args=p.parse_args()
    if args.run:
        from recovery import verify, T
        for stage in ('p01','p02'):
            folder=X/'v24/panel'/MODEL/stage
            archive=T/f'rejected_{MODEL}_{stage}.json'
            verify(archive)
            assert not (folder/'complete.json').exists()
            assert filehash(folder/'predictions.sqlite')==read(archive)['sha256']
            assert read(folder/'probe.json')==read(archive)['gate']
    try:
        run(args)
    except BaseException as e:
        if args.run and os.environ.get('RUN'):
            target=Path(os.environ['RUN'])/'status.json'
            data=read(target) if target.exists() else {}
            save(target,dict(data,time=now(),status='FAILED',error=type(e).__name__))
        raise


if __name__ == '__main__':
    main()
