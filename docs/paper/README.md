# 单条纠错何以改变冠军

[中文论文 PDF](manuscript.pdf) · [中文源稿](manuscript.md) · [English preprint](en/main.pdf) · [LaTeX](en/main.tex) · [补充结果表](data-tables.md)

[61 项文献与先行工作比较](literature.md) · [BibTeX](references.bib) · [完整书目](references.json) · [前瞻设计与投稿验收表](protocol.md) · [开发排程](retail-design.json) · [校验清单](checksums.json) · [投稿核查与离线资源](submission-review.md)

**研究结论的边界。** 对固定轨迹的评分做局部纠错，可能增加相对于全面复核的选型偏差。只有先指定哪些判定可以变化，才能证明某个晋级集合已经不受这些变化影响。确定同一名单的查询量、新任务表现和供应商费用需要各自的证据。尚未证实复核普遍胜过重跑，也没有实付节省结论。

**新结果。** 即便每列总分预测准确，核验仍可能接近全查，原因在于不知道支持证据的位置。以六选一、每列十二项为例，准确总分条件下最优随机策略的最坏期望代价是事后最少数的 533/192 倍。固定预测成绩并逐列打乱位置，和原预测使用同一随机优先级，移动端六域第一名的核验平均多读 57.12 条，航空两轮合计多读 18.78 条。分别占可查位置的 8.76% 和 0.52%。[理论与消融](data-tables.md)区分数学界、固定档案上的变化与未来部署代价。

