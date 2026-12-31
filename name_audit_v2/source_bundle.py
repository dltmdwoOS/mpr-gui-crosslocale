"""Export immutable text evidence, never images, local secrets, binary environments or weights.
Work/ is intentionally not required by replay_inputs.py once this export is present."""
from tables24 import *
from compile24 import universe,output,maps
from topup import FINAL,lock
from translation import cache,FOUR,EXP
import translate24,retry24,sys,ast
def extensions(source):
    """The two FR/JA issue dictionaries were not embedded in the per-item base map."""
    records=list(map(json.loads,source.splitlines()))
    ext={}
    for dep,stem,field in [('independent','independent','FRJA_ISSUES'),('dependent','variants','FRJA_SOURCE_ISSUES')]:
        path='followup_rel_6lang/generate_'+stem+'.py'
        buf=archive(path)
        parsed=ast.parse(buf)
        expr,=[n.value for n in parsed.body if isinstance(n,ast.Assign)and
               any(isinstance(t,ast.Name)and t.id==field for t in n.targets)]
        items=[pid(x) for x in records if x['text_dependency']==dep]
        entries=ast.literal_eval(expr)
        assert len(entries)==3
        for i,reason in entries.items():
            ext[items[i]]=dict(**reason,path=path,script_sha=sha(buf),variable=field,index=i)
    return ext
def export(partial):
    dest=output(True) if partial else PROOF
    u=universe(partial)
    source=archive(SIX+'reference_mappings.jsonl')
    assert sha(source)==filehash(X/'map1')
    # Preserve the original source bytes exactly. No code from the archive is executed here.
    with stream(dest/'original_mapping.jsonl.gz')as h:h.write(source.decode())
    assert sha(gzip.decompress((dest/'original_mapping.jsonl.gz').read_bytes()))==sha(source)
    old=cache()
    rec=translate24.allrows(not partial)
    local=[*objs(X/'mlx_records.jsonl')]
    extra=translate24.EX/'mlx_records.jsonl'
    if extra.exists():local.extend(objs(extra))
    def calls():
        for k,x in sorted(old.items()):yield ['original',k,x['inputs'],x['raw_output'],x['translations'],'','Mac']
        for x in local:
            j=x['job']
            yield ['Linux',j['key'],j['inputs'],x['raw_output'],x['translations'],x['prompt_sha'],x['run']]
        for f in [FOUR,EXP]:
            for tag,kind in [('fallback','parsefail'),('retry','untranslated')]:
                if tag=='fallback'and f!=FOUR:continue
                for x in lines(f+'translations_gemma_'+kind+'.jsonl'):
                    k='::'.join((pid(x),x['src_lang'],x['tgt_lang']))
                    yield [tag,k,x['inputs'],x['raw_output'],x['translations'],sha(x['prompt']),'Mac']
        if retry24.PATH.exists():
            for r in objs(retry24.PATH):
                yield ['retry',r['id'],[r['text']],r['raw'],[r['parsed']],r['instruction_sha'],r['run']]
    rowsz(dest/'translations.jsonl.gz',calls())
    if partial:
        rowsz(dest/'inclusion.jsonl.gz',({t:v for t,v in r.items()if t not in ('asset','v1','v2','edge','linux_T0')}
             for k,r in sorted(u.items())))
    else:assert filehash(dest/'inclusion.jsonl.gz')==read(PROOF/'inclusion.json')['sha']
    counts=Counter(r[0]for r in objs(dest/'translations.jsonl.gz'))
    tags=['original','2.3','boundary','final']
    receipt=dict(version=lock(),partial=partial,mapping_sha=sha(source),input_groups=counts,extensions=extensions(source),
                 compiled_sha={t:sha(pack(records))for t,records in zip(tags,maps(),strict=True)},
                 files={t:filehash(dest/(t+'.jsonl.gz'))for t in
                 ('original_mapping','translations','inclusion','slots','retry_slots','inputs')})
    save(dest/'source_bundle.json',receipt)
    print(now(),counts)
if __name__=='__main__':export('--partial'in sys.argv)
