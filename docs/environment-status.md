# 环境与开发状态

## 配置选择研究（2026-12-03）

第 1 周零 API 回放已完成。历史 G0 v1.0 归档中的 18 条格式误判可以复现晋级变化，31 条沙箱兼容故障单列，6 条证据不足保留未判状态。搜索入口已按任务类别交错采样，并对每轮晋级使用固定名额和确定性平局规则。冻结清单校验兼容 Windows CRLF 检出。[回放命令、结果表与预注册草案](review-vs-rerun-preregistration.md)

Retail 候选划分已从固定提交复现。12 道开发题的参考动作全部通过本地终态校验。开发集 5/12、留出集 8/24 道题有实际语言断言。六配置的候选 Agent 已接入官方本地编排器。用户已批准 ¥100 开发校准上限，并授权 GPT-6 Luna 子智能体承担模拟用户和语言判定。真实运行前继续核对账户费率和请求限额。

已用账户的只读模型列表验证 DeepSeek `deepseek-flash` 和硅基流动 `Qwen/Qwen3-8B` 均可见。Luna 模拟用户和语言判据通过合成案例。模型列表成功意味着账号可见，推理可用性和实际计费仍待测量。

2026-12-04 首条 DeepSeek 开发轨迹（题 76、`concise-p3`、种子 7）收到 6 个推理响应，记录 34,604 个输入 token（26,624 个缓存命中）和 801 个输出 token。按公开峰时费率估算 ¥0.023435，账本预留 ¥12.607488，账户实扣仍待对账。该轨迹未生成终评，初版只记录了通用运行异常，未保存部分轨迹。此次实测只作为成本及调用上限的可行性证据。随后为截断和传输故障分别补上了状态，并保留部分轨迹。Qwen 真实费用及两基座配对数据仍待采集。

同题、同配置、同种子的第二次开发校准将 Agent 调用上限提高到 16。13 个 DeepSeek 响应的公开费率估算为 ¥0.032136，预留 ¥27.316224。第六次 Luna 用户回复为自然告别，编排器触及模拟用户调用上限，结果记为截断。归档保留 32 条消息。独立离线诊断中，官方终态判据重放为 1，匿名 Luna 语言判据确认了唯一断言（告知用户烤炉合计为 $1,939.05）。这两个诊断值不计入配置成功率。修订后的模拟用户提示要求结束时返回精确标记，对原结束场景单独复演通过。

第三次使用修订提示，9 个 DeepSeek 响应，4 次 Luna 用户模拟与 1 次盲判。轨迹以 `user_stop` 正常结束，官方终态与语言断言均通过。本轮 API 估算 ¥0.024544，预留 ¥18.911232。模拟用户首轮在未被询问时提供了验证信息，记为协议偏离。这条轨迹用于验证端到端编排及成本，未进入配置对照。

同版提示也走通了题 34 的纯终态路径。8 个 DeepSeek 响应、5 次 Luna 用户模拟，官方 DB 终态通过，未请求语言判定。API 估算 ¥0.016961，预留 ¥16.809984。两条完成轨迹覆盖了纯 DB 判定和 DB 加语言判定。题 76 的两条可诊断轨迹使用不同的模拟用户提示，且完成轨迹有首轮验证信息提前披露，暂不能用它们估计同条件运行波动。

截至此轮，DeepSeek 共 36 个推理响应。按公开峰时费率合计估算 ¥0.097076，账本未结算预留 ¥75.644928，账户实扣待对账。Luna 调用次数和耗时单列，人民币金额未知。账本已实测会在发请求前拒绝再预留一条 16 次请求轨迹（总预留将达 ¥109.264896）。继续批量校准需要可归因的账单、经过验证的更紧上界或有证据支持的更短流程。Qwen 账户适用费率仍待核对。正式同预算对照和留出终评尚未开始。

### 开发校准续跑（2026-12-04）

| 证据 | 结果 |
| --- | --- |
| DeepSeek，题 34，`concise-p3`，名义种子 7、11 | 两条轨迹均通过 DB，分别耗用 8 和 9 次推理、5 和 6 次模拟。对话和调用路径有变化。种子 11 首轮提前提供了姓名，暂不作为受控运行波动估计。 |
| DeepSeek，题 76，同一条已结束轨迹 | 证据式盲判和原 Luna 语言判分均通过。复核在匿名对话中找到 Agent 明确告知总额 $1,939.05 的原句。这一例未见判定分歧。两次使用不同判分提示，均由 Luna 执行。 |
| Qwen，题 34，`concise-p3` 种子 7、11，`constrained-p3` 种子 7 | 三条轨迹均在身份核验时使用了用户未提供的参数，两次查询均由 Retail 工具返回用户不存在，DB 终态失败。 |
| Qwen，题 76，`concise-p3` 种子 7 | 同样在身份核验环节结束。DB 失败已经决定联合得分，按标准流程跳过语言判分。 |

