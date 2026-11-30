"""Validate complete judge coverage and apply the original per-task merge formulas."""
import csv
import json
import statistics
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
OUT = PROJECT / 'outputs/desktop-scores'
pack = json.loads((PROJECT / 'work/gpt61-judge/evidence-index.json').read_text())
judged = json.loads((OUT / 'gpt-5.6-sol-judgments.json').read_text())
base = json.loads((OUT / 'scoring-summary.json').read_text())
expected = {t['id']: t for t in pack['tasks']}
assert len(judged['tasks']) == len(expected)
assert len({t['id'] for t in judged['tasks']}) == len(expected)
assert {t['id'] for t in judged['tasks']} == set(expected)
original = {r['task']: r for r in base['rows']}
rows = []
for task in judged['tasks']:
    evidence = expected[task['id']]
    rubric = {r['id']: r for r in evidence['rubrics']}
    verdicts = task['rubric_results']
    assert len(verdicts) == len(rubric), task['id']
    assert {v['id'] for v in verdicts} == set(rubric), task['id']
    assert all(v['verdict'] in ('pass', 'fail') and v['reason'] for v in verdicts)
    row = dict(original[task['id']])
    row.pop('gpt_6_1_sol_score_100', None)
    row['judge_model'] = 'gpt-5.6-sol'
    row['status'] = 'completed_batch_evidence_review'
    row['judge_summary'] = task['summary']
    if row['domain'] == 'office':
        model = sum(v['verdict'] == 'pass' for v in verdicts) / len(verdicts)
        merge = evidence['score_merge']
        assert merge['method'] == 'weighted_sum'
        assert row['rule_evidence_valid']
        # Use full precision from raw scorer, not the rounded display column.
        raw = json.loads((OUT / 'results.json').read_text())
        rule = next(r['rule_score'] for r in raw['results'] if r['task'] == task['id'])
        final = rule * merge['rule_weight'] + model * merge['llm_weight']
        row['gpt_5_6_sol_score_100'] = round(model * 100, 2)
        row['merge_weights'] = merge
    else:
        failed = []
        overrides = []
        official = evidence.get('rule_items') or {}
        for v in verdicts:
            item = rubric[v['id']]
            status = v['verdict']
            if v['id'] in official:
                fixed = official[v['id']]['status']
                assert fixed in ('pass', 'fail')
                if status != fixed:
                    overrides.append(v['id'])
                status = fixed
            if status == 'fail':
                failed.append(item)
        assert evidence['penalty_model']['formula'] == 'max(0, 1.0 - sum(failed_item.penalty))'
        final = 0 if any(i['severity'] == 'fatal' for i in failed) else max(0, 1-sum(float(i['penalty']) for i in failed))
        row['gpt_5_6_sol_score_100'] = None
        row['failed_penalty_items'] = [i['id'] for i in failed]
        row['preserved_official_rule_overrides'] = overrides
    row['final_score_100'] = round(final * 100, 2)
    row['rubric_results'] = verdicts
    rows.append(row)

means = {d: round(statistics.mean(r['final_score_100'] for r in rows if r['domain'] == d), 2) for d in ('office', 'web')}
summary = {
    'judge_model': 'gpt-5.6-sol', 'method': 'single-pass batch evidence review with official merge formulas',
    'completed_tasks': len(rows), 'uncompleted_tasks_not_scored': 120-len(rows),
    'rubric_judgments': sum(len(r['rubric_results']) for r in rows),
    'office_tasks': sum(r['domain'] == 'office' for r in rows),
    'web_tasks': sum(r['domain'] == 'web' for r in rows),
    'office_mean_100': means['office'], 'web_mean_100': means['web'],
    'completed_subset_mean_100': round(statistics.mean(r['final_score_100'] for r in rows), 2),
    'rows': rows,
}
(OUT / 'final-scoring-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
with (OUT / 'final-scores.csv').open('w', encoding='utf-8-sig', newline='') as f:
    writer = csv.DictWriter(f, fieldnames=['task','domain','official_rule_score_100','gpt_5_6_sol_score_100','final_score_100','judge_model','judge_summary'], extrasaction='ignore')
    writer.writeheader()
    writer.writerows(rows)
lines = ['# WorkBuddy 已完成产物评分', '',
    f'评审模型：GPT-5.6-Sol。覆盖已完成 {len(rows)}/120 题，其余90题未评分。', '',
    f'- Office（21题）：{means["office"]:.2f}/100。',
    f'- Web（9题）：{means["web"]:.2f}/100。',
    f'- 已完成子集按题等权均分：{summary["completed_subset_mean_100"]:.2f}/100。', '',
    '## 方法与限制', '',
    '所有模型评审项在同一次调用中完成，逐项给出通过/不通过及理由。证据包括冻结产物的文本摘录、官方规则结果、14张渲染截图及已有交互记录。模型未重跑任务，也未执行新的浏览器交互。',
    'Office 按各题官方 rule/LLM 权重融合；Web 保留官方规则判定，按官方扣分公式计算，fatal 项失败为零分。证据不足的模型项按未通过处理，因此结果可能受摘录和交互覆盖不足影响；未通过不一定表示实际功能损坏。',
    '这是一次统一的批量证据评审，未完整复现上游逐项 LLM/VLM/agent 评审编排，不应标称官方榜单分数。账号/额度中断、续跑、非随机完成子集也限制了 harness 横向比较。',
    'Office 包装脚本因桌面任务没有 agent.patch 而在末尾退出1；规则分来自已生成且检查有效的官方 score/reward/JUnit 文件。', '',
    '## 逐题结果', '', '| 任务 | 规则分 | 融合/扣分后得分 | 评审摘要 |', '|---|---:|---:|---|']
for r in rows:
    rule = f'{r["official_rule_score_100"]:.2f}' if r['official_rule_score_100'] is not None else f'{r["rule_items_passed"]}/{r["rule_items_total"]}项'
    note = r['judge_summary'].replace('|', '/').replace('\n', ' ')
    lines.append(f'| {r["task"]} | {rule} | {r["final_score_100"]:.2f} | {note} |')
lines += ['', '逐项理由见 final-scoring-summary.json；原始模型输出见 gpt-5.6-sol-judgments.json；规则日志及截图保留在各任务子目录。']
(OUT / 'final-report.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:v for k,v in summary.items() if k != 'rows'}, ensure_ascii=False))
