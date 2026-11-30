"""Prepare public inputs only. Never expose benchmark tests/gold to the agent."""
import argparse
import hashlib
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent.parent
p = argparse.ArgumentParser()
p.add_argument('--count', type=int, default=0, help='Per-domain count; 0 means all')
p.add_argument('--task', help='Prepare a single task slug')
args = p.parse_args()
if args.count < 0:
    p.error('count must be >= 0')
records = []
for domain in ('web', 'office'):
    source = PROJECT / 'work/workbuddy-bench/datasets' / f'wb-bench-{domain}-v1.0/tasks'
    tasks = sorted(t for t in source.iterdir() if (t / 'instruction.md').exists())
    if args.task:
        tasks = [t for t in tasks if t.name == args.task]
    if args.count:
        tasks = tasks[:args.count]
    for task in tasks:
        target = PROJECT / 'work/desktop-runs' / domain / task.name
        workspace = target / 'workspace'
        workspace.mkdir(parents=True, exist_ok=True)
        archive = task / 'environment/workspace.tar.gz'
        # Never overwrite a previous attempt's deliverables.
        if not (target / 'prepared.json').exists():
            with tarfile.open(archive) as tf:
                for member in tf.getmembers():
                    dest = (workspace / member.name).resolve()
                    if not dest.is_relative_to(workspace.resolve()):
                        raise RuntimeError(f'Unsafe archive path: {member.name}')
                    if not (member.isfile() or member.isdir()):
                        raise RuntimeError(f'Unsupported archive entry: {member.name}')
                tf.extractall(workspace, filter='data')
            (target / 'prepared.json').write_text(json.dumps({'task': task.name, 'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}))
        instruction = (task / 'instruction.md').read_text().replace('/workspace', str(workspace))
        prompt = (f'这是一个独立的评测任务：{domain}/{task.name}。\n'
                  f'本题工作目录是：{workspace}\n请只在此目录内读取输入、编写代码和交付文件。不要读取其他评测任务、tests、gold 或评分脚本。\n'
                  '题目中的 environment/submission 表示本题工作目录下的 submission；相对路径均相对于本题工作目录。\n\n'
                  + instruction + '\n\n完成全部交付后，请在本题工作目录创建 _workbuddy_done.json，内容为 {"done":true}，然后简短回复交付文件路径。未完成或遇到错误时不要创建该文件。')
        (target / 'prompt.txt').write_text(prompt)
        records.append({'id': f'{domain}/{task.name}', 'domain': domain, 'workspace': str(workspace), 'prompt_file': str(target / 'prompt.txt')})
if not records:
    p.error('No matching tasks')
manifest = ROOT / ('manifest-smoke.json' if args.task or args.count else 'manifest.json')
manifest.write_text(json.dumps(records, ensure_ascii=False, indent=2))
print(f'Prepared {len(records)} tasks: {manifest}')
