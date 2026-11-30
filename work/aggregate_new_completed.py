import csv
import json
import statistics
import tomllib
from pathlib import Path

P=Path(__file__).resolve().parent.parent
O=P/'outputs/desktop-scores'
raw=json.loads((O/'new-results.json').read_text())['results']
j=json.loads((O/'new-gpt-5.6-sol-judgments.json').read_text())['tasks']
assert len(j)==len(raw)==len({t['id'] for t in j})
assert {t['id'] for t in j}=={t['task'] for t in raw}
rows=[]
for r in raw:
    v=next(t for t in j if t['id']==r['task'])
    # The frozen official scorer output is the authoritative rubric manifest for
    # this incremental batch.  Judge files intentionally cover only non-rule
    # items; deterministic rule verdicts are merged back below.
    _,slug=r['task'].split('/',1)
    task_dir=P/'work/workbuddy-bench/datasets/wb-bench-web-v1.0/tasks'/slug
    task_cfg=tomllib.loads((task_dir/'task.toml').read_text())
    case_id=task_cfg['metadata']['source_case']
    case=json.loads((task_dir/'tests/web/verify-context/cases'/f'{case_id}.json').read_text())
    recipe=case['evaluation_spec']['scoring_recipe']
    official_defs=recipe.get('checklist_items') or recipe.get('dimension_items') or []
    defs={x['id']:x for x in official_defs}
    assert set(defs)=={x['id'] for x in r['rubric_items']}
    semantic={x['id']:x for x in r['unreviewed_items']}
    assert len(v['rubric_results'])==len(semantic)
    assert {x['id'] for x in v['rubric_results']}==set(semantic)
    assert all(x['verdict'] in ('pass','fail') for x in v['rubric_results'])
    model=sum(x['verdict']=='pass' for x in v['rubric_results'])/len(semantic)
    if r['domain']=='office':
        score=json.loads((O/r['task']/'score.json').read_text())
        assert score['test_status'] in ('full_pass','partial_pass','no_pass')
        raise AssertionError('Office incremental aggregation requires an explicit score_merge manifest')
        final=r['rule_score']*merge['rule_weight']+model*merge['llm_weight']
    else:
        failed=[]
        verdicts={x['id']:x['verdict'] for x in v['rubric_results']}
        for item_id,item in defs.items():
            status=(r.get('rule_items',{}).get(item_id) or {}).get('status',verdicts.get(item_id))
            assert status in ('pass','fail'), (r['task'],item_id,status)
            if status!='pass':failed.append(item)
        final=0 if any(x['severity']=='fatal' for x in failed) else max(0,1-sum(x['penalty'] for x in failed))
    rows.append({'task':r['task'],'domain':r['domain'],'rule_score_100':round(r['rule_score']*100,2) if r['domain']=='office' else None,'model_binary_mean_100':round(model*100,2),'final_score_100':round(final*100,2),'summary':v['summary'],'rubric_results':v['rubric_results']})
result={'judge_model':'gpt-5.6-sol','tasks':len(rows),'rubric_items':sum(len(r['rubric_results']) for r in rows),'mean_100':round(statistics.mean(r['final_score_100'] for r in rows),2),'rows':rows}
(O/'new-final-summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
with (O/'new-final-scores.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=['task','domain','rule_score_100','model_binary_mean_100','final_score_100','summary'],extrasaction='ignore');w.writeheader();w.writerows(rows)
lines=['# 新完成任务评分','',f'GPT-5.6-Sol，{len(rows)}题、{result["rubric_items"]}项评审。此批均分{result["mean_100"]:.2f}/100。','', '使用官方规则与原题融合/扣分公式，模型采用一次批量证据评审。证据不足按未通过处理，非官方榜单认证。Web交互和视觉结论受已有证据覆盖限制，未通过不等于确定功能损坏。','', '|任务|规则分|综合分|摘要|','|---|---:|---:|---|']
for r in rows:lines.append(f'|{r["task"]}|{r["rule_score_100"] if r["rule_score_100"] is not None else "—"}|{r["final_score_100"]}|{r["summary"].replace(chr(10)," ").replace("|","/")}|')
lines+=['','逐项结果见 new-final-summary.json。此前30题及青穗街区单题评分均保留不变。']
(O/'new-final-report.md').write_text('\n'.join(lines)+'\n')
print(json.dumps(result,ensure_ascii=False,indent=2))
