# analysis/

## 选择稳定性研究与复现（2026-12-19）

[论文、证据表与复现命令](../docs/paper/README.md)。运行 `analysis/.venv/Scripts/python.exe -X utf8 analysis/verify_paper.py` 只读核对结果和文件哈希。加 `--recompute` 重算两版 G0 的回放与功效。加 `--external` 先执行 fetch-arb-dev.ps1、fetch-mobile-labels.ps1、fetch-telecom.ps1 和 fetch-airline.ps1，核对四个公开来源。主动选样与多重覆盖需要 SciPy。测试依赖与 Python 3.12 的隔离安装命令见[复算说明](../docs/paper/README.md)。加 `--local-retail` 需本机的原校准记录和固定 τ² 环境。所有复算均不调用付费推理。

[航空抽检工具](../docs/paper/airline-adjudication.md)在公开来源已就绪后可运行 `analysis/.venv/Scripts/python.exe -X utf8 analysis/airline_draw.py audit`。该命令只核对固定验证比较，不生成抽检样本。完整模拟原文未随 v9 发布，不能直接对未审记录补作人评。

[补充结果表](../docs/paper/data-tables.md)涵盖分歧分解、候选前二名、单项判据消融、题量曲线和限额结果。[开发排程](../docs/paper/retail-design.json)由 plan_retail_panel.py 离线生成，未触发请求。paired_search_blocks.py 处理多个独立搜索共用的终评，输入契约见[前瞻方案](../docs/paper/protocol.md)。两者均不改变现有冻结规则或单次终评入口。

## G0 v1.1 离线核验

安装仓库依赖后，在仓库根目录执行以下命令。默认读取 `experiments/2026-11-19-m1-g0-full`，也可将 G0 v1.1 归档目录作为参数传入。

```bash
node --import tsx/esm analysis/v11_recompute.ts
```

