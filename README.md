# meta-tuning-engine

Agent 配置自动优化的实证研究。仓库包含离线配置搜索、可审计评测、策略库和 DSH 配置注入插件。

- **当前处于 M3 方案冻结前。** G0 v1.1 共记录 648 个 episode，646 个有效。C1 有 2/3 基座达到门槛，C2 增益为 1.39 个百分点，低于 3 个百分点门槛。按预注册规则执行 DOWNGRADE，保留配置自动优化与门禁方法论，取消画像预测和 M5。详见 [G0 v1.1 决议](docs/g0-decision-v11.md)、[测量效度审计](docs/g0-measurement-audit.md)和[环境状态](docs/environment-status.md)。
- 本轮实施与 M3 冻结前任务见[迭代方案](docs/iteration-plan.md)。工作区另附《创新点.md》和《开发实验方案.md》。

## 结构

```
packages/
  action-space/            配置 schema、校验、可用性裁剪、枚举（已实现 + 单测）
  runner/                  最小 ReAct 评测执行器（ReAct 循环 + mock 工具 + 配置注入 + infra 重试）
  search/                  奖励函数 + successive halving 搜索 + 等预算随机对照 + 实验产物三件套落盘/校验（已实现 + 单测）
  policy-store/            策略库 JSON 读写（policies.json 保存 v1.0 的插件验证样例）
  plugin-meta-controller/  DSH 元控制器插件（persona preset + agent/created select + reasoning 注入）
                           与 g0-tools（G0 mock 工具的 DSH 通道，供一致性校验）
tasks/
  g0/                      12 个门禁任务（manifest 已冻结入协议）
  dev/                     M3 搜索用任务集（18/18 新任务 + g0 12 = 30，构造规范见其 README）
  test/                    30 个已冻结的保留任务，M3 超参冻结后只跑一次
configs/                   基座清单与可用性矩阵（实测填写）
experiments/               每次运行一个目录，产物规范见其 README
analysis/                  G0 v1.1 离线核验与 v1.0 历史效度审计
docs/                      G0 协议、spike 记录、决议、环境状态、迭代方案
scripts/                   G0 流水线 / M2 验证 / 一致性校验 / 搜索 CLI
vendor/deepseek-harness/   DSH 源码（gitignore，commit 锁定）
```

## 快速开始

```bash
# 前置：Node.js 24 与 pnpm 12.18.0
pnpm install --frozen-lockfile
pnpm build        # 拓扑序构建各包
pnpm test         # Vitest 回归与判定器正反例自测
pnpm typecheck    # 需先 build（workspace 依赖走 dist）

# G0 v1.1 已有产物的离线核验，无需密钥
node --import tsx/esm analysis/v11_recompute.ts

# M2 验证（无密钥，需 vendor/deepseek-harness 已构建）
cd vendor/deepseek-harness
node --import tsx/esm ../../scripts/verify-plugin.ts            # 三维度注入验证
node --import tsx/esm ../../scripts/verify-consistency-smoke.ts # 一致性通道冒烟

# M3 配置搜索（零 API 验证，无需密钥）
node --import tsx/esm scripts/run-search.ts --dry-run              # 配置及候选轮次
node --import tsx/esm scripts/run-search.ts --self-test            # 零 API 端到端验证产物三件套
```

正式 G0 运行遵循[冻结协议](docs/g0-protocol.md)。M3 真实跑批需先完成方法与预算冻结并获得批准，详细条件见[迭代方案](docs/iteration-plan.md)。API 密钥存放在 Git 忽略的 `.env`（参考 `.env.example`）。

## 纪律

1. G0 协议已冻结：改判据/参数 = 实验作废，偏离走协议 §8 流程；
2. test 任务集只跑一次（M3 超参冻结后）；
3. experiments/ 产物必须带配置快照 + seed + commit hash；
4. DSH 锁定 commit（docs/dsh-commit.lock），升级前跑回归；
5. `infra_error` 排除于指标分母外并留痕，补跑一次仍失败时按各自协议处理。G0 记录并上报，现有 M3 执行器中止并保留产物；
6. M3 真实跑批需 30 任务集、冻结校验通过、`--approval` 批准留痕与 `.env` 密钥，禁止无批准自动执行。