本文按 NeurIPS 研究论文组织。中文稿 32 页，英文稿使用 [2026 年官方模板](https://neurips.cc/Conferences/2026/MainTrackHandbook)的 preprint 模式，正文 9 页，含参考文献与附录共 21 页。英文版按首次引用顺序选用 52 项文献，编号与中文稿不同。论文尚未投稿，作者与机构、伦理及许可确认、投稿年度清单、独立评审和真实终评仍待完成。

## 1　数据、结果与边界

| 中文稿 | 输入与限制 | 结果文件 |
|---|---|---|
| 表 1、图 2 | 已作废 G0 v1.0 仅作历史回放。枚举 432 条重叠排程，按全量格式复核作参照 | [排程](schedules.json) |
| 表 2、遮蔽对照 | 有效 G0 v1.1，646 条有效、2 条基础设施缺失，四种缺失补全分别重选 | [分折](crossfit.json) · [遮蔽](masked.json) |
| 表 3、图 3 | AgentRewardBench 公开 dev 的 50 题、150 条轨迹，另有一题首标不确定退出 | [主分析](external.json) · [任务分层重采样](uncertainty.json) |
| 表 4、附录 A | 十种评审条件共用 49 题，主分析 50 题另做留一与换序 | [评审替换](variants.json) · [留一](transfer.json) |
| 表 5 | 打开同一题的共享开销与每条标签成本 | [整题与混合计价](grouped.json) |
| 表 6、7 | MobileJudgeBench 两表中 163 道四候选完整题，计入校准代价，枚举 24 种优先级 | [跨来源](mobile.json) · [校准成本](mobile-cost.json) |
| 表 8、9、图 1、附录 D | τ²-bench 作者的电信历史试验。默认和额外计划条件各 1,824 条，三个意图、两个基座与四次试验 | [主分析](telecom.json) · [题量与顺序](telecom-size.json) · [单项删除](telecom-components.json) |
| 表 10 | 本项目 Retail 开发校准。15 份二元结果可在本机重放，其他状态单列 | [核查摘要](retail.json) |
| 表 11、附录 C | 选择评审时，一份人评可同时核对十位评审。对照两种主动选样方法 | [共享标签](shared.json) · [选样方案](active-order-plan.md) · [查询分布](active-order.json) |
| 表 12、图 5、附录 F | 两个交互面板、两种平局规则、七档上限与四种假设相对单价。区分完成核定和未核定回退 | [精确分布汇总](telecom-budget.json) · [全部 308 行](resource-grid.csv) |
| 表 13、图 6、附录 G | 七种假设概率律，独立搜索数与独立终评族数分别变化。只用于设计诊断 | [区间](crossed-coverage.json) · [方向](direction-power.json) · [175 格 CSV](coverage-grid.csv) · [区间记录](crossed-coverage-plan.md) · [方向记录](direction-plan.md) |
| 表 14、图 7、附录 H | 航空归档的四种配置与三次执行。区分判据、全表核验、题外成绩和 60 条既有人评 | [主分析](airline.json) · [分折诊断](airline-sensitivity.json) · [6,144 行 CSV](airline-grid.csv) · [原计划](airline-plan.md) · [补充记录](airline-sensitivity-plan.md) |
| 定理 4A、附录 I | 总分预测恰好正确，但核验仍须防范错误提示。99 种设计与 7,792 个小规模总数向量 | [推导与检查计划](count-advice-plan.md) · [解析结果](count-advice.json) · [精确分数 CSV](advice-grid.csv) |
| 表 15、图 8、附录 J | 只改变预测对应的题目，保持预测总数与核定条件。移动六域与航空两基座分开统计 | [位置消融](placement.json) · [额外配对说明](placement-tie-plan.md) · [553 行明细](placement-grid.csv) |
| 表 16、17、附录 K | 公开航空人评仅覆盖 32/660 条有效验证记录。只替换已知标签时差值变号。未审记录缺少完整模拟对话，追加抽检是规划值 | [分析前说明](airline-human-plan.md) · [抽样设计](airline-followup-plan.md) · [操作与材料要求](airline-adjudication.md) · [数值](airline.json) |
| 图 4、附录 E | 独立二元配对功效，以及未来独立搜索和终评任务族的估计方案 | [功效情景](power.json) · [多块分析](../../analysis/paired_search_blocks.py) |

**图件**　[准确总分与位置消融](figures/advice.png) · [电信题量](figures/telecom.png) · [排程对比](figures/selection.png) · [公开数据核验](figures/external.png) · [样本规划](figures/power.png) · [上限与回退](figures/budget.png) · [区间覆盖和方向检出](figures/coverage.png) · [航空筛查与优先级](figures/airline.png)

**分析记录**　[网页主分析](external-plan.md) · [开题费](group-plan.md) · [移动端主分析](mobile-plan.md) · [计入校准](mobile-cost-plan.md) · [共享评审](shared-label-plan.md) · [电信主分析](telecom-plan.md) · [训练题量](telecom-size-plan.md) · [单项消融](telecom-component-plan.md) · [等额上限与回退](telecom-budget-plan.md)。这些是内部记录。推导或分析前已知的信息在各自文件中说明。结果已知后增加的探索不作确认性检验。

## 2　复算层次

在 meta-tuning-engine 根目录用 PowerShell 7 运行。环境为 Node 24.16.0、pnpm 12.18.0、Python 3.11.16。核查不向模型发请求，也不运行一次性保留集。首次安装及获取公开文件需要网络。

### 2.1　仅核对仓库内容

```powershell
# 已有分析环境时，跳过创建虚拟环境
uv venv --python 3.11 analysis/.venv
$py = 'analysis/.venv/Scripts/python.exe'
& $py -X utf8 analysis/verify_paper.py
```

这一步只需 Python 标准库，检查中英文正文表格、补充表、结果文件、参考文献、开发排程与指定文件 SHA-256。文本按 LF 规范化，PNG 和 PDF 按原字节。清单不含自身。核对哈希能发现版本变化，不能代替从数据重新计算。维护者确认全部修改后，才用 --write-manifest 刷新清单。

### 2.2　重算仓库中的两版 G0 与功效

```powershell
pnpm install --frozen-lockfile
pnpm build
pnpm typecheck
pnpm test
uv pip install --python $py --native-tls --index-url https://mirrors.aliyun.com/pypi/simple/ numpy==2.4.6 scipy==1.17.1 matplotlib==3.11.2
& $py -X utf8 analysis/verify_paper.py --recompute
& $py -X utf8 -m unittest discover -s analysis -p 'test_selection_audit.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_paired_search_blocks.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_crossed*.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_retail_panel.py'
```

仓库沿用仅准许 esbuild 的构建规则，按 [pnpm 11 后的配置语法](https://pnpm.io/blog/releases/11.0)指定 allowBuilds。首次安装需要读取镜像中的包元数据。此层首先执行 v11_recompute.ts。原始快照误标 v1.0，会显示版本提示。正式决议仍为 DOWNGRADE。随后执行排程、按题交叉验证、遮蔽、单轴功效、双轴覆盖、方向功效和列总数提示的理论实例，与七份存档 JSON 比较，不写回实验目录。

### 2.3　增加四个公开来源

```powershell
./analysis/fetch-arb-dev.ps1
./analysis/fetch-mobile-labels.ps1
./analysis/fetch-telecom.ps1
./analysis/fetch-airline.ps1
& $py -X utf8 -m unittest discover -s analysis -p 'test_forecast_audit.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_paired_holdout.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_shared_audit.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_telecom*.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_airline*.py'
& $py -X utf8 analysis/airline_draw.py audit
& $py -X utf8 -m unittest discover -s analysis -p 'test_active_order.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_count_advice.py'
& $py -X utf8 -m unittest discover -s analysis -p 'test_placement_replay.py'
& $py -X utf8 analysis/verify_paper.py --external
```

四个脚本均可追加 `-Proxy 'http://127.0.0.1:7892'`。只获取缺失文件。已存在文件如不匹配会报错。此层含上一步，共重算 23 份结果 JSON。

- [AgentRewardBench 固定快照](https://huggingface.co/datasets/McGill-NLP/agent-reward-bench/tree/b6d17e646009d6cb63d5dd7be78807b680693f61)保留[上游使用条款](https://huggingface.co/datasets/McGill-NLP/agent-reward-bench#terms-of-use)和数据卡，读取 Git 树、划分与标注 CSV 和三种 Agent 的 1,683 份开发判定文件。CSV 原件含公开划分信息，先取 dev，再做标签分析。逐个核对实际使用文件的 Git 对象。
- [MobileJudgeBench 固定快照](https://huggingface.co/datasets/WesleyWzq/MobileJudgeBench/tree/2170e51c79ba52d8c8d1e0e224c8f7f42b004324)只取作者公布的校验文件和两个 CSV。按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)注明来源，二次分析做对齐、分层和聚合。
- [τ²-bench 固定提交](https://github.com/sierra-research/tau2-bench/tree/989d3285ae669e49503324bdb9981bf14fccedeb)只用作者已发布的八份电信结果。优先校验本机对应上游副本，否则写入 analysis/out/telecom-public。按 Git 对象、SHA-256、任务哈希和执行元数据复核。无需在本机重跑原作者的模型或使用 Retail 留出题。
- [Im 的复算包](https://doi.org/10.5281/zenodo.23683806)由作者作为一个 ZIP 发布，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)使用。下载后保留整包，仅从航空坐标重组门控、评审、重复执行与 60 条人评。既不执行上游代码，也不解压或分析上游 Retail 轨迹。它与 2025 年的电信归档版本不同，分开统计。人评按公开字段匹配，分组内的任务正确性相同，不需要还原私有盲审映射。上游未提供完整模拟对话。`audit` 只核对抽样框，不抽取人工评审记录。

### 2.4　本机增加原始 Retail 校准

```powershell
$bench = 'analysis/out/tau2-bench-v2.0.0'
$env:TAU2_DATA_DIR = (Resolve-Path "$bench/data").Path
# 上游环境已有 NumPy 2.3.5。在独立目录为测试提供 SciPy，不改上游环境。
$libs = 'analysis/out/test-libs-312'
if (!(Test-Path "$libs/scipy")) {
  uv pip install --python "$bench/.venv/Scripts/python.exe" --target $libs --no-deps --native-tls --index-url https://mirrors.aliyun.com/pypi/simple/ scipy==1.17.1
  if ($LASTEXITCODE) {throw 'SciPy installation failed'}
}
$originalPythonPath = $env:PYTHONPATH
try {
  $env:PYTHONPATH = (Resolve-Path $libs).Path
  & "$bench/.venv/Scripts/python.exe" -X utf8 -m unittest discover -s analysis -p 'test_*.py'
  if ($LASTEXITCODE) {throw 'Tests failed'}
} finally {
  $env:PYTHONPATH = $originalPythonPath
}
& $py -X utf8 analysis/verify_paper.py --external --local-retail
```

完整 Python 测试使用已有的上游 Python 3.12 环境。最后一条共重算 24 份结果文件。表 10 需要 analysis/out 下的原始模拟轨迹和本地费用账本，不能仅从公开摘要重建。核验会阻止 Python 网络请求，检查 DB、哈希、复核证据和两条新增校准的记账。报告是一个时间截面。新校准改变目录清单后会显示差异。

## 3　生成图表与稿件

```powershell
& $py -X utf8 analysis/render_evidence.py
& $py -X utf8 analysis/paper_figures.py
& $py -X utf8 analysis/telecom_figures.py
& $py -X utf8 analysis/budget_figures.py
& $py -X utf8 analysis/coverage_figure.py
& $py -X utf8 analysis/airline_figure.py
& $py -X utf8 analysis/advice_figure.py
& $py -X utf8 analysis/english_figure.py
& $py -X utf8 analysis/render_bibliography.py
& $py -X utf8 analysis/render_english_refs.py
# 初次创建排版环境
uv venv --python 3.11 analysis/out/paper-env
$pdfpy = 'analysis/out/paper-env/Scripts/python.exe'
uv pip install --python $pdfpy --native-tls --index-url https://mirrors.aliyun.com/pypi/simple/ reportlab==5.1.3 pymupdf==2.2
& $pdfpy -X utf8 analysis/render_paper.py
./analysis/build-english.ps1 -Reproduce
& $pdfpy -X utf8 analysis/check_paper_pdf.py
```

中文稿使用 Windows 字体宋体、微软雅黑、Times New Roman、Cambria 和 Arial。英文构建使用 Tectonic 0.17.0 与[官方样式包](https://media.neurips.cc/Conferences/NeurIPS2026/Formatting_Instructions_For_NeurIPS_2026.zip)，先检验压缩文件哈希，再原样提取样式。首次可指定 -Proxy，依赖缓存后可用 -Offline。复算该版稿件时，-Reproduce 仅为排版进程指定首次生成英文稿的 UTC 时刻 2026-12-19 13:46:10，避免文件标识和生成日期变化。新稿不传此开关。字体、排版工具和操作系统仍会影响哈希。重排前先核验已交付文件，另在副本中重建。

## 4　从已提交版本导出复算包

在仓库执行 `analysis/.venv/Scripts/python.exe -X utf8 analysis/export_paper_bundle.py`。脚本只读取 Git 的 HEAD 提交，按文件清单生成本地 ZIP 并再次校验各项哈希。解压后进入 meta-tuning-engine 子目录即可执行第 2.1 至 2.3 节。压缩包不含密钥文件、原始模拟对话、上游大型数据、第三方代码副本或项目 test 任务目录。G0 原始归档、开发任务和 Retail 划分元数据在包内。精简包包含公开复算所需的 147 项 TypeScript 测试及可独立运行的 Python 测试。解压版完成 2.3 节准备后可运行 `& $py -X utf8 -m unittest discover -s analysis -p 'test_*.py'`。完整仓库的 237 项 TypeScript 测试与 106 项 Python 测试另含本地模块及其依赖。没有 .git 目录时，零调用自测读取包内的 PAPER-SOURCE-REVISION 作为原提交号。真实执行仍走原门禁。[内部核查记录](submission-review.md)给出三轮复算资源、材料使用限制和 16 项检查。包中保留署名等信息，发布与匿名投稿前需另行核验。

## 5　实现入口与使用条件

[certifyRetention](../../packages/search/src/review-certificate.ts)处理一个固定队列。调用 [runReviewRerunRound 或 compareReviewRerunSearch](../../packages/search/src/review-rerun.ts) 时显式配置 `reviewStopping: 'certificate'` 和 `targetedFallback: 'stop'`。默认策略保持原样。随机与定向复核需共享相同的 reviewSources、任务输入和参考标签。其余记录固定。要复现全表参考结果，必须允许全部未确定标签变化。若费用不足或评审不可得，多轮入口返回未核定，不发布冠军。

证书只保证集合。多轮输入按配置编号传递，避免暂定名次改变下一轮排程。应先制作同一真实轨迹的冻结判据，再由不同方法各自按实际调用记录费用。跨组检查只能发现已经观察到的冲突。代理筛查遗漏、人评本身有误、服务版本漂移和新的随机执行都不在证明范围内。

Python 离线消融还比较在榜者优先、分歧优先、预测规划和共享标签查询。它们与 TypeScript 默认的进入者优先顺序分别解释。[计划矩阵](retail-design.json)只有顺序，没有观测。独立人工确认、正式选择锁、实付账单与 M3 冻结后的一次性终评仍待补齐。
