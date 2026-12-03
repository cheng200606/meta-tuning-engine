# G0 门禁决议 v1.1（2026-11-20，协议 v1.1 重跑后）

| 项 | 值 |
|---|---|
| 协议 | v1.1（偏离单 DEV-01：判定器语义等价匹配 + run_js CommonJS 垫片，见第 11 节） |
| 实验 | experiments/2026-11-19-m1-g0-full/（648 条记录，646 条有效，记录合计 3,757,473 tokens，费用估算约 ¥51） |
| v1.0 数据 | 作废，保留为审计证据（experiments/2026-11-10-m1-g0-full/） |
| 独立复核 | analysis/v11_recompute.ts 直接从 episodes.jsonl 重算，与流水线 report.json 逐项一致 |
| 状态 | **决议生效：DOWNGRADE（C1 only）**——按协议 §5.3 预注册规则自动得出 |

## 1. 判据结果

| 判据 | 阈值 | v1.0（已作废） | **v1.1 重跑** | 结果 |
|---|---|---|---|---|
| C1 配置敏感性 | 至少 2 个基座 gap ≥ 0.10 | 3/3（含测量假象） | **2/3 达标**，DeepSeek 0.292、Qwen 0.333、GLM 0.083 | **通过** |
| C2 差异化前提 | delta ≥ 0.03 | 0.0556（假象驱动） | **0.0139** | **不通过** |

**预注册决策（协议 §5.3）：C1 ∧ ¬C2 → 降级：保留「配置自动优化」实证线，砍画像预测线，M5 取消。**

G0 覆盖 3 个基座、每基座 9 个配置，共 27 格。差异化增益按协议的实务门槛判定，结论适用于本次实验范围。

## 2. r(b,c) 矩阵（v1.1）

Qwen 的 `constrained-p1` 和 `constrained-p3` 各有一条终态 `infra_error`，这两格有效样本各 23 条，其余 25 格各 24 条。

| 配置 | deepseek-v3 | qwen3-8b | glm-4.5-air |
|---|---|---|---|
| concise-p1 | .708 | .292 | 1.000 |
| concise-p2 | .750 | .250 | .958 |
| concise-p3 | .833 | .250 | 1.000 |
| **step_by_step-p1** | **1.000** | .542 | .917 |
| step_by_step-p2 | .958 | **.583** | 1.000 |
| step_by_step-p3 | **1.000** | .500 | 1.000 |
| constrained-p1 | .833 | .261 | 1.000 |
| constrained-p2 | .750 | .333 | 1.000 |
| constrained-p3 | .792 | .304 | 1.000 |

- per-model best 为 DeepSeek `step_by_step-p1`（24/24）、Qwen `step_by_step-p2`、GLM `concise-p3`（按协议的平局规则选出）。
- c_global = step_by_step-p2（均值 0.847）
- delta = 0.0139 ——落在 DEV-01 预期区间 0.000–0.028 内（预判命中）

## 3. 与 v1.0 的对照：审计预测逐项兑现

| 预测（DEV-01 / measurement-audit） | v1.1 实测 | 兑现 |
|---|---|---|
| C1 仍通过（qwen 证据干净） | qwen gap 0.333 | ✅ |
| GLM 的「偏好 concise」受测量假象影响 | GLM gap 从历史合并口径的 0.167 降至 0.083，低于 C1 单基座门槛 | 方向一致 |
| delta 落在 0.000–0.028 | 0.0139 | ✅ |
| strict-yes 假象被判定器吸收 | 阶段 A：18 → 0 | ✅ |
| module 错误被垫片吸收 | 阶段 A：31 → 0（残余 4 例 require 由垫片扩展吸收） | ✅ |

DeepSeek 与 Qwen 按协议选出的最优配置都采用 `step_by_step`。逐基座择优的平均增益为 1.39 个百分点，低于预设门槛。

## 4. 修订后的项目主张

1. DeepSeek 和 Qwen 的完成率极差都超过 10 个百分点，达到 C1 的预注册门槛，支持继续研究运行配置对任务完成率的影响。
2. 在本轮观察到的 12 个任务及 9 个配置上，逐基座选配的增益低于 C2 的 3 个百分点门槛。
3. M5（画像预测与 LoRA 微调）取消。研究聚焦 Agent 配置自动优化的实证评估，以及如何用预注册门禁、效度审计和重测裁决项目主张。

## 5. infra 与预算

- 归档中有 2 条补跑后仍为 `infra_error` 的记录，均为 Qwen 的 `g0-code-04`（seed 1）。报告记录的终态为网络请求失败，两条记录均排除于完成率分母外。已有归档记录的是补跑终态，初次失败后恢复的次数无法从中独立复核。
- 归档合计 3,757,473 tokens，按上界单价估算约 ¥51，符合批准预算。
- 本轮总预算执行：G0 v1.0 ¥51 + 修复诊断 ¥13 + v1.1 重跑 ¥51 ≈ **¥115**（协议默认上限 ¥150 内）。

## 6. 原始数据

- experiments/2026-11-19-m1-g0-full/{config.snapshot.json, episodes.jsonl, report.json}
- 阶段 A 诊断：experiments/2026-11-19-m1-g0-diag-dev01/
- 审计与偏离：docs/g0-measurement-audit.md、docs/m3-deviation-01-judger-robustness.md、docs/g0-protocol.md §11
- 快照的 `protocol` 字段因当时的流水线硬编码写成 `g0-protocol.md v1.0`。快照记录的提交 `175150c8a8133c0dc8e42606eef007dffc8935ec` 已包含 DEV-01 和协议 v1.1，其归档按本决议作为 v1.1 使用。原始快照保留，核验时提示这一误标。
- 复现命令为 `node --import tsx/esm analysis/v11_recompute.ts experiments/2026-11-19-m1-g0-full`。

## 7. 签字

- [ ] 组长确认 v1.1 决议（DOWNGRADE，砍 M5）——口头批准于 2026-11-19 会话内已给出（「继续完成任务，推进到下一个阶段」），待补签

组长签字：＿＿＿＿＿＿　日期：＿＿＿＿＿＿
