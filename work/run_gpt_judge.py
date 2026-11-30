import json
import subprocess
from pathlib import Path
PROJECT=Path(__file__).resolve().parent.parent
PACK=PROJECT/'work/gpt61-judge'
OUT=PROJECT/'outputs/desktop-scores'
idx=json.loads((PACK/'evidence-index.json').read_text())
cmd=['codex','exec','--ignore-user-config','--ephemeral','--sandbox','read-only','--skip-git-repo-check',
     '-C',str(PACK),'-m','gpt-5.6-sol','--output-schema',str(PACK/'schema.json'),
     '--output-last-message',str(OUT/'gpt-5.6-sol-judgments.json'),'--json']
for image in idx['images']:cmd+=['--image',image]
cmd+=['-']
with (PACK/'events-gpt56.jsonl').open('w') as events,(PACK/'judge-gpt56.log').open('w') as log:
    result=subprocess.run(cmd,input=(PACK/'prompt.txt').read_text().replace('GPT-6.1-Sol','GPT-5.6-Sol'),text=True,stdout=events,stderr=log,timeout=1800)
print('judge_exit',result.returncode,flush=True)
if result.returncode:
    print((PACK/'judge-gpt56.log').read_text()[-3000:])
    print((PACK/'events-gpt56.jsonl').read_text()[-2000:])
raise SystemExit(result.returncode)
