import json
from pathlib import Path
import yaml

PROJECT=Path(__file__).resolve().parent.parent
OUT=PROJECT/'outputs/desktop-scores'
PACK=PROJECT/'work/new-completed-judge'
source=PROJECT/'work/prepare_gpt_judge.py'
code=source.read_text().replace("PACK=PROJECT/'work/gpt61-judge'","PACK=PROJECT/'work/new-completed-judge'").replace("OUT/'results.json'","OUT/'new-results.json'")
exec(compile(code,str(source),'exec'),{'__file__':str(source)})
idx=json.loads((PACK/'evidence-index.json').read_text())
for t in idx['tasks']:
    if t['id'].startswith('office/'):
        slug=t['id'].split('/')[1]
        cfg=yaml.safe_load((PROJECT/'work/workbuddy-bench/datasets/wb-bench-office-v1.0/tasks'/slug/'tests/judge.yaml').read_text())
        t['rubrics']=cfg['llm_judge']['rubrics']
        curated=OUT/t['id']/'judge_evidence'
        if curated.exists():
            t['curated_judge_evidence']={f.name:f.read_text() for f in curated.glob('*.md')}
        t['admissibility']=cfg['llm_judge'].get('rubric_admissibility_gate',{})
header=(PACK/'prompt.txt').read_text().split('\nTASKS:\n')[0]
header+='\nFollow all per-task admissibility gates. For tasks prohibiting visual judging, use only supplied text and curated evidence; do not use pixels. Do not use hidden gold or model logs.\n'
(PACK/'prompt.txt').write_text(header+'\nTASKS:\n'+json.dumps(idx['tasks'],ensure_ascii=False))
(PACK/'evidence-index.json').write_text(json.dumps(idx,ensure_ascii=False,indent=2))
print('JUDGE_START',len(idx['tasks']),flush=True)
run=PROJECT/'work/run_gpt_judge.py'
code=run.read_text().replace("PACK=PROJECT/'work/gpt61-judge'","PACK=PROJECT/'work/new-completed-judge'").replace("gpt-5.6-sol-judgments.json","new-gpt-5.6-sol-judgments.json")
exec(compile(code,str(run),'exec'),{'__file__':str(run)})