后续校准只在固定问候轮暂不提供用户情景里的身份核验字段。从后续轮开始，Luna 仍按情景回答 Agent 明确提出的核验问题。该改动之后的轨迹单独记载协议版本。已开放六个配置的校准命令，当前这批轨迹用于区分执行失败与判错，并未用于比较基座或配置的表现。

供应商的余额接口确认 DeepSeek 账户币种为 CNY。45 次 DeepSeek 推理估算合计 ¥0.113798，原账本预留 ¥94.556160。按实际返回的 token 及峰时未命中价算得保守费用上界 ¥0.675248，账户实扣待核对。Qwen 的 8 次推理均使用官网公示输入与输出费率为零的模型。Luna 人民币费用未知，单列次数和每次等待耗时。[预算控制与供应商计费来源](review-vs-rerun-preregistration.md#第-2-周外部开发校准)

### Qwen 首轮固定输入复测（2026-12-06）

从题 34、种子 7 的已存失败轨迹提取相同的首轮用户发言，用原候选系统提示和工具定义重建请求。每个变体只发一次请求，不执行返回的工具动作，逐次保存输入、响应和用量。

| 变化 | Qwen 响应 |
| --- | --- |
| 原请求 | 调用邮箱查询，参数为占位邮箱 |
| 显式指定 `tool_choice=auto` | 相同工具和参数 |
| 增加规则，缺少核验信息时先询问用户 | 相同工具和参数 |
| 允许面向用户的自然语言，工具参数仍用 JSON | 相同工具和参数 |
| 暂不向模型提供工具定义 | 请求邮箱，或姓名加邮编 |

五次请求均走硅基流动零费率检查及用量账本。证据支持这条输入的首轮错误与工具定义是否可用有关。该复测只有单一输入，无法区分模型和托管端工具模板各自的作用。暂不提供工具的结果用于定位原因，尚未作为六配置共同协议。原有 DB 失败按执行错误记录。复测未运行留出任务或新增语言判分。

### 两基座固定身份核验条件（2026-12-06）

用题 34 的同一条首轮发言、系统提示和工具定义做两项固定输入诊断。首轮暂不提供工具时，DeepSeek 和 Qwen 都要求用户提供核验信息。随后给两家相同的存档核验问答并恢复工具，两家均选择按姓名和邮编查询，且三个参数均与用户发言一致。此处核对的是响应和调用参数，固定输入诊断未执行查询。DeepSeek 两次调用估算合计 ¥0.002581，Qwen 两次均通过公开零费率检查。四笔请求有独立响应和用量记录。

校准入口以 `--text-first-turn` 开启实验条件，首个用户回合仅允许文本回复，下一回合恢复工具。默认仍使用原协议。两种协议的轨迹分开保存，首轮改动不用于正式配置排名。六个配置均通过了首轮工具隐藏和次轮恢复的本地回归检查。

真实交互的 Qwen 题 34（`concise-p3`，种子 7）并未稳定复现固定输入的首轮行为。首轮未调用工具，但输出了含占位身份的 JSON。Luna 随后在未被询问时提供真实情景身份，下一轮又复制了 Agent 的 JSON。查询后来成功进入订单读取，6 次已交付的 Luna 回合后轨迹触及上限，记为截断。5 个工具调用均为身份或订单查询，23 条消息的部分轨迹本地重放 DB 得 0，保留作诊断。11 次 Qwen 推理按官网费率估算 ¥0。另有一次 Luna 因无法读取材料而返回错误，重派才交付第五回合。该条件还有交互可靠性问题，尚无足够证据替换正式协议。

## 当前阶段（2026-11-20）

**M0–M2.1 工程已交付，项目处于 M3 方案冻结前。** M3 已具备搜索器、随机对照与产物校验，dev 30 项及冻结保留任务 30 项齐备。正式超参和独立预算待批准，保留集待冻结后进行一次正式评测。当前工程和实验的优先级见[迭代方案](iteration-plan.md)。

| 项 | 当前状态 | 证据 |
|---|---|---|
| G0 v1.1 | 648 条，646 有效，2 条补跑后仍失败 | DeepSeek 和 Qwen 达到 C1 阈值（2/3），GLM gap 为 8.33 个百分点。差异化增益 1.39 个百分点，低于 C2 的 3 个百分点门槛。预注册决策 DOWNGRADE，取消画像预测和 M5。[决议](g0-decision-v11.md) |
| DEV-01 | 完成诊断与全量重测，正式签字待补 | 已记录判定器语义健壮化与 CommonJS 垫片。G0 累计费用估算约 ¥115，协议上限 ¥150。[偏离单](m3-deviation-01-judger-robustness.md) |
| G0 归档核验 | `analysis/v11_recompute.ts` 独立复算并核对三件套 | 归档快照误标的协议版本已在决议中说明。新快照从冻结文档读取版本。[复现步骤](../analysis/README.md) |
| M2 策略与注入 | DSH 三维度注入已验证 | `policies.json` 保留 v1.0 插件验证样例。历史双通道验证覆盖 DeepSeek 的 24 个 episode。[DSH 验证记录](dsh-spike.md) |
| M3 保留集 | 已冻结，30 项（10/10/10） | 已完成 90 项判定器自测。保留集的正式评测受冻结纪律约束。[冻结记录](../tasks/test/README.md) |

## 历史实测记录

以下条目保留对应日期的验收结果。v1.0 数据已作废并留档用于测量效度审计。

| 项 | 状态 | 证据/备注 |
|---|---|---|
| Node | ✅ v24.16.0 | 满足 DSH engines >=24.9 |
| pnpm | ✅ 12.18.0（npm 全局）；DSH 用 corepack 按 packageManager 调 11.28.5 | corepack enable 因 Program Files 权限失败，改 `npm i -g pnpm`（全局目录在用户 AppData，可写） |
| 骨架依赖/构建/单测 | ✅ | pnpm install/build 通过；vitest 6/6 |
| DSH 源码 | ✅ commit fcc0ad46（docs/dsh-commit.lock） | codeload tarball 获取；vendor/ 已 gitignore |
| DSH 依赖安装 | ✅ | pnpm 11.28.5（corepack），显式 https-proxy=127.0.0.1:7892 + NODE_OPTIONS=--use-system-ca 后成功（sheetjs CDN 需代理） |
| DSH 构建 | ✅ | build:artifacts：8 gates passed，367 client artifacts，143s |
| 静态 preset 验证 | ✅ 无密钥 mock 通过 | scripts/verify-presets.ts：注册→agent/created select→persona 进入模型请求；关键限制见 dsh-spike.md（headless 不组合 preset、preset 内禁放 agent-loop） |
| Ollama | ❌ 已取消（用户决定 2026-11-10） | G0–M3 使用 API 基座，M5 已取消 |
| Python 分析环境 | ✅ | uv 0.12.10 + Python 3.11.16；pandas/scipy/sklearn/matplotlib 导入通过；阿里云 PyPI 镜像 + --native-tls |
| API 密钥 | ✅ 用户已填 .env（2026-11-10） | 三基座连通验证通过；llama-3.3-70b 被硅基流动下线，按预案替换为 glm-4.5-air（协议 §10 记录） |
| G0 协议冻结 | ✅ 组长程夏 2026-11-10 签字 | v1.0-已冻结；冒烟 20 episode 通过（16/20，失败为真实任务失败）；预算核对通过 |
| G0 全量实验 | ✅ 2026-11-11 02:47 完成 | 648 episode；C1+C2 通过（原口径 delta=7.3pp）；infra_error 62 例留痕（qwen 429 限流）；判据经独立重算复核与 report.json 一致 |
| G0 infra 修复跑 | ✅ 2026-11-11 06:05 完成 | 62/62 回收（qwen 56 + glm 6），0 例仍失败；产物独立文件（repair-episodes.jsonl / repair-report.json），原数据未改动；合并口径每格 n=24 满格，C1+C2 仍通过（delta=5.6pp，qwen 最优移至 step_by_step-p1）；修复消耗 1.02M tokens（≈¥14），总计 3.80M ≈¥51＜¥150 上限；决议 docs/g0-decision.md 待组长签字 |
| G0 决议生效 | ✅ 2026-11-11 | 组长批准选项 A + 指示继续，口头批准留痕（正式签字待补）；双修复跑透明记录于决议文档；主口径=分离文件修复（838529f） |
| M2 策略库+插件 | ✅ 2026-11-11 | policies.json 三基座 G0 最优配置入库；plugin-meta-controller 真实实现（策略库→preset→agent/created select）；scripts/verify-plugin.ts 无密钥端到端验证两基座 persona 注入通过；build/typecheck/35 测试全绿。范围：prompt_style 维度；parallel/reasoning 注入留 M2.1（preset 内禁放 agent-loop，需根部配置机制） |
| M2.1 三维度注入 | ✅ 2026-11-12 | maxParallelToolCalls 经根部 agent-loop config 覆盖行（cordis Volatile 外部只读，overlay 生成器 overlay.ts 与插件同读一份 policies.json）；reasoning_effort 经 agent.model.select() 运行期注入（off 不干预）；verify-plugin.ts 三用例全绿（deepseek-v3/glm-4.5-air/合成 reasoning=low，断言首步实际生效值）；注入延迟 lookup 0.46–1.19ms、select ≈1ms（<100ms 目标达成）。关键坑：agent/pre-step 是 waterfall 事件，监听者必须转发 next()（dsh-spike.md §6） |
| 一致性校验 DSH 侧通道 | ✅ 通道就绪（2026-11-12 冒烟） | g0-tools.ts 插件按路径复用 runner 的 MockTools（语义零漂移）+ FS 快照交接判定器；无密钥冒烟（g0-tool-04）全链路通过。**剩余：真实模型 6 任务 × 2 配置双通道对比（≤10pp 即 M2 出口）**；线格式与 session-title 计量注意事项见 dsh-spike.md §7 |
| M2 出口一致性校验 | ✅ 2026-11-13 | 24 episode（deepseek-v3 × 6 任务 × 2 配置 × 双通道 × seed 0）：**runner vs DSH 完成率差 = 0（两配置完全一致），≤10pp 门禁通过，M2 正式完成**。残余失败项为两通道对称的已知判定语义（严格答案匹配、vm×CommonJS），非通道差异。诊断历程：run1/run2 根因 = 一致性 overlay 漏挂 g0-tools（模型改用 DSH 内置工具写真实沙箱）+ restrict 修复，三份报告留档于 experiments/2026-11-12-m2-consistency/；工具隔离与工具使用档案已固化进 g0-tools |
| 迭代 1（halving / dev 6 / CI / 统计脚本） | ✅ 2026-11-13 | packages/search successive halving + 等预算随机对照（12 单测）、run-search CLI 骨架、dev 6 任务、GitHub Actions CI、analysis/g0_report.py（bootstrap 95% CI + 热力图，与 TS 口径交叉验证一致）；基线 53/53 测试通过 |
| 迭代 2 · M3 零成本就绪 | ✅ 2026-11-13 | 修复 `--execute` 崩溃（原 `process.exit(Promise)` → Node `ERR_INVALID_ARG_TYPE`）；新增统一产物落盘器（三件套 + infra_error 中止/留痕 + 冻结/30任务/批准/密钥门禁 + `--self-test`）；dev 补齐 18/18 → 任务集 30/30；修复随机对照未采样配置以 0 分参与择优；基线 build/typecheck/72 测试全绿；dry-run 无缺口告警，self-test 双路径产物合规，全程零 API 消耗 |
| GitHub 推送备用通道 | ✅ 2026-11-19 | `scripts/push-via-api.ts` 在 `api.github.com` 可用时通过 Git Data API 重建提交，保留原始时区偏移和结尾换行以匹配本地 SHA |

## 本机网络要点（实测）

- GitHub 通路依赖代理客户端（127.0.0.1:7892）；代理未运行时 github.com/cdn.sheetjs.com 不可达，但 api.github.com、codeload.github.com、git push 当时可用（规则分域名）。
- npm/pnpm 镜像：registry.npmmirror.com（已设）；**例外**：xlsx 0.20.3 不在 npm/镜像，只在 cdn.sheetjs.com。
- PyPI：uv/pip 必须显式镜像源；系统 Python 3.14 的 pip 找不到 uv 包（uv 用独立安装版）。
- node 解析 /tmp 为 D:\tmp：临时文件用仓库内路径或管道。
- 密钥纪律：只放 .env（gitignore）；日志/提交前扫描（已做首轮 grep 扫描，无密钥）。

## 开源仓库

- https://github.com/cheng200606/meta-tuning-engine（public，main）
