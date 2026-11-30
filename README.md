# WorkBuddy Bench Evaluation Toolkit

用于在 macOS 上执行并评分 WorkBuddy Bench：Web 70 题与 Office 50 题。

## 评测配置

- 执行模型：DeepSeek V4.1 Flash
- WorkBuddy 权限：允许完全访问
- 单题超时：25 分钟
- 规则评分：WorkBuddy Bench 官方 rule checks
- 语义评分：GPT-5.6-Sol
- 最终得分：按每题官方 recipe 合并

桌面执行阶段不使用 DeepSeek API。模型调用发生在 WorkBuddy 客户端内，消耗当前 WorkBuddy 账号额度。

## 1. 克隆工具仓库

```bash
git clone https://github.com/ZhangJF0812/workbuddy-bench-eval-toolkit.git
cd workbuddy-bench-eval-toolkit
```

## 2. 放入冻结评测集

从团队评测平台下载 WorkBuddy Bench 冻结版本，将仓库内容放到：

```text
work/workbuddy-bench/
```

创建 Python 环境：

```bash
cd work/workbuddy-bench
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -e .
cd ../..
```

安装桌面执行器依赖：

```bash
cd outputs/workbuddy-desktop-batch
npm init -y
npm install playwright-core --ignore-scripts --no-audit --no-fund
cd ../..
```

## 3. 准备题目

```bash
work/workbuddy-bench/.venv/bin/python \
  outputs/workbuddy-desktop-batch/prepare.py
```

成功标志：`manifest.json` 包含 Web 70 与 Office 50；`work/desktop-runs/` 下生成每题独立 workspace。

## 4. 启动 WorkBuddy

```bash
open -a "/Applications/WorkBuddy.app" --args \
  --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port=9228

curl http://127.0.0.1:9228/json/version
```

在 WorkBuddy 中选择 `Deepseek-V4.1-Flash`，并开启“允许完全访问”。

## 5. 单题冒烟测试

```bash
work/workbuddy-bench/.venv/bin/python \
  outputs/workbuddy-desktop-batch/prepare.py \
  --task drug-inventory-split-L2-006

cd outputs/workbuddy-desktop-batch
node run.mjs --manifest manifest-smoke.json --execute --limit 1
```

成功标志：候选 workspace 中生成交付文件与 `_workbuddy_done.json`，其中包含 `{"done": true}`。

## 6. 全量执行

```bash
cd outputs/workbuddy-desktop-batch
node parallel.mjs --execute --auto --timeout-minutes 25
```

保守并发：

```bash
node parallel.mjs --execute --concurrency 3 --timeout-minutes 25
```

## 7. 中断恢复

```bash
cd ../..
work/workbuddy-bench/.venv/bin/python \
  outputs/workbuddy-desktop-batch/resume-paused.py
```

换账号后：

```bash
work/workbuddy-bench/.venv/bin/python \
  outputs/workbuddy-desktop-batch/resume-account.py
```

## 8. 完整评分

先打开 OrbStack，并确认 Codex CLI 能调用 GPT-5.6-Sol：

```bash
open -a OrbStack
docker info
codex exec --ephemeral --sandbox read-only \
  -m gpt-5.6-sol "只回复 OK"
```

执行评分链路：

```bash
PY=work/workbuddy-bench/.venv/bin/python
$PY work/grade_desktop.py
$PY work/summarize_desktop_scores.py
$PY work/prepare_gpt_judge.py
$PY work/run_gpt_judge.py
$PY work/aggregate_gpt_scores.py
$PY work/combine_desktop_scores.py
```

最终文件：

```text
outputs/desktop-scores/cumulative-scores.csv
outputs/desktop-scores/cumulative-summary.json
```

## 目录说明

```text
outputs/workbuddy-desktop-batch/   WorkBuddy 执行、并发与恢复脚本
work/                              规则评分、语义评分与结果合并脚本
work/desktop-runs/                 每题公开输入及候选产物
work/desktop-grading/              冻结后的评分工作区
outputs/desktop-scores/            逐题与汇总分数
```

