# 从代理判分到配置选择的研究地图

检索覆盖截至 2026-12-19 可公开核实的中英文资料。下表是有明确选择标准的范围综述，共 61 项研究及综述。链接指向论文、论文集、期刊或作者存档。以 arXiv 标记的条目只沿用所链接版本的题名和首次公开年份，不能据此判断同行评议状态。另列数据、代码和投稿规范。没有做带全量命中计数的系统评价或元分析。

[BibTeX 文献库](references.bib)和[完整书目](references.json)共记录 266 个署名位置。键 r1 至 r61 与下表、中文稿及英文源文件引用键对应，英文版面按引用顺序重新编号。34 条 arXiv 链接另存核查版本，含以期刊版列出的第 50 项。出版信息按期刊或会议页面列示，收录 22 个已查得的 DOI。缺失字段不作推测。

## 研究定位

当前最值得检验的问题是，评审能否在保持一条淘汰路径与指定参考判据一致的条件下，少读一部分标签，以及这种一致性能否在新任务上兑现为更好的选择。研究单元是配置、任务、轨迹和判据的交叉组合。冻结记录显示，有时只纠正一部分真实错误会比全部沿用原标签更偏离参考结果。这一反例给出了值得解释的现象，也为失败分析提供了起点。

**已有成果的约束。** Chen 已研究判定器错误与配置依赖的测量偏差 [1]。Zhao 等已研究固定模型的执行框架优化和预算内的留出表现 [25]。Ao 等已将配置执行和有偏代理下的人评安排联合建模 [13]。Ameur 等与 Sargent 等讨论轨迹依赖误差、选择性采样和排名推断 [2,3]。现有成果足以否定将“发现判分不准”“用模型复核”“按成本搜索配置”独立包装为创新的写法。

**可以检验的增量。** 对相同轨迹定义可核对的复核操作，对新增轨迹定义重跑操作。在每轮有固定晋级名额、分数中存在可单独核验的二元项时，构造多条标签共同变化的反例，给出停止条件、事后最少查询数和同一停止条件下随机顺序的确切期望。把争议筛查误差与队列决策误差拆开，再用跨域人评和未来同模型留出实验检查外部效度。上述组合属于候选贡献，通用上下界与审计原理已有先例 [14,17–19,22,34,35]。对全未知、等题量二元表补充了随机核验者在列总数准确时的有限最坏比，以及任意提示下的渐近界。一般代价下的保证以及先行成果的充分性仍需检查。

## 检索与取舍

| 问题 | 代表性检索词 | 主要核验渠道 |
|---|---|---|
| 如何产生候选 | agent harness optimization, reflective prompt evolution, multi-fidelity best arm, Hyperband | ACL Anthology、JMLR、NeurIPS、arXiv |
| 为什么判错 | agent oracle failures, task-dependent judge error, evaluator human annotations, 智能体评测综述 | AgentRewardBench、τ 系列、中文期刊与论文原页 |
| 何时多标或重跑 | adaptive human evaluation, prediction-powered ranking, active testing, agent stochasticity | PMLR、Science 索引、ACL、arXiv |
| 如何使用预测 | active model selection, learning-augmented query policies, instance complexity, model selector | ITCS、IJCAI、AISTATS、NeurIPS、作者存档 |
| 谁必然获胜 | approval-based committee voting, necessary committee, election winner inspection | Artificial Intelligence、ITCS、原文定理与投票约束 |
| 如何安全停止 | top-k aggregation, query competitive uncertainty, minimum verification, risk limiting audit, sampling without replacement | STACS、论文原页、统计学方法文献 |

保留能具体改变研究问题、比较方法、变量定义或证据标准的来源。优先正式论文页和项目固定版本。排除仅有二手摘要、标题与原文冲突且无法核实、同文转载和无出处的数值。检索摘要曾把 [13] 显示为另一个题名，表中按论文现页记录。没有把实验外的论文数字混入本项目的结果。下列笔记以论文元数据、摘要及可获取的正文和仓库为依据，未对每篇论文的实验独立复现。

## 文献与实验决策对照

