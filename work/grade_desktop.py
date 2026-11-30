"""Run official offline grading against frozen desktop artifacts, without model calls."""
import concurrent.futures
import importlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
REPO = PROJECT / 'work/workbuddy-bench'
BATCH = PROJECT / 'outputs/workbuddy-desktop-batch'
WORK = PROJECT / 'work/desktop-grading'
OUT = PROJECT / 'outputs/desktop-scores'
OUT.mkdir(parents=True, exist_ok=True)
state = json.loads((BATCH / 'state.json').read_text())
images = subprocess.check_output(['docker','image','ls','--format','{{.Repository}}:{{.Tag}}'],text=True).splitlines()

def package(name, directory):
    spec = importlib.util.spec_from_file_location(name, directory/'__init__.py', submodule_search_locations=[str(directory)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return name

office = REPO/'datasets/wb-bench-office-v1.0'
web = REPO/'datasets/wb-bench-web-v1.0'
package('desktop_office_verifier',office/'shared/verifier')
office_rule = importlib.import_module('desktop_office_verifier.rule')
package('desktop_web_verifier',web/'shared/verifier')
web_runtime = importlib.import_module('desktop_web_verifier.runtime')

def read_json(p):
    return json.loads(p.read_text()) if p.exists() else None

def grade(pair):
    task_id, item = pair
    domain, slug = task_id.split('/',1)
    source = REPO/'datasets'/f'wb-bench-{domain}-v1.0/tasks'/slug
    target = WORK/domain/slug
    target.mkdir(parents=True,exist_ok=True)
    logs = OUT/domain/slug
    logs.mkdir(parents=True,exist_ok=True)
    if (logs/'offline-result.json').exists():
        return read_json(logs/'offline-result.json')
    workspace = target/'workspace'
    if not workspace.exists():
        shutil.copytree(item['workspace'],workspace,symlinks=True,ignore=shutil.ignore_patterns('.git'))
    tests = target/'tests'
    if not tests.exists():
        shutil.copytree(source/'tests',tests,symlinks=True)
    candidates = [i for i in images if '__' in i and slug.lower().startswith(i.split('__')[0])]
    if not candidates and domain == 'web':
        # All Web task Dockerfiles share the same runtime layers; inputs are bind-mounted.
        candidates = [i for i in images if i.startswith('animated-explainer-l3-028__')]
    result = {'task':task_id,'domain':domain,'scope':'official_offline_rules','full_benchmark_score':None,'source_workspace':item['workspace']}
    if not candidates:
        result.update(status='grader_environment_missing',error='No cached task image')
        (logs/'offline-result.json').write_text(json.dumps(result,indent=2))
        return result
    image = candidates[0]
    result['image'] = image
    env = {}
    if domain == 'office':
        cfg = tomllib.loads((source/'tests/verifier.toml').read_text())
        env.update(cfg.get('env',{}))
        command = office_rule._rule_command(cfg['run']['command'])
    else:
        dest = tests/'web/web_verifier'
        if not dest.exists():shutil.copytree(web/'shared/verifier/container/web_verifier',dest)
        cfg = tomllib.loads((source/'task.toml').read_text())
        case_id = cfg['metadata']['source_case']
        case = read_json(tests/'web/verify-context/cases'/f'{case_id}.json')
        recipe = case['evaluation_spec']['scoring_recipe']
        definitions = recipe.get('checklist_items') or recipe.get('dimension_items') or []
        result['rubric_items'] = [{'id':x['id'],'judge_type':x.get('judge_type'),'penalty':x.get('penalty')} for x in definitions]
        env.update(PYTHONPATH='/tests/web',WEB_BENCH_CASE_ID=case_id,
                   WEB_BENCH_RUNTIME_CASE_PATH=f'/workspace/verify-context/cases/{case_id}.json',
                   WEB_BENCH_VERIFY_CONTEXT_ROOT='/workspace/verify-context',
                   WEB_BENCH_VERIFY_ASSETS_ROOT='/workspace/verify-assets',
                   WEB_BENCH_VERIFIER_CONFIG='/tests/web/verifier.toml',PLAYWRIGHT_BROWSERS_PATH='/ms-playwright')
        command = web_runtime.setup_command(tests_dir='/tests',verifier_dir='/logs/verifier',case_id=case_id)
        command += '\nset +e\n'
        for module, log in [('runtime.browser.visual_evidence','visual_evidence'),('runtime.browser.workflow_trace','workflow_trace'),('rule_judge.evidence','rule_evidence'),('rule_judge','rule_judge')]:
            command += f'python3 -m web_verifier.{module} > /logs/verifier/{log}.log 2>&1\necho "$?" > /logs/verifier/{log}.exit\n'
        command += 'cp /app/.eval-results.json /logs/verifier/rule-items.json 2>/dev/null || true\n'
    script = target/'grade.sh'
    script.write_text(command)
    cmd = ['docker','run','--rm','--platform','linux/amd64','--network','none','--cpus','2','--memory','4g','--pids-limit','512',
           '-v',f'{workspace}:/workspace','-v',f'{tests}:/tests:ro','-v',f'{logs}:/logs/verifier','-v',f'{script}:/grade.sh:ro','-w','/workspace']
    for k,v in env.items():cmd += ['-e',f'{k}={v}']
    cmd += [image,'bash','/grade.sh']
    try:
        p = subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=900)
        (logs/'docker.log').write_text(p.stdout)
        result['container_exit'] = p.returncode
        if domain == 'office':
            raw = read_json(logs/'reward.json') or read_json(logs/'score.json')
            if raw:
                result['official_rule_output'] = raw
                result['rule_score'] = raw.get('reward',raw.get('test_pass_rate'))
                result['status'] = 'scored' if p.returncode==0 else 'grader_error'
            else:result.update(status='grader_error',error='Official scorer did not produce reward.json')
        else:
            values = read_json(logs/'rule-items.json') or {}
            rules = [x for x in result['rubric_items'] if x['judge_type']=='rule']
            result['rule_items'] = {x['id']:values.get(x['id']) for x in rules}
            result['rule_passed'] = sum((values.get(x['id']) or {}).get('status')=='pass' for x in rules)
            result['rule_total'] = len(rules)
            result['unreviewed_items'] = [x for x in result['rubric_items'] if x['judge_type']!='rule']
            exits = {n:(logs/f'{n}.exit').read_text().strip() if (logs/f'{n}.exit').exists() else 'missing' for n in ['visual_evidence','workflow_trace','rule_evidence','rule_judge']}
            result['stage_exits'] = exits
            result['status'] = 'partial_rules_only' if p.returncode==0 and exits['rule_judge']=='0' and exits['rule_evidence']=='0' else 'grader_error'
    except subprocess.TimeoutExpired:
        result.update(status='grader_timeout',error='900 second grading timeout')
    (logs/'offline-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(task_id,result['status'],result.get('rule_score',f"{result.get('rule_passed')}/{result.get('rule_total')}"),flush=True)
    return result

tasks = [(k,v) for k,v in state.items() if v['status']=='completed_unscored']
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(grade,tasks))
summary = {'scope':'completed desktop tasks only; official deterministic rule checks; no LLM/VLM/agent judging',
           'completed_submissions':len(tasks),'uncompleted_not_scored':120-len(tasks),'results':results}
(OUT/'results.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
print('DONE',OUT/'results.json',flush=True)
