import csv
import json
import statistics
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECT=Path(__file__).resolve().parent.parent
OUT=PROJECT/'outputs/desktop-scores'
raw=json.loads((OUT/'results.json').read_text())
rows=[]
for result in raw['results']:
    domain,slug=result['task'].split('/')
    folder=OUT/domain/slug
    row={'task':result['task'],'domain':domain,'official_rule_score_100':None,
         'rule_items_passed':None,'rule_items_total':None,'gpt_6_1_sol_score_100':None,
         'final_score_100':None,'status':'model_judge_blocked','failed_rule_examples':[]}
    if domain=='office':
        score=json.loads((folder/'score.json').read_text())
        row['official_rule_score_100']=round(result['rule_score']*100,2)
        row['rule_status']=score.get('test_status')
        xml=ET.parse(folder/'results.xml').getroot()
        cases=list(xml.iter('testcase'))
        row['rule_items_total']=len(cases)
        row['rule_items_passed']=sum(not list(c.findall('failure')) and not list(c.findall('error')) and not list(c.findall('skipped')) for c in cases)
        row['failed_rule_examples']=[c.get('name') for c in cases if list(c.findall('failure')) or list(c.findall('error'))][:5]
        row['rule_evidence_valid']=score.get('test_status') in ['full_pass','partial_pass','no_pass'] and not any('evaluator_runtime_error' in (c.get('name') or '') or 'eval_core_import_failed' in (c.get('name') or '') for c in cases)
        row['wrapper_note']='Official tests and scorer produced results; wrapper exit 1 follows missing desktop agent.patch validation. Rule score is read from official score/reward JSON, not inferred from process exit.'
        if not row['rule_evidence_valid']:row['official_rule_score_100']=None
    else:
        row['rule_items_passed']=result.get('rule_passed')
        row['rule_items_total']=result.get('rule_total')
        row['unreviewed_model_items']=len(result.get('unreviewed_items',[]))
        row['rule_stage_exits']=result.get('stage_exits')
        row['failed_rule_examples']=[k for k,v in (result.get('rule_items') or {}).items() if (v or {}).get('status')!='pass']
    rows.append(row)
office=[r['official_rule_score_100'] for r in rows if r['domain']=='office' and r['official_rule_score_100'] is not None]
web=[r for r in rows if r['domain']=='web']
summary={'generator':'official offline rule tests over frozen desktop output snapshots',
         'requested_judge_model':'gpt-6.1-sol','model_judge_status':'blocked_model_not_supported_by_current_chatgpt_codex_account',
         'model_judgments_produced':0,'selected_completed_tasks':len(rows),'uncompleted_tasks_not_scored':120-len(rows),
         'office_rule_scored_tasks':len(office),'office_rule_mean_100':round(statistics.mean(office),2),
         'office_rule_full_pass_tasks':sum(s==100 for s in office),
         'web_tasks':len(web),'web_rule_checks_passed':sum(r['rule_items_passed'] or 0 for r in web),
         'web_rule_checks_total':sum(r['rule_items_total'] or 0 for r in web),
         'web_final_score':None,'overall_final_score':None,'rows':rows}
(OUT/'scoring-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
with (OUT/'scores.csv').open('w',encoding='utf-8-sig',newline='') as f:
    fields=['task','domain','official_rule_score_100','rule_items_passed','rule_items_total','gpt_6_1_sol_score_100','final_score_100','status','failed_rule_examples']
    writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');writer.writeheader()
    for row in rows:writer.writerow(dict(row,failed_rule_examples='; '.join(row['failed_rule_examples'])))
lines=['# WorkBuddy 桌面产物阶段评分','',
       f'覆盖已交付 {len(rows)}/120 题。其余 {120-len(rows)} 题不纳入本次均分，不将额度/中断失败当作能力零分。','',
       '## 指定模型评审状态','',
       '请求的模型是 GPT-6.1-Sol。本机 Codex 使用当前 ChatGPT 账号调用时明确返回 model_not_found：该型号不受支持。因此没有生成任何 GPT-6.1-Sol 判分，所有模型分、最终分均留空，未自动切换评审模型。',
       '已准备 30 题、315 项官方 rubric、14 张渲染截图、交互记录和产物文本的统一评审包。首次提交因输入过长被拒，压缩重复堆栈后因模型权限被拒；均未生成模型判分。','',
       '## 已完成的离线规则检查','',
       f'- Office：{len(office)} 题规则分均值 **{summary["office_rule_mean_100"]:.2f}/100**，其中 {summary["office_rule_full_pass_tasks"]} 题规则满分。该均值不是规则+LLM融合后的最终分。',
       f'- Web：{len(web)} 题已收集规则/页面/交互证据。存在规则项的题目合计通过 {summary["web_rule_checks_passed"]}/{summary["web_rule_checks_total"]} 项；其余大量 LLM/VLM/agent 项尚未评审，不能把规则通过率当成 Web 总分。','',
       '评分使用独立快照、官方测试与 scorer、禁网 Docker 容器，不修改原交付物，不重跑生成任务，不调用 DeepSeek 或 WorkBuddy 模型。',
       '桌面快照没有 Harbor agent.patch，Office 包装脚本末尾的存在性检查会退出 1；这里按已经完整生成的官方 score/reward/JUnit 文件验证规则分，而非把包装退出码直接作为模型零分。原始日志保留。','',
       '## 逐题结果','', '| 任务 | 官方规则分 / 规则项 | GPT-6.1-Sol 最终评审 |','|---|---:|---|']
for r in rows:
    value=f'{r["official_rule_score_100"]:.2f}/100' if r['official_rule_score_100'] is not None else f'{r["rule_items_passed"]}/{r["rule_items_total"]} 项（非总分）'
    lines.append(f'| {r["task"]} | {value} | 未运行：模型不可用 |')
lines+=['','## 可比性限制','',
        '这是已完成子集的一次桌面执行产物检查。存在账号/额度中断、部分续跑、宿主机依赖、不同完成时段及非随机完成子集，不能作为完整榜单分数或与其他 harness 直接得出优劣结论。',
        '详细文件：scores.csv、scoring-summary.json；每题目录保留官方规则日志、输出、提取证据和 Web 截图。']
(OUT/'report.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:v for k,v in summary.items() if k!='rows'},ensure_ascii=False))