命令读取实验三件套，校验完整的任务坐标，并从 `episodes.jsonl` 独立重算判据，与 `report.json` 核对。缺文件、矩阵缺格或报告不一致时返回非零。预期结果为 648 条记录、646 条有效、2 条 `infra_error`，C1 有 2/3 个基座达标，`delta = 0.0139`，决策为 `DOWNGRADE`。历史快照的版本字段误标在[决议的原始数据一节](../docs/g0-decision-v11.md#6-原始数据)有记录。

## G0 v1.0 历史审计

配置选型的只读回放命令、判定证据与晋级变化见[复核与重跑预注册草案](../docs/review-vs-rerun-preregistration.md)。Retail 校准使用独立的上游 Python 3.12 环境。

Retail 的零 API 验证入口包括 `check-retail-db.py`、`test_retail_agent.py` 和 `check-retail-development.py`。第三个入口在开发题上连通本地 Agent、官方工具状态和两种配对评分。`check-retail-metered.py` 用同一题的本地假回复验证 Agent、模拟用户和语言判据进入同一本费用账。固定版本及环境参数见[外部开发校准](../docs/review-vs-rerun-preregistration.md#第-2-周外部开发校准)。


开发校准使用 `--file-bridge` 时，每个请求文件在 Luna 名额预留成功后才发布，文件里的 `attempt_id` 可与费用账本核对。正常回复文件包含 `agent_id` 和字符串 `response`。若已派发的子智能体因读取失败等原因无法完成，回复写入该次的 `agent_id` 和 `"retry": true`。入口结算这次调用，再申请新名额并发布同一份完整提示。默认每条开发轨迹最多六次模拟尝试，模拟与初判合计最多七次调用。混合操作另支持显式 `--agent-attempts 32 --simulator-attempts 18`，对应 64 编排步和至多 19 个 Luna 模拟与初判名额，独立复核另记。较长的开发校准可显式使用 `--simulator-attempts 12`，模拟与初判总额度为十三次，快照记录新上限。报告将 Luna 的已结算与待确认数量和人民币费用分别列出。

可先核算两基座、六配置初始队列的预留和 Luna 上限：

```bash
python -X utf8 analysis/quote-retail-development-cohort.py analysis/out 34 107
```

供应商结算归档可按请求编号与日志离线核对：

```bash
python -X utf8 analysis/reconcile-retail-costs.py <费用账本 JSONL> --receipts <本地账单 JSONL>
```

等价的本地账单行需要 `provider_request_id`、精确到微元的非负整数 `cny_micros` 和用于人工回查的 `receipt_ref`。先从已确认的供应商账单整理这些字段，费用估算值不得作为实扣输入。缺少请求编号或匹配账单的调用保留原预留金额。命令拒绝重复或冲突的供应商编号，仅输出对账报告，不追加结算行。省略 `--receipts` 可先清点待对账请求，`--summary-only` 可省略私有路径及逐笔明细。

本机真实开发轨迹可只读汇总。输出包含截断、基础设施错误、可比较的重跑对和有来源哈希的同轨迹盲判记录。人工登记的模拟用户偏离会从重跑对中排除，原始运行状态仍保留。工具输出和原日志留在本地忽略目录。

```bash
python -X utf8 analysis/summarize-retail-calibration.py analysis/out --annotations analysis/retail-calibration-annotations.json
```

`g0_artifact_sensitivity.ts` 用于测量效度审计。`g0_report.py` 读取已作废的 v1.0 全量与修复产物，用于复现当时的热力图和 bootstrap 摘要。历史结果仅作效度审计证据。

运行历史 Python 脚本时，在 `analysis/` 下用 uv 安装 Python 3.11 环境。

```bash
uv venv --python 3.11
# 本机直连 pypi.org 会挂起；npmmirror 无 PyPI simple 索引（404）、清华源 403，
# 实测阿里云镜像可用（2026-11-10）。uv 需 --native-tls 信任系统证书库（代理 MITM）。
uv pip install --native-tls --default-index https://mirrors.aliyun.com/pypi/simple/ pandas scipy scikit-learn matplotlib
```

不要用系统 Python 3.14（PyTorch/LLaMA-Factory 无对应 wheel）。
本机代理 MITM 环境下 requests/httpx 需设 `SSL_CERT_FILE` 指向代理根证书。

## 留出终评统计

Retail 开发归档可以直接生成盲审材料。使用固定上游 Python 环境，对显式列出的开发运行目录重放官方 DB，核对快照、轨迹坐标及报告，验证通过后才生成新目录。DB 失败或无语言断言的结果写入私有自动分，评审只接收公共材料。私有索引另记原始轨迹文件的 SHA-256，回收时保留这一来源。

```bash
python -X utf8 analysis/export-retail-calibration-review.py analysis/out/new-review analysis/out/retail-calibration-deepseek-107-seed7-greeting-v3
```

校准时可用 `node --import tsx/esm analysis/retail-blind-review-worker.ts <单条匿名材料 JSONL> <新目录>` 预留一次 Luna 复核并发布 `request.txt`。派发评审后向标准输入写一行包含 `agent_id` 和评审对象 `response` 的 JSON。即使回复失败也保留已使用的名额和原回复。可核对的结果和桥接耗时写到 `result.json`。单次校准复核账本与正式三组的预算文件分开。

本地盲审材料导出与最终判定回收：

```bash
uv run --no-project --python 3.11 --offline python analysis/blind_retail_review.py export episodes.jsonl blind-review
uv run --no-project --python 3.11 --offline python analysis/blind_retail_review.py collect blind-review/private reviewed.jsonl judged.jsonl
```

导出输入的每行包含 `base`、`config_id`、`task_id`、`seed`、已独立核验的布尔 `db_success`、任务的 `assertions` 字符串列表和 `messages`。只给评审 `review_packets.jsonl`，索引和自动分保留在 `private/` 下。回收输入每行含 `case_id`、与断言顺序对应的 `assertion_verdicts`（布尔或 `null`）及整数 `review_seconds`，使用已达成一致或裁决后的结论。

```bash
uv run --no-project --python 3.11 --offline python analysis/paired_holdout.py split.json selected.json judged.jsonl
```

- `split.json` 的 `held_out` 是 `task_id`、`family` 记录列表。
- `selected.json` 含种子列表 `seeds`，以及按基座和方法索引的 `bases`。每组提供 `config_id`、`search_cny_micros` 和 `search_cap_cny_micros`。三种主方法为 `targeted_review`、`extra_rerun` 和 `random_review`。
- `judged.jsonl` 每行给出 `base`、`config_id`、`task_id`、`seed` 和布尔 `success`。无法判定时 `success` 为 `null`，并带 `issue`（`infra_error`、`sandbox_error`、`insufficient_evidence` 或 `judge_error`）。

命令输出带输入哈希的 JSON，可以复核实际搜索支出、原始成功数、按任务配对的差值、家族重采样 95% 与双比较校正后 97.5% 区间及缺失数据的敏感性界限。它不运行模型或读取原始轨迹。

用已有 Matplotlib 的分析环境制图，输入为上述命令输出的报告 JSON。

```bash
python analysis/plot_holdout_effect_cost.py holdout-report.json holdout-effect-cost.pdf
```

支持 PNG、SVG、PDF。用合成数据验证版式时加 `--fixture`，制图会标明示例数据。
