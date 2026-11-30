import csv
import json
import statistics
from pathlib import Path

O=Path(__file__).resolve().parent.parent/'outputs/desktop-scores'
rows={}
for f in [O/'final-scoring-summary.json',*sorted(O.glob('history/*/new-final-summary.json')),O/'new-final-summary.json']:
    if not f.exists():continue
    for r in json.loads(f.read_text())['rows']:
        rows[r['task']]={'task':r['task'],'domain':r['domain'],'score_100':r['final_score_100'],'source':str(f.relative_to(O))}
q=O/'office/html-report-quadrant-ppt/final-score.json'
if q.exists():
    d=json.loads(q.read_text());rows[d['task']]={'task':d['task'],'domain':'office','score_100':d['final_score_100'],'source':str(q.relative_to(O))}
summary={'judge_model':'gpt-5.6-sol','scored_tasks':len(rows),'remaining_unscored_of_120':120-len(rows),'subset_mean_100':round(statistics.mean(r['score_100'] for r in rows.values()),2),'domain_summary':{domain:{'tasks':sum(r['domain']==domain for r in rows.values()),'mean_100':round(statistics.mean(r['score_100'] for r in rows.values() if r['domain']==domain),2)} for domain in ('office','web')},'rows':list(rows.values()),'limitations':'Completed non-random subset; independent batch evidence reviews using official merge formulas, not certified official leaderboard scores. Insufficient evidence fails.'}
(O/'cumulative-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
with (O/'cumulative-scores.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=['task','domain','score_100','source']);w.writeheader();w.writerows(rows.values())
print(json.dumps({k:v for k,v in summary.items() if k!='rows'},ensure_ascii=False))
