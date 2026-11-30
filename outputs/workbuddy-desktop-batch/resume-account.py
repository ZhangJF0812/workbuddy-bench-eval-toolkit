"""Start fresh workspaces for unfinished tasks after a desktop account switch."""
import datetime
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent.parent
if (ROOT / 'run.lock').exists():
    raise SystemExit('A scheduler lock exists; stop/check it before changing account state')
state = json.loads((ROOT / 'state.json').read_text())
manifest = json.loads((ROOT / 'manifest.json').read_text())
tag = datetime.datetime.now(datetime.timezone.utc).strftime('account-resume-%Y%m%dT%H%M%SZ')
history = ROOT / 'history' / tag
history.mkdir(parents=True, exist_ok=False)
(history / 'state.json').write_text(json.dumps(state, ensure_ascii=False, indent=2))
(history / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
kept = {k: v for k, v in state.items() if v['status'] == 'completed_unscored'}
for task in manifest:
    if task['id'] in kept:
        continue
    domain, slug = task['id'].split('/', 1)
    source = PROJECT / 'work/workbuddy-bench/datasets' / f'wb-bench-{domain}-v1.0/tasks' / slug
    target = PROJECT / 'work/desktop-runs' / tag / domain / slug
    workspace = target / 'workspace'
    workspace.mkdir(parents=True, exist_ok=False)
    with tarfile.open(source / 'environment/workspace.tar.gz') as archive:
        for member in archive.getmembers():
            if not (workspace / member.name).resolve().is_relative_to(workspace.resolve()) or not (member.isfile() or member.isdir()):
                raise RuntimeError('Unsafe archive entry')
        archive.extractall(workspace, filter='data')
    old_prompt = Path(task['prompt_file']).read_text()
    new_prompt = old_prompt.replace(task['workspace'], str(workspace))
    prompt_path = target / 'prompt.txt'
    prompt_path.write_text(new_prompt)
    task.update(workspace=str(workspace), prompt_file=str(prompt_path), attempt=tag)
(ROOT / 'records' / tag).mkdir(parents=True)
for name, data in [('manifest.json', manifest), ('state.json', kept)]:
    tmp = ROOT / (name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    tmp.replace(ROOT / name)
print(json.dumps({'preserved': len(kept), 'remaining': len(manifest)-len(kept), 'attempt': tag}, ensure_ascii=False))
