"""Queue interrupted tasks in fresh conversations, preserving existing files."""
import datetime
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if (ROOT / 'run.lock').exists():
    raise SystemExit('Scheduler lock exists; refusing concurrent state mutation')
state = json.loads((ROOT / 'state.json').read_text())
manifest = json.loads((ROOT / 'manifest.json').read_text())
tag = datetime.datetime.now(datetime.timezone.utc).strftime('continuation-%Y%m%dT%H%M%SZ')
history = ROOT / 'history' / tag
history.mkdir(parents=True, exist_ok=False)
for name, data in [('state.json', state), ('manifest.json', manifest)]:
    (history / name).write_text(json.dumps(data, ensure_ascii=False, indent=2))
(ROOT / 'records' / tag).mkdir(parents=True)
resumed = 0
reconciled = 0
for task in manifest:
    item = state.get(task['id'])
    if not item or item['status'] not in ('submitted', 'needs_review'):
        continue
    marker = Path(task['workspace']) / '_workbuddy_done.json'
    try:
        done = json.loads(marker.read_text()).get('done') is True
    except (OSError, ValueError):
        done = False
    if done:
        item['status'] = 'completed_unscored'
        item['reconciled_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        reconciled += 1
        continue
    item['status'] = 'queued_capacity'
    item['resume_history'] = str(history)
    task.update(attempt=tag, resume=True)
    resumed += 1
for name, data in [('state.json', state), ('manifest.json', manifest)]:
    temp = ROOT / (name + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    temp.replace(ROOT / name)
print(json.dumps({'queued_continuations': resumed, 'reconciled_markers': reconciled, 'evidence': str(history)}, ensure_ascii=False))