| 编号 | 文献与入口 | 相关证据或方法 | 对本项目的影响 |
|---:|---|---|---|
| 1 | [When Agent Evaluation Becomes Unreliable: An Empirical Study of Oracle Failures and Configuration-Dependent Measurement in an LLM Agent Benchmark](https://arxiv.org/abs/2610.16067) · Junjie Chen，arXiv 2026 | 以故障注入和状态一致性检查展示评测器缺陷会改变比较。先修执行环境，再讨论标签复核。|加入判分前后状态哈希、隔离重放和反例测试，放弃把发现格式错判作为单独创新。 |
| 2 | [Transport-Safe Evaluation of LLM Agents: Trajectory-Dependent Judge Error and Anytime-Valid Auditing](https://arxiv.org/abs/2611.30742) · Yulliwas Ameur et al.，arXiv 2026 | 判据误差可能随轨迹和被评系统变化，跨系统搬用单一校准率会失效。|按基座、任务族和轨迹长度分层，独立抽查双票一致样本。 |
| 3 | [Prediction-Powered LLM Ranking with Adaptively Collected Human Feedback](https://arxiv.org/abs/2611.13186) · Gabriel Sargent et al.，arXiv 2026 | 自适应获取人工反馈下联合使用机器预测与人评，讨论同时排名推断。|与有概率抽样的估计方法分开比较，确定性队列本身不能估计总体成功率。 |
| 4 | [Statistically Reliable LLM-Based Ranking Evaluation via Prediction-Powered Inference](https://arxiv.org/abs/2606.05308) · Abhishek Divekar，arXiv 2026 | 面向排序指标的预测辅助推断可用少量人评修正代理指标。|若报告总体名次或总体差值，保留独立校准样本和明确抽样概率。 |
| 5 | [AgentRewardBench: Evaluating Automatic Evaluations of Web Agent Trajectories](https://arxiv.org/abs/2504.08942) · Xing Han Lù et al.，arXiv 2025 | 公开 Web Agent 轨迹专家标签与多种判据，为天然判分错误提供独立材料。|使用固定版本 dev 记录，核验逐条判据、首标注、复标分歧和任务覆盖。 |
| 6 | [HarnessOpt-Bench: Evaluating LLMs at Harness Optimization](https://arxiv.org/abs/2608.06301) · Varun Ursekar et al.，arXiv 2026 | 评估自动优化 Agent 运行框架的能力。|固定执行接口、候选集合与评测预算，单独讨论候选生成器的迁移。 |
| 7 | [HarnessFlow: MCTS-Guided Harness Optimization for LLM Agents](https://arxiv.org/abs/2611.06254) · Zhi Hong et al.，arXiv 2026 | 用蒙特卡洛树搜索探索执行框架。|本研究固定候选，不能宣称搜索器优于开放空间优化。 |
| 8 | [GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning](https://arxiv.org/abs/2507.19457) · Lakshya A Agrawal et al.，arXiv 2025 | 基于执行反馈反思并演化提示。|可作第二候选来源，审计器不得从生成阶段获取留出标签。 |
| 9 | [AI Agents That Matter](https://arxiv.org/abs/2407.01502) · Sayash Kapoor et al.，arXiv 2024 | 讨论成本、可复现性与基准有效性对 Agent 评价的影响。|记录缓存、工具、角色、重试和延迟，不能把相同调用次数解释成相同费用。 |
| 10 | [Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences](https://arxiv.org/abs/2404.12272) · Shreya Shankar et al.，arXiv 2024 | 评估器与人类实际期望的对齐需要明确判据。|保存可回指的逐断言证据，规则变更后隔离新旧批次。 |
| 11 | [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685) · Lianmin Zheng et al.，arXiv 2023 | 讨论模型评审及位置、冗长等偏差。|盲化模型、随机顺序，不能把同模型二次判分当成人工真值。 |
| 12 | [Dynamically Allocating Evaluation Effort for Model Ranking](https://arxiv.org/abs/2608.03437) · Vilém Zouhar et al.，arXiv 2026 | 把模型人评资源分配表述为相关臂的最佳臂识别问题。|将竞争候选优先、固定配额和随机策略列为直接对照。 |
| 13 | [Designing Service Systems from Textual Evidence](https://arxiv.org/abs/2601.21471) · Ruicheng Ao et al.，arXiv 2026 | 同时安排配置评估与人工核验，讨论一个参考标签可覆盖多个配置的情形。|最接近的统计路线之一。明确区分一次判据修复能批量纠错和逐轨迹复核两种成本。 |
| 14 | [Set Selection under Explorable Stochastic Uncertainty via Covering Techniques](https://arxiv.org/abs/2211.01097) · Nicole Megow & Jens Schlöter，arXiv 2022 | 把带不确定项的最小和集合选择与覆盖问题联系起来。|给定候选得分为多个可查单元之和，本文下界限于独立可查与单位代价。 |
| 15 | [Survey on Evaluation of LLM-based Agents](https://arxiv.org/abs/2503.16416) · Asaf Yehudai et al.，arXiv 2025 | 归纳智能体评测方法和场景。|区分环境、任务、交互和指标层，解释跨域外推范围。 |
| 16 | [Agents Are Systems, Not Models: Rethinking Agentic Evaluation](https://arxiv.org/abs/2610.01618) · Luis Wiedmann et al.，arXiv 2026 | 讨论模型以外的系统因素对 Agent 评估的影响。|把系统提示、工具封装和回合上限写入实验坐标。 |
| 17 | [Sets of Half-Average Nulls Generate Risk-Limiting Audits: SHANGRLA](https://arxiv.org/abs/1911.10035) · Philip B. Stark，arXiv 2019 | 将结果审计转为有限总体中的断言检验。|启发对已选名单而非每条标签逐一确认，需交代错误放行概率。 |
| 18 | [Confidence sequences for sampling without replacement](https://arxiv.org/abs/2006.04347) · Ian Waudby-Smith & Aaditya Ramdas，arXiv 2020 | 不放回抽样时构造可随时查看的置信序列。|本文单次抽检只在预定样本量使用，连续查看须另用有效序贯方法。 |
| 19 | [RiLACS: Risk-Limiting Audits via Confidence Sequences](https://arxiv.org/abs/2107.11323) · Ian Waudby-Smith et al.，arXiv 2021 | 用置信序列实施风险受限审计。|为后续允许中途停止和发现错误后继续抽检提供参照。 |
| 20 | [Stochasticity in Agentic Evaluations: Quantifying Inconsistency with Intraclass Correlation](https://arxiv.org/abs/2512.06710) · Zairah Mustahsan et al.，arXiv 2025 | 用组内相关分离任务间差异与同任务内不稳定。|按任务嵌套重复，不把多个种子视作新的独立问题。 |
| 21 | [A Hierarchical Statistical Framework for Evaluating Agent Reliability](https://arxiv.org/abs/2611.19614) · Mirco Milletarì & Tuhin Kundu，arXiv 2026 | 以分层统计框架描述智能体可靠性。|对任务族、同题重试和执行环境分层报告不确定性。 |
| 22 | [Optimal Aggregation Algorithms for Middleware](https://arxiv.org/abs/cs/0204046) · Ron Fagin et al.，arXiv 2002 | 多列表聚合中的阈值与上下界停止思想。|承认前 k 名边界思想的先例。本文输入是可单独核对的二元判定。 |
| 23 | [τ²-Bench: Evaluating Conversational Agents in a Dual-Control Environment](https://arxiv.org/abs/2506.07982) · Victor Barres et al.，arXiv 2025 | 双向交互评测强调用户与环境共同影响轨迹。|固定上游提交，单列修改过的模拟用户与非官方条件。 |
| 24 | [τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains](https://arxiv.org/abs/2406.12045) · Shunyu Yao et al.，arXiv 2024 | 将用户交互、工具动作和终态纳入同一任务评测。|同一轨迹的复核保持动作不变，重跑则重新生成交互。 |
| 25 | [Beyond Prompts: Measuring and Optimizing LLM Tool-Agent Harnesses](https://aclanthology.org/2026.findings-emnlp.1455/) · Cen Zhao et al.，Findings of EMNLP 2026 | 固定模型下优化提示与工具中间件，已有预算内选择、重复性与留出收益报告。|必须报告真正的留出效果，不能把提示搜索或平均提升当创新。 |
| 26 | [Hyperband: A Novel Bandit-Based Approach to Hyperparameter Optimization](https://www.jmlr.org/papers/v18/16-558.html) · Lisha Li et al.，JMLR 2018 | 分阶段给候选分配资源并淘汰弱者。|采用固定轮次与名额，逐轮检查早淘汰造成的不可逆变化。 |
| 27 | [Optimal Multi-Fidelity Best-Arm Identification](https://proceedings.neurips.cc/paper_files/paper/2024/hash/dc9e095f668044e7a0909a4ea3926beb-Abstract-Conference.html) · Riccardo Poiani et al.，NeurIPS 2024 | 多保真最佳臂识别讨论成本和精度之间的权衡。|复核共享既有轨迹，重跑产生新轨迹，二者的样本依赖关系必须建模。 |
| 28 | [Active Testing: Sample-Efficient Model Evaluation](https://proceedings.mlr.press/v139/kossen21a.html) · Jannik Kossen et al.，ICML 2021 | 主动挑选测试点以降低评估标注需求。|区分高影响样本复核与无偏性能估计。 |
| 29 | [Prediction-powered inference](https://pubmed.ncbi.nlm.nih.gov/37943906/) · Anastasios N. Angelopoulos et al.，Science 2023 | 用预测与少量真实标签支持统计推断。|若要报告总体收益，必须引入独立抽样校正或完整终评。 |
| 30 | [Active Statistical Inference](https://proceedings.mlr.press/v235/zrnic24a.html) · Tijana Zrnic & Emmanuel Candes，ICML 2024 | 主动统计推断按信息量分配标签。|为抽查池中保留正抽样概率和估计方差提供方法依据。 |
| 31 | [Sample-Efficient Human Evaluation of Large Language Models via Maximum Discrepancy Competition](https://aclanthology.org/2025.acl-long.535/) · Kehua Feng et al.，ACL 2025 | 依据输出差异挑选有信息量的指令开展人评。|将仅看分歧的策略列作基线，另报两票同错。 |
| 32 | [Confident Rankings with Fewer Items: Adaptive LLM Evaluation with Continuous Scores](https://aclanthology.org/2026.emnlp-main.2068/) · Esma Balkir et al.，EMNLP 2026 | 连续分数下的自适应选题和停止。|区分请求新题与核查既有题的标签，分别统计成本。 |
| 33 | [A Judge-Aware Ranking Framework for Evaluating Large Language Models without Ground Truth](https://proceedings.mlr.press/v306/xu26ay.html) · Mingyuan Xu et al.，ICML 2026 | 考虑评审区分度的无参考成对排名。|作为替代观测模型，不能直接替代有真值的逐轨迹审计。 |
| 34 | [Optimal Verification of a Minimum-Weight Basis in an Uncertainty Matroid](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.STACS.2026.32) · Haya Diwan et al.，STACS 2026 | 已知全部查询结果时寻找最小核验证据集。|使用离线最少查询数评估在线策略，只在本研究的结构下给出计算式。 |
| 35 | [Query-Competitive Sorting with Uncertainty](https://arxiv.org/abs/2012.09475) · Magnús M. Halldórsson & Murilo S. de Lima，arXiv 2020 | 不确定区间下的查询竞争排序。|报告实例成本与事后最小值的差距，避免无依据的最优性表述。 |
| 36 | [大语言模型评估技术研究进展](https://sjcj.nuaa.edu.cn/sjcjycl/article/html/202403002?st=search) · 赵睿卓等，数据采集与处理 2024 | 梳理大模型功能、性能、对齐和安全评估。|本文主指标限于任务成功与选择稳定性，不延伸到综合能力或安全认证。 |
| 37 | [Benchmarking LLM Judges for Mobile Agent Evaluation](https://arxiv.org/abs/2608.11434) · Ziqiang Wang et al.，arXiv 2026 | 提供四种移动端 Agent 的跨来源执行与人工标注。标签相对判定器具有独立性，仍有覆盖选择。 | 用元数据做域外校准，先计目标域的读取，再单列把校准也计入的结果。 |
| 38 | [Sorting and Hypergraph Orientation under Uncertainty with Predictions](https://www.ijcai.org/proceedings/2023/619) · Thomas Erlebach et al.，IJCAI 2023 | 分别衡量预测完全正确和任意错误时的查询竞争性。 | 把预测正确时的代价、确定性最坏界、单处错误的冲击分开证明。排序结论不能直接移用到按列求和的选择。 |
| 39 | [Instance Complexity and Unlabeled Certificates in the Decision Tree Model](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ITCS.2020.56) · Tomer Grossman et al.，ITCS 2020 | 以单个输入上足以证明答案的最少查询衡量决策树。 | 将单位查询代价与相同数据上的事后最少核验数之比作为最坏情形判据。 |
| 40 | [Instance complexity of Boolean functions](https://dmtcs.episciences.org/15917) · Alison Hsiang-Hsuan Liu & Nikhil S. Mande，DMTCS 2026 | 分析对称布尔函数和部分图性质的实例复杂度。 | 本问题以多个二元和的前 k 集合作为输出，需要单独处理候选排序和平局。 |
| 41 | [Query-competitive algorithms for cheapest set problems under uncertainty](https://www.sciencedirect.com/science/article/pii/S0304397515010865) · Thomas Erlebach et al.，Theoretical Computer Science 2016 | 讨论查询不确定权重后识别最低成本集合与事后核验。一般实例使用开集或单点。 | 本文全未知二元矩阵为有限离散集合，按固定优先级选前 k。限定竞争界的适用范围，避免与一般最小集结论混用。 |
| 42 | [Active Comparison of Prediction Models](https://proceedings.neurips.cc/paper_files/paper/2012/hash/92fb0c6d1758261f10d052e6e2c1123c-Abstract.html) · Christoph Sawade et al.，NeurIPS 2012 | 通过主动挑选测试实例提高风险比较的统计效率。 | 区分精确复现单个有限表的要求与估计风险差的检验功效。 |
| 43 | [All models are wrong, some are useful: Model Selection with Limited Labels](https://proceedings.mlr.press/v258/okanovic25a.html) · Patrik Okanovic et al.，AISTATS 2025 | 从给定预测集合挑选有信息的标注以识别适合目标数据的模型。 | 一个实例的标签可评价多个预测器。将这类共享参考和不同 Agent 各自轨迹的标注区分。 |
| 44 | [Consensus-Driven Active Model Selection](https://openaccess.thecvf.com/content/ICCV2025/html/Kay_Consensus-Driven_Active_Model_Selection_ICCV_2025_paper.html) · Justin Kay et al.，ICCV 2025 | 利用候选间一致和分歧更新关于最优模型的概率判断。 | 将分歧用作排序信号。确定性保证仍由可行补全检查提供，不能以多数票代替真值。 |
| 45 | [How Many Tasks Are Enough for Agent Benchmark Decisions? A Replay Analysis of Public LLM Agent Benchmarks](https://arxiv.org/abs/2607.12338) · Wei-Jung Huang，arXiv 2026 | 讨论部分任务是否能支持完整基准上的成对决策，同时考虑覆盖与未决。 | 以所有共同可行的训练题量画曲线，同时报告拒判率及回退，不能只报最佳题量。 |
| 46 | [Agent Evaluation Reliability: More Tasks Won't (Always) Fix An Agent Leaderboard](https://arxiv.org/abs/2610.00651) · Michael Hardy et al.，arXiv 2026 | 从基座与整体系统两种目标区分计分信号和来自框架及任务的变异。 | 把同基座策略说明、跨 Agent 首标和机器评审选择分开讨论，禁止以某个总体替代另一个。 |
| 47 | [What Does an LLM-Agent Leaderboard Rank Actually Compare?](https://arxiv.org/abs/2609.07785) · Wei-Jung Huang，arXiv 2026 | 要求明确被比较的量、标注来源、任务共同覆盖和实际效应阈值。 | 保留每次取交集前后的缺失及分母，列出跨条件不可直接比较处。 |
| 48 | [Efficient Benchmarking of AI Agents](https://arxiv.org/abs/2603.23749) · Franck Ndzomga，arXiv 2026 | 在执行框架变化下研究子集对排名的保留程度，比较历史难度处于中间区间的任务。 | 作为需要历史标注的抽样对照。获取难度及其迁移代价须单列，不能与无需标注的顺序直接比费。 |
| 49 | [Experimental Designs Balanced for the Estimation of Residual Effects of Treatments](https://connectsci.au/ch/article/2/2/149/614/Experimental-Designs-Balanced-for-the-Estimation) · E. J. Williams，Australian Journal of Scientific Research Series A 2, 149–168 (1949) | 构造平衡相邻处理顺序的设计。 | 在每组六题上平衡六个配置的位置与相邻顺序。不能消除模型服务随时间发生的全部变化。 |
| 50 | [The pigeonhole bootstrap](https://arxiv.org/abs/0712.1111) · Art B. Owen，The Annals of Applied Statistics 1, 386–411 (2007) | 对交叉随机效应表分别重采样行与列，并研究其方差性质。 | 按搜索块和终评任务族重采样。小样本下仅作敏感性分析，不能保证百分位区间覆盖。 |
| 51 | [Probability Inequalities for Sums of Bounded Random Variables](https://www.tandfonline.com/doi/full/10.1080/01621459.1963.10500830) · Wassily Hoeffding，Journal of the American Statistical Association 58, 13–30 (1963) | 给出独立有界变量之和的尾概率界。 | 分别控制独立搜索的选型差和独立任务族的评测差。界较宽，依赖关系不满足时不能使用。 |
| 52 | [The Use of Confidence or Fiducial Limits Illustrated in the Case of the Binomial](https://academic.oup.com/biomet/article-abstract/26/4/404/291538) · C. J. Clopper & E. S. Pearson，Biometrika 26, 404–413 (1934) | 通过二项概率反演给出区间。 | 控制独立同分布搜索中发生配置分歧的概率。零次分歧仍保留非零上界。 |
| 53 | [Approval-based committee voting under incomplete information](https://www.sciencedirect.com/science/article/pii/S0004370225001006) · Aviram Imber 等，Artificial Intelligence 2025 | 定理 11 与其后推论给出赞成投票下必然成员和必胜委员会的可判定性，允许更一般的序约束。 | 等权轨迹表转成不完整赞成票后可直接比较。最不利补全用于实现停止判定，不能据此声称首次提出必胜集合问题。 |
| 54 | [Quickly Determining Who Won an Election](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ITCS.2024.61) · Lisa Hellerstein 等，ITCS 2024 | 在已知分布、独立投票、每票支持一人的设定下研究付费查看选票与确定赢家。 | 将查询次序与判定是否充分分开。这里一次检查一个候选的轨迹，同一任务可有多位胜者，或无人成功。 |
| 55 | [When Evaluators of AI Agents Disagree: An Empirical Study of Native Scoring, LLM Judges, and Commit-Boundary Checks on tau2-bench](https://arxiv.org/abs/2611.14581) · Sungbin Im，arXiv 2026 | 在同一批客服交互中对照原生判分、两种语言评审和写入边界检查，并发布复算资料。 | 只分析航空部分，重建跨配置多轮选择和未参与选型的任务成绩。不可把判据差异本身当成新发现。 |
| 56 | [Auditing Web Agent Evaluation on WebArena-Lite: Human Review of Outcomes and Trajectories](https://arxiv.org/abs/2610.01491) · Chengguang Gan 等，arXiv 2026 | 在 WebArena-Lite 中复看任务结果和执行过程，保留原分、修正假阴性、定位关键失误。 | 区分修正一条轨迹和修正一轮晋级，在多轮选择中另测改判方向。 |
| 57 | [How Benchmarks Mis-Score Computer-Use Agents](https://arxiv.org/abs/2607.28367) · Zihan Dong 等，arXiv 2026 | 区分任务、观察、评分与报告阶段的问题，并审查已判失败的公开轨迹。 | 只复核失败不足以估计误放率。单列两票共同误判和成功样本的复查。 |
| 58 | [Query Strategies for Priced Information](https://doi.org/10.1006/jcss.2002.1828) · Moses Charikar et al.，Journal of Computer and System Sciences 2002 | 给查询项设价，以同一实例的最低证明开销衡量在线策略。 | 借用计价思路，本文总分提示定理限于单价相等，不延伸到任意报价。 |
| 59 | [Query strategies for priced information, revisited](https://epubs.siam.org/doi/10.1137/1.9781611976465.99) · Guy Blanc et al.，SODA 2021 | 在一般布尔函数求值中讨论查询策略，分析与输入影响度的关系。 | 目标为前 k 名集合。只在两候选时直接化成单个二元阈值，不用一般布尔结果替代精确推导。 |
| 60 | [Some results on generalized difference estimation and generalized regression estimation for finite populations](https://doi.org/10.1093/biomet/63.3.615) · Claes M. Cassel et al.，Biometrika 63, 615–620 (1976) | 讨论有限总体的广义差值和回归估计，利用全体可得的辅助变量。 | 将已知原生总差加上分层扩张残差。辅助判据与人评关联弱或稀疏时不保证样本上更准确。 |
| 61 | [Exact Optimal Confidence Intervals for Hypergeometric Parameters](https://doi.org/10.1080/01621459.2014.966191) · Weizhen Wang，Journal of the American Statistical Association 110, 1491–1499 (2015) | 研究给定总体规模时成功总数的精确单侧及双侧区间，分析近似区间的最低覆盖率。 | 采用可直接逐项复算的双侧等尾反演，逐一检查所有可能总数下的覆盖率。未实现或声称最短区间。 |

补充检索围绕实际同一题重复运行和同轨迹多判据的交集，使用 “agent evaluation repeated runs human annotations”, “τ²-bench judge disagreement native scoring”, “WebArena Lite trajectory audit” 等词，并回查原文与数据仓库。[55] 的[固定数据包](https://doi.org/10.5281/zenodo.23683806)具备按模型、配置和执行编号对齐的记录，适合补上电信域人工删减判据的不足。[56,57] 用于限定贡献和审计目标，未把其论文汇总当作本项目观测。

为核查人评能否支持配置选择差值，补检 finite population difference estimation、stratified human validation 与 exact hypergeometric intervals。按出版页和 Crossref 核对 [60,61]。已有抽样理论可直接处理概率加权与无放回误差。这里需要先把同一执行结果在两种决策中的使用次数相抵，剩余绝对系数才决定一次裁决能消除多少不确定性。既有 A1 样本对差值的支持与未来抽检所需样本分开报告，见[人评分析](airline-human-plan.md)与[后续计划](airline-followup-plan.md)。

## 与最接近的理论结果逐项对照

识别最低权集合可以把每个配置的一列看成一个集合，以失败次数为代价。[41] 的不确定性区域设为开集或已知单点，[14] 利用随机分布的结构。本文把每个标签限定为 0 或 1，候选各有同量未知记录，必须按给定顺序打破平局，并且只返回前 k 名的集合。边界值可取和平局选择都会改变证明。本文的代价比采用 [39,40] 的实例复杂度思路。[58,59] 研究带价格的查询。这里的分母固定为同一实例的最低证据数，实际评审 token 数没有进入定理。

**总分提示的直接先例。** [39] 的未标号证书允许给出在置换群作用下打乱的输入。逐列独立置换二元矩阵时，一个轨道由各列的成功数完全确定。先验“知道每列成绩但不知道位置”已有明确的理论对应。本文只计算前 k 名集合在该置换群下的特定量。分子是对任何错误提示均保持零错误的算法在正确总数上的期望查询量，分母是知道完整证据位置时的最少读取数。它与 [39] 讨论的允许出错的随机版本及其常用比较方向不同。二列无提示的特例直接化为对称布尔阈值，可以核对 [40] 的问题设定。

进一步检索了 priced information、unlabeled certificate、randomized instance complexity、selection with predictions 和 approval-based committee voting。本文给出一个可直接核算的有限表达式、严格过线的渐近构造及[预测位置消融](count-advice-plan.md)。尚不能排除其他记号下的等价推导，尤其是群不变决策树与计价查询中的一般结果。论文不作首创性断言。

[38] 讨论预测辅助决策的稳健性。本文中，即使所有预测相同也要核实证据。预测完全正确时，重算剩余最小证据的次序达到事后最少读取数。任意预测时，最坏上界对所有不重复查询的正确算法都成立，因此只能据实测数据讨论平均差距。[42–44] 处理共享标签或预测的主动比较。将各条轨迹分别计费的结果拿去评估多个机器评审时，要改成每条人评同时约束全部评审。

**主动选样可以直接作对照。** [43] 根据已标注命中数更新最优模型的概率，选择下一票后预期熵最低的样本。[44] 依据共识形成混淆矩阵先验，利用可能的真类更新评审正确率的分布。本文沿用两者的选样逻辑，把输出统一改为命题 6 下的确证第一名。合并网页四域后，跨界和 [43] 默认参数均需 25 票。[44] 的代码参数化需要 27 票，按正文公式的另一实现为 38 票。两者在混淆表归一化、类别混合与更新幅度上有多项差异。[实现版本与适配细节](active-order-plan.md)和[完整分布](active-order.json)保留两种读法。不能从这里推断原文固定预算下的准确率排序。

**投票模型是直接先例。** 在等权二元表中，任务对应选民，配置对应候选，成功、失败、未复核对应赞成、反对、未知。[53] 定理 11 及其后讨论已处理必要成员与候选集合，可容纳比独立未知位更复杂的偏序限制。它允许并列获胜，本文预定选择顺序，要求唯一输出。等权时可把序号转换成小于一票的固定分差。固定优先级本身没有足够创新性。本文进一步问在指定真实补全下至少读取多少格、随机何时停止及读错位置怎样影响淘汰路径。[54] 的选票一次只指向一人，与可同时支持多个配置的逐格表不同。本文不把这类随机模型的保证直接用于轨迹成本。

## 从任务抽样到轨迹复核

[45,47,48] 已将部分任务上选出的排名与完整评测比较，[46] 讨论多数任务无法消除的系统条件差异。本文的可辩护增量进一步收窄。固定同一模型、同一任务与两种策略说明，交叉变化已有轨迹的检查完整性、追加真实执行和训练题量，用互斥的任务类别与试验编号评分。再在固定记录上给出核验工作量和停止证明。电信默认条件没有显示完整训练池上的复核优势，不能把使用额外计划的结果代入默认设置。

## 实验顺序与共享终评

[49] 给出控制相邻影响的设计。对现有六配置，令顺序从 0、1、5、2、4、3 开始，对各位置一起加 0 至 5 并模 6。相邻步长为 1、4、3、2、5，每种有向相邻关系出现一次。再独立置换配置名称和六行。时间、缓存和供应商更新仍需逐笔记录。

[50] 提供了交叉重采样的依据。实际终评只需为每个基座和入选配置付一次共同题集的评估成本。相同的判定在多个搜索中反复使用，按所有配对行独立抽样会破坏结构。本文用 [51,52] 另外给出分歧概率与条件效应的保守界，尤其检查所有已观察搜索都选到同一配置的情况。四篇方法文献另经 Crossref 的 DOI 记录核对作者、题名、卷页。

## 可核查的工程与投稿依据

- [CCF 人工智能目录](https://www.ccf.org.cn/Academic_Evaluation/AI/)列有 NeurIPS、ACL、ICML 等 A 类会议。主线按 NeurIPS 的评估方法论文组织，若技术重心转向交互语义判定，可按 ACL 重新定位。英文稿使用 [NeurIPS 2026 官方模板](https://neurips.cc/Conferences/2026/MainTrackHandbook)的预印本模式，投稿仍需按实际年度调整。
- [NeurIPS 论文检查表](https://neurips.cc/public/guides/PaperChecklist)用于核对主张、限制、理论前提、实验、误差、复现和社会影响。目标层级不能替代独立评审。
- [AgentRewardBench 论文配套资源](https://agent-reward-bench.github.io/)与[数据快照](https://huggingface.co/datasets/McGill-NLP/agent-reward-bench/tree/b6d17e646009d6cb63d5dd7be78807b680693f61)。参考[上游合并与判分脚本](https://github.com/McGill-NLP/agent-reward-bench/blob/05899fcfe52c925978944a23920373b7a9c63740/scripts/score_judgments.py)及[首标注规则](https://github.com/McGill-NLP/agent-reward-bench/blob/05899fcfe52c925978944a23920373b7a9c63740/agent_reward_bench/judge/utils.py)。本文做严格三模型交集，不能与上游总体分数直接比较。
- [τ²-bench 固定版本](https://github.com/sierra-research/tau2-bench/tree/989d3285ae669e49503324bdb9981bf14fccedeb)用于 Retail 开发校准。仅使用上游终态重放与工具环境，模拟用户及语言判分采用项目自己的协议。[自动判定入口](../../analysis/retail_scoring.py)。
- [MobileJudgeBench 原始发布](https://huggingface.co/datasets/WesleyWzq/MobileJudgeBench/tree/2170e51c79ba52d8c8d1e0e224c8f7f42b004324)与[配套仓库](https://github.com/WZq975/MobileJudgeBench)来自 Wang 等 [37]。数据按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 发布。只读 CSV，本文转换为同题交集、校准统计与派生核验成本，未分发截图、对话或模型权重。
- [电信域历史归档说明](https://github.com/sierra-research/tau2-bench/blob/989d3285ae669e49503324bdb9981bf14fccedeb/data/tau2/results/final/README.md)与[原论文](https://arxiv.org/abs/2506.07982)分别用于确定历史版本与两种说明的含义。本文只用 default 和 op，逐文件锁定 Git 对象。原作者已报告策略与参考计划的交互，本文只对标签、重跑、核验工作量和选择结果进行二次分析。
- [机器可读文献表](references.json)与本文表序一致。项目证据分见[分析计划](external-plan.md)、[实验方案](protocol.md)、[论文初稿](manuscript.md)及[复现说明](README.md)。
