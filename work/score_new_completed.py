import json
import datetime
import shutil
from pathlib import Path

PROJECT=Path(__file__).resolve().parent.parent
source=PROJECT/'work/grade_desktop.py'
scope={'__file__':str(source)}
exec(compile(source.read_text().split('\ntasks = [(k,v)')[0],str(source),'exec'),scope)
OUT=scope['OUT']
previous=json.loads((OUT/'final-scoring-summary.json').read_text())
scored={r['task'] for r in previous['rows']}|{'office/html-report-quadrant-ppt'}
for summary in [OUT/'new-final-summary.json', *OUT.glob('history/*/new-final-summary.json')]:
    if summary.exists():
        scored.update(r['task'] for r in json.loads(summary.read_text())['rows'])
tasks=[(k,v) for k,v in scope['state'].items() if v['status']=='completed_unscored' and k not in scored]
if not tasks:
    raise SystemExit('No newly completed unscored tasks')
if (OUT/'new-final-summary.json').exists():
    archive=OUT/'history'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    archive.mkdir(parents=True)
    for name in ['new-final-summary.json','new-final-scores.csv','new-final-report.md','new-results.json','new-gpt-5.6-sol-judgments.json']:
        if (OUT/name).exists():shutil.copy2(OUT/name,archive/name)
print('SELECTED',len(tasks),[t[0] for t in tasks],flush=True)
results=[scope['grade'](t) for t in tasks]
(OUT/'new-results.json').write_text(json.dumps({'results':results},ensure_ascii=False,indent=2))
print('NEW_RULES_DONE',len(results),flush=True)
