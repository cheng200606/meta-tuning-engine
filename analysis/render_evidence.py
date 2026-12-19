"""Render prespecified secondary panels and post hoc controls from the pinned result files."""
from pathlib import Path
import json
import csv
from fractions import Fraction
from io import StringIO

ROOT = Path(__file__).resolve().parents[1]/'docs/paper'
RULES = {'assert_internet_speed':'网速','assert_data_refueling_amount':'充值量',
         'assert_no_overdue_bill':'未清账单','transfer_to_human_agents':'转人工','none':'无'}
PANELS = {'default':'默认交互','op':'额外参考计划'}
PRIORITY = {'original':'原版优先','workflow':'工作流优先'}


def read(n):
    return json.loads((ROOT/(n+'.json')).read_bytes())


def budget_csv():
    """All predeclared conditions. A rerun does not certify the original table."""
    out=StringIO()
    fields=['panel','priority','t','total_cap','searches','method','fallback','price',
            'expended','unused','certified_pct','choices','disagree_with_review_expected','success_pct',
            'certified_selection_pp','fallback_effect_pp','rerun_effect_pp']
    writer=csv.DictWriter(out,fieldnames=fields,lineterminator='\n')
    writer.writeheader()
    for mode,group in read('telecom-budget')['panels'].items():
        for priority,series in group.items():
            for t,x in series.items():
                shared=dict(panel=mode,priority=priority,t=float(Fraction(t)),total_cap=x['total_cap'],
                            searches=x['searches'])
                def add(s,**kwargs):
                    writer.writerow({**shared,**kwargs,**{k:s[k] for k in
                                      ('choices','disagree_with_review_expected','success_pct')}})
                add(x['initial'],method='initial',expended=0,unused=x['total_cap'])
                for name,r in x['review'].items():
                    for f in ('fallback_original','fallback_primary'):
                        add(r[f],method=name,fallback=f,price=1,expended=r['read_expected'],unused=r['unused'],
                            certified_pct=r['certified_pct'],certified_selection_pp=r['certified_selection_pp'],
                            fallback_effect_pp=r['fallback_effect_pp'] if f=='fallback_original' else 0)
                for p,r in x['rerun'].items():
                    add(r,method='rerun',price=float(Fraction(p)),expended=r['spent'],unused=r['unused'],
                        rerun_effect_pp=r['rerun_effect_pp'])
    return out.getvalue()


def airline_csv():
    """Every post hoc partition and tie order. Decisions and validation uses differ."""
    grid = read('airline-sensitivity')
    stream = StringIO()
    out = csv.writer(stream,lineterminator='\n')
    out.writerow(['partition','tie_priority','decisions','validation_uses',*grid['columns'],
                  'review_minus_rerun_n','review_minus_rerun_pp','effect_scoring_n',
                  'effect_execution_n','interaction_n'])
    for i,group in enumerate(grid['values']):
        for order,cell in zip(grid['priorities'], group, strict=True):
            a,h,b,g,_,_ = cell
            out.writerow([i,'>'.join('C'+j for j in order),60,600,*cell,
                          h-b,f'{(h-b)/6:.8f}',h-a,b-a,g-h-b+a])
    return stream.getvalue()


def coverage_csv():
    """Long-form hypothetical laws, including all comparisons and null cases."""
    coverage = read('crossed-coverage')['scenarios']
    power = read('direction-power')['scenarios']
    stream = StringIO()
    out = csv.writer(stream, lineterminator='\n')
    methods = ('percentile', 'known_support', 'ternary')
    metrics = ('coverage_pct', 'positive_pct', 'negative_pct', 'zero_interval_pct')
    out.writerow(['hypothetical_law','s_low','s_probability_plus','y_low','y_probability_plus',
                  'searches','families','effect_pp','all_zero_axis_pct','coverage_ceiling_pct',
                  *[m+'_'+k for m in methods for k in metrics], 'direction_positive_pct','direction_negative_pct'])
    for name, setting in coverage.items():
        axes = [value for axis in ('search','family') for value in
                (setting[axis]['support'][0], str(float(Fraction(setting[axis]['positive_probability']))))]
        for ci, test in zip(setting['grid'], power[name]['grid'], strict=True):
            if any(ci[k]!=test[k] for k in ('families','searches')):
                raise ValueError('Direction and coverage designs disagree')
            out.writerow([name,*axes,ci['searches'],ci['families'],ci['effect_pp'],ci['all_zero_axis_pct'],
                          ci['coverage_ceiling_pct'],*[ci[m][k] for m in methods for k in metrics],
                          test['positive_pct'],test['negative_pct']])
    return stream.getvalue()


def advice_csv():
    """Exact fractions for the preselected count designs."""
    stream = StringIO()
    fields = ['C','k','n','extremal_totals','worst','d','strict','displaced','upper','no_hint_two_columns']
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    for r in read('count-advice')['grid']:
        writer.writerow({**r,'extremal_totals': '|'.join(map(str,r['extremal_totals']))})
    return stream.getvalue()


def placement_csv():
    """A separate line for each regime and subtotal. Paired records are differences."""
    d = read('placement')
    mobile, air = d['mobile']['cuts'], d['airline']
    cases = []
    for num, g in mobile.items():
        cases.append(('mobile/top'+num+'/total','total',g['total']))
        cases.extend(('mobile/top'+num+'/'+r['domain'],'panel',r) for r in g['panels'])
    cases.append(('airline/total','total',air['total']))
    for label in ['by_model','by_stage']:
        cases.extend(('airline/'+label+'/'+name,'subtotal',s) for name,s in air[label].items())
    cases.extend((f"airline/{r['model']}/fold{r['fold']}/trial{r['trial']}/stage{r['stage']}",'panel',r)
                 for r in air['panels'])
    stream = StringIO()
    fixed = ['available','minimum','uniform','ideal_count_only','original']
    stats = ['n','mean','mc_se','low','high','cheaper','same','costlier','total','square']
    writer = csv.DictWriter(stream,fieldnames=['source','level','regime','unit','reference',*fixed,*stats],
                            lineterminator='\n')
    writer.writeheader()
    for case,level,s in cases:
        for key,r in s['permutations'].items():
            paired=key.endswith('_paired')
            writer.writerow(dict(source=case,level=level,regime=key,
                                 unit='paired_difference' if paired else 'reads',
                                 reference='ties' if paired else 'original',
                                 **{field:s[field] for field in fixed}, **{field:r[field] for field in stats}))
    return stream.getvalue()


def supplement():
    out = ['# 补充结果与分析计划对照',
           '以下表格从固定结果文件生成。各分析计划说明抽样范围和缺失处理。次级比较复用同一批任务，不能合并为独立重复。',
           '## 1　网页任务如何从轨迹进入名单',
           '按完整模型名的字符顺序，0、1、2 分别为 Qwen、Claude 和 GPT-4o。首标按上游原始行序取第一条，首条不确定即从完整交集中退出。各列的集合按编号排列，平分按编号优先。']
    def table(headers, rows):
        def line(row):
            if len(row)!=len(headers):
                raise ValueError(row)
            return '| '+' | '.join(map(str,row))+' |'
        out.append('\n'.join([line(headers),line(['---']+['---:']*(len(headers)-1))]+[line(r) for r in rows]))
    ext=read('external')
    data=ext['domains']
    def group(x):
        return ', '.join(map(str,sorted(x)))
    table(['域','题','分歧','规则错','第二票错','同错','规则前二','第二票前二','混合前二','首标前二'],
          [[name,q['tasks'],*[q['counts'][k] for k in ('dispute','rule_error','judge_error','shared_error')],
            *[group(q['cuts']['2']['groups'][m]) for m in ('rule','judge','hybrid','human')]]
           for name,q in data.items()])
    out.append('主分析的 51 个开发任务中，webarena.344 的 GPT-4o 首标不确定，整题三条退出。复标在有二元对照的记录中一致 18 次、冲突 3 次。[逐票省略与替换](external.json) · [不同评审的共同交集](variants.json) · [按题留一](transfer.json)')
    out.append('## 2　共享题面还是共享答案')
    out.append('同题三条轨迹各有首标。下表按整题计数，整题查询得到三条独立计价的标签。后两列对逐条查询另计不同题数和标签数。每个名额在四域分别选择再求和。')
    g=read('grouped')['domains']
    rows=[]
    for k in ['1','2']:
        cuts=[x[k] for x in g.values()]
        rows.append([k,sum(c['oracle']['min_tasks'] for c in cuts),
                     f"{sum(c['oracle']['uniform_tasks'] for c in cuts):.3f}",
                     *[sum(c['policies'][m]['tasks'] for c in cuts) for m in ('by_id','disagreement','boundary')],
                     *[sum(c['policies']['individual'][v] for c in cuts) for v in ('tasks','labels')]])
    table(['名额','最少题','整题随机期望','题号','分歧多优先','边界优先','逐条用题','逐条用标签'],rows)
    out.append('若要选出与专家最一致的评审，一条人评可同时核对十个评审。下表区分解析期望、模拟均值和模拟标准误。模拟只随机化读取顺序。')
    s=read('shared')
    rows=[]
    for k,v in s['pooled'].items():
        for model,title in [('shared','共享答案'),('independent','忽略共享')]:
            x=v['orders']['uniform'][model]
            rows.append([k,title,v['minimum'] if model=='shared' else '—',v['orders']['boundary'][model],
                         f"{v['exact'][model]['uniform']:.4f}",s['draws'],f"{x['mean']:.4f}",f"{x['mc_se']:.5f}"])
    table(['名额','判定方式','共享下界','跨界优先','随机期望','排列数','模拟均值','模拟标准误'],rows)
    out.append('[共享开题费](grouped.json) · [同一专家票](shared.json)')
    active = read('active-order')
    main = active['pooled']
    out.append('### 同一首位核定条件下的主动选样')
    out.append('任务与上表一致。数据来自 AgentRewardBench 开发集的 49 道共同题。每条首标同时确定十个结果，'
               '没有额外收集标签。首位核定采用同一停止条件。[分析前记录](active-order-plan.md)给出两种原方法的适配。'
               '分域结果各自从空前缀开始。表中为固定选样优先级下读取的条数，合并选首位与逐域选首位不共享已读标签。')
    labels = {'id':'固定编号','split':'投票均分','boundary':'跨界',
              **{f'ms_{e}':f'Model Selector {e/100:.2f}' for e in (46,35,41,45,49)},
              'coda_code':'CODA 代码读法','coda_eq':'CODA 论文读法'}
    domains = {'assistantbench':'AssistantBench','visualwebarena':'VisualWebArena',
               'webarena':'WebArena','workarena':'WorkArena'}
    series = [main, *(active['domains'][d] for d in domains)]
    rows = [['分歧池', *[d['disagreements'] for d in series]],
            ['事后最小', *[d['minimum'] for d in series]],
            ['均匀随机精确期望', *[f"{float(Fraction(d['uniform'])):.3f}" for d in series]]]
    rows += [[label,*[d['methods'][m]['fixed'] for d in series]] for m,label in labels.items()]
    table(['选样顺序','合并',*domains.values()], rows)
    out.append('下表只改变选样同分时的读取优先级。评审排名优先级固定。每个顺序跨方法配对。'
               '后三列依次为跨界读得更少、一样多和更多的次数。差和模拟标准误的单位均为每次选择所读条数。'
               '编号规则在置换后即为均匀随机。512 个排列共用一张标签表。')
    rows = []
    for m,label in labels.items():
        r = main['methods'][m]['randomized']
        delta = main['boundary_minus'].get(m)
        comparison = ([f"{delta['mean']:+.4f}",f"{delta['mc_se']:.4f}",delta['fewer'],delta['equal'],delta['more']]
                      if delta else ['—']*5)
        rows.append([label, f"{r['mean']:.4f}", f"{r['low']}–{r['high']}", *comparison])
    table(['对照','均值','范围','跨界减对照','配对标准误','少','同','多'],rows)
    out.append('主结果用 Model Selector 的实现默认参数 0.46。进入 512 个顺序后，跨界和默认方法读数的平均差小于模拟标准误。'
               'CODA 的两种读法同时涉及先验、混合、更新和积分实现的差异，无法单独归因。五组面板的两种读法按标识破平时，'
               '积分点数翻倍后十条完整查询序列都不变。AssistantBench 没有可查询的分歧记录。'
               '[分域分布、配对差、查询哈希](active-order.json) · [选样实现](../../analysis/active_selection.py) · '
               '[停止和计数](../../analysis/active_order.py) · [独立小实例复核](../../analysis/test_active_order.py)')
    out.append('## 3　移动端覆盖与前二名')
    out.append('每种来源单独选前二。校准来自另外五种来源。目标不齐指按上游任务号对齐后文字仍有差别的完整任务。')
    mobile=read('mobile')['domains']
    rows=[]
    for name,d in mobile.items():
        c=d['cuts']['2']
        rows.append([name,d['tasks'],d['observed'],d['complete'],len(d['missing_agents']),len(d['varying_goals']),
                     c['costs']['minimum'],f"{c['costs']['uniform']:.2f}",
                     *[c['calibrated']['methods'][m]['calls'] for m in ('entrant','leader','plan','cycle')]])
    table(['来源','总题','已标','完整题','缺候选','目标不齐','最少','随机','进入','在榜','规划','轮询'],rows)
    out.append('单独选一个来源做校准，首付包含该来源全部完整标签。各方法列已经包含首付。')
    costs=read('mobile-cost')
    table(['来源','首付','前二仅身份','进入','在榜','去置信度','规划'],
          [[name,v['calibration'],v['agent']['plan'],*[v['agent_steps'][x] for x in ('entrant','leader','plan_no_confidence','plan')]]
           for name,v in costs['by_anchor']['2'].items()])
    rows=[]
    for k,orders in costs['by_order'].items():
        for key,method in [('entrant','进入'),('leader','在榜'),('plan_no_confidence','去置信度'),('plan','规划')]:
            y=[v['costs'][key] for v in orders]
            rows.append([k,method,len(y),min(y),f"{sum(y)/len(y):.3f}",max(y)])
    table(['名额','顺序','候选排列数','最小','平均','最大'],rows)
    out.append('排列改变了平局优先级。该表使用留一来源校准。[逐题覆盖](mobile.json) · [六个单一校准来源及所有排列](mobile-cost.json)')
    out.append('## 4　电信域的完整判据与单项消融')
    out.append('A 只检查首项，H 检查全部。每道题包含 16 条记录和 24 对同配置跨试验记录。每种额外要求组合互斥。单项移除只删表中一项，其他要求全部保留。题目未要求该项时，删除不会改变分数。截断保持失败。')
    parts=read('telecom-components')
    telecom=read('telecom')
    size=read('telecom-size')
    for panel,title in PANELS.items():
        p=parts['panels'][panel]['all']
        out.append('### '+title)
        table(['额外要求','题数','记录','A 改判数','异次对','A 异次不同','H 异次不同'],
              [['、'.join(RULES[z] for z in key.split('+')),*[g[k] for k in
                ('tasks','records','changed','pairs','primary_discordant','joint_discordant')]]
               for key,g in p['rule_set'].items()])
        out.append('单次和两次的选型分歧均以 H(a) 为参照，各有 72 次重叠比较。末列为 H(a) 选型减两次消融判据均值选型的题外 H 成功率差，以百分点计。')
        rows=[]
        for key,rule in p['omissions'].items():
            for pref,v in rule['selection'].items():
                rows.append([RULES[key],PRIORITY[pref],rule['eligible'],rule['changed'],
                             *[v['methods'][n]['disagree_review'] for n in ('ablated_once','ablated_twice')],
                             f"{v['review_minus_rerun_pp']:+.4f}"])
        table(['省略项','平局','涉及记录','改判','单次分歧','两次分歧','题外差'],rows)
        out.append(f"同时遗漏全部额外要求会改判 {p['all_changed']} 条，其中 {p['isolated']} 条只有一项未满足，{p['multiple']} 条有多项未满足。")
    out.append('## 5　电信域的训练题量与平局规则')
    out.append('每个题量均对共同可行的所有等大子集等权。各列是选择不同策略后在未见意图上使用 H 评分的期望成功率（%），最后一列为百分点。全部指用完每折可用的训练题。末列按原始分数计算。')
    for m,title in PANELS.items():
        out.append('### '+title)
        rows=[]
        for priority,series in size['panels'][m]['curves'].items():
            for x in series:
                if x['size'] not in (1,2,4,8,16,32,64,'all_available'):
                    continue
                rows.append([PRIORITY[priority],x['size'] if type(x['size']) is int else '全部',
                             *[f"{x[k]:.4f}" for k in ('primary','review','rerun','full_pair')],
                             f"{x['review_minus_rerun_pp']:+.4f}"])
        table(['平局','题量','A(a)','H(a)','两次 A','两次 H','复核减重跑'],rows)
    out.append('## 6　电信域的完整训练池与限额')
    out.append('同一训练和验证划分中，a、b 为有序且互不相同的试验，另外两次只用于验证。原版优先。分歧列统计相对于 H(a) 选择另一说明的次数。累计得分用作权重计算，分母含重复任务。')
    rows=[]
    for panel,title in PANELS.items():
        v=telecom['panels'][panel]['primary']
        for key,method in [('fixed_original','固定原版'),('fixed_workflow','固定工作流'),('primary','A(a)'),
                           ('review','H(a)'),('alternate','H(b)'),('rerun','两次 A'),('mixed','A(a) 加 H(b)'),
                           ('full_pair','两次 H'),('capped_directed','限额定向'),('capped_random','限额随机'),
                           ('capped_rerun','限额重跑')]:
            x=v['methods'][key]
            rows.append([title,method,v['decisions'],x['workflow'],x['disagree_review'],
                         f"{x['earned']}/{x['possible']}",f"{x['success_pct']:.4f}"])
    table(['条件','选择规则','选择次数','选工作流','分歧','累计得分','成功率 %'],rows)
    out.append('每个面板有 24 个不同初始搜索。对限额复核，未完成时回退原版。限额重跑使用同数目的记录上限。项目的真实执行费用与读取标签费用尚未配平。')
    table(['条件','总上限','定向读取','定向未核定','随机读取','随机未核定'],
          [[title,*[telecom['panels'][p]['primary']['workload'][k] for k in
           ('limit','directed_capped_reads','directed_uncertified','random_capped_reads','random_uncertified')]]
            for p,title in PANELS.items()])
    out.append('[电信主分析及去截断题、五折验证](telecom.json) · [全部 65 个题量与查询顺序](telecom-size.json) · [逐模型单项消融与去截断题](telecom-components.json)')
    out.append('## 7　相同上限下的核定率、重跑与回退')
    out.append('以下为原版优先。上限 B=2⌊nt⌋，n 是该折选型题数。每条复核计 1，重跑假设单价 p 取 1/4、1、4、16。各组在每个搜索获得相同上限。重跑对所有可取等大子集求平均。核定率按 24 个初始搜索计算，成功率按 72 次重叠的有序试验对和两次留出试验逐题加权。所有率的单位为 %。')
    grid=read('telecom-budget')
    for mode,title in PANELS.items():
        out.append('### '+title)
        cases=grid['panels'][mode]['original']
        rows=[]
        for t,x in cases.items():
            d=x['review']['directed']
            rows.append([t,x['total_cap'],*[f"{v['certified_pct']:.3f}" for v in x['review'].values()],
                         f"{d['read_expected']:.2f}",f"{d['unused']:.2f}",
                         *[f"{d[f]['success_pct']:.4f}" for f in ('fallback_original','fallback_primary')]])
        table(['t','合计上限','定向核定','全池核定','列内核定','定向消耗','定向未用','回退原版','沿用初判'],rows)
        table(['t','不追加','p=1/4','p=1','p=4','p=16'],
              [[t,f"{v['initial']['success_pct']:.5f}",*[f"{x['success_pct']:.5f}" for x in v['rerun'].values()]]
               for t,v in cases.items()])
    out.append('额外参考计划面板在 t=1/8 时全部未核定。改动回退项便会改变相对重跑的方向，见[核定率与回退图](figures/budget.png)。[所有上限、单价、平局及回退条件 CSV](resource-grid.csv)共 308 行，价格和费用全部为假设单位。空项表示该量对对应方法不适用。[原始计数及精确分数](telecom-budget.json) · [分析记录](telecom-budget-plan.md)')
    out.append('## 8　独立搜索与终评族的诊断情景')
    out.append('本节只计算假设概率律，不使用真实模型或任务。先读[区间计划](crossed-coverage-plan.md)，另有已知区间结果后提出的[方向检验计划](direction-plan.md)。[全 175 行 CSV](coverage-grid.csv)与[图](figures/coverage.png)保留两个轴各自的样本量。以下概率均用百分数。')
    coverage = read('crossed-coverage')['scenarios']
    power = read('direction-power')['scenarios']
    rows, designs = [], []
    for name, setting in coverage.items():
        grid = setting['grid']
        c = next(u for u in grid if u['searches']==u['families']==24)
        rows.append([name, f"{c['effect_pp']:.2f}", f"{c['all_zero_axis_pct']:.4f}",
                     *[f"{c[m]['coverage_pct']:.4f}" for m in ('percentile','known_support','ternary')],
                     f"{c['ternary']['positive_pct']:.6f}", sum(v['percentile']['coverage_pct'] < 97.5 for v in grid)])
        choice = power[name]['planning']
        if choice:
            first, nxt, best = (choice[m] for m in ('first_equal','next_equal','minimum_count_sum'))
            designs.append([name, first['searches'], f"{first['positive_pct']:.4f}", nxt['searches'],
                            f"{nxt['positive_pct']:.4f}", best['searches'], best['families'],
                            f"{best['positive_pct']:.4f}"])
    table(['情景','真差 pp','至少一轴全零','百分位覆盖','已知支持覆盖','三值覆盖','三值判正','低于标称格数'], rows)
    out.append('除末列外均为 24×24 的情景，末列为每个情景 25 格中百分位覆盖低于 97.5% 的格数。格数只概括所列设计。将三值区间下端严格大于零记作三值判正。已知支持法假定事先排除了某种结果，不能看到数据再缩小支持。')
    out.append('单个轴 X 取 −1、0、1，均值等于非零概率乘以非零时正负概率之差。对两个轴的四个概率分别作错误率 0.00625 的双侧二项区间 [52](https://academic.oup.com/biomet/article-abstract/26/4/404/291538)，对正号比例作 2p−1 变换，用端点乘积的极值包住总差。零分歧时正号概率保留 [0,1]。每个符号区间对给定的非零次数均有效，四个区间的并集误差不超过 0.025。若事先确知各轴恰有两个可能值，改用两个 0.0125 错误率的区间。保守覆盖会降低检出率。')
    table(['情景','等大首次','正确判正','等大下点','正确判正','最少合计时 N','对应 M','正确判正'], designs)
    out.append('此处只检验方向，两轴各做双侧 0.025 符号检验，取两者 p 值的较大者。若某一轴观测到的非零差全都同向，6 个仍不足以拒绝该轴的零假设，7 个可以。非零效应行均为正。两条零效应行不做功效反推，其错误判定率为正判与负判概率之和。若无独立先导证据，不能按表中任一行承诺真实效能。')
    out.append('[区间完整结果](crossed-coverage.json) · [方向完整结果](direction-power.json) · [二元计数枚举](../../analysis/crossed_coverage.py) · [方向阈值和样本规划](../../analysis/crossed_direction.py)')
    out.append('## 9　航空域的判据、重复执行与多轮选择')
    air = read('airline')
    grid = read('airline-sensitivity')
    out.append('数据来自 Im 的[论文](https://arxiv.org/abs/2611.14581v2)与[Zenodo v9](https://doi.org/10.5281/zenodo.23683806)，本文只分析航空记录。原论文已报告评审不一致。这里把既有分歧放入两轮淘汰流程。A 为不带策略文档的初判，P 为提供该文档的判定，H 为基准原生得分。两种评审均用 GPT-4.1-mini，不能作为两个独立证据源。')
    groups = [('全部','全部',air['observations']['all'])]
    for name,entry in air['observations']['by_model'].items():
        groups.extend([(name,gate,obs) for gate,obs in entry['by_gate'].items()])
    table(['模型','配置','例数','A 通过','P 通过','H 通过','仅 A 通过','仅 H 通过','两评审共同偏离 H','H 跨次不同'],
          [[m,k,r['n'],r['scores']['A'],r['scores']['P'],r['scores']['H'],
            r['versus_native']['A']['pass_only'],r['versus_native']['A']['reference_only'],r['missed'],
            f"{r['repeated_disagreements']['H']}/{r['repeated_pairs']}"] for m,k,r in groups])
    out.append('仅 A 和仅 H 是 A 与 H 的两两比较。每题、模型与配置内的三次执行构成三个无序对。A、P、H 的跨次不同依次为 88、48、280 对，分母各 1,200 对，彼此共享执行。H 的 581 个通过与 A 的 1,153 个通过只描述判据，不等于配置选型后的成功率。')
    h = air['source']['human']
    table(['判据','都通过','都不通过','仅判据通过','仅人评通过','不一致'],
          [[k,*[r[x] for x in ('both_pass','both_fail','pass_only','reference_only','discordant')]]
           for k,r in h['unweighted'].items()])
    out.append('按公开字段聚合，不还原匿名编号到具体执行的私有映射。模型、配置、题号、边界结果、权重、三种判定一共区分 58 组，56 组各一条，两组各两条且同组 A1 一致。省去权重和判定也得到相同 A1。航空人评共 60 条，49 条 A1 初标一致，11 条需裁决。是分层选出的子集，表内未加权。')
    table(['A 的平票','P 的平票','另查平票','需查','A 偏离 H','检出','遗漏','召回 %'],
          [['拒绝' if '_' in r['initial'] else '通过','拒绝' if '_' in r['other'] else '通过',
            '是' if r['also_check_ties'] else '否',r['flagged'],r['disagreements'],r['covered'],
            r['missed'],f"{r['recall_pct']:.2f}"] for r in grid['thresholds']])
    out.append('另查平票表示任一评审两票相异也送查。八种规则下遗漏的最小数为 549。分歧召回只针对指定 H。')
    table(['规则','C0','C1','C2','C3','首轮与 H 异','异选','两轮成功','两轮 %','直选成功'],
          [[k,*r['winners'],r['first_stage_disagreements'] if r['first_stage_disagreements'] is not None else '—',
            r['winner_disagreements'],r['successes'],f"{r['success_pct']:.2f}",air['direct']['methods'][k]['successes']]
           for k,r in air['staged']['methods'].items() if k!='uniform'])
    out.append('各项按 60 个选择、600 个验证使用位置计。固定 C0 至 C3 分别对应无门控、加入核验、再加纠正、再加安全终止。均匀随机候选期望成功数为 290.5。按相同优先级，双轮每个初始搜索读取 120 个位置，直选需 160 个，二者并非同成本。')
    out.append('initial、policy 与 hybrid 分别用 A(a)、P(a)、两票不同才换 H(a)。review 与 other 用 H(a) 与 H(b)。rerun、full_pair、policy_pair 使用两次 A、两次 H、两次 P。cross 和 reverse 将 A(a) 与 H(b)、H(a) 与 A(b) 取平均。strict 是 A(a) 平票不通过。复核 H(a) 相对两次 A 有 13 个选择验证得分更高，13 个更低，34 个相等。')
    table(['模型','复核减重跑 pp','折内重采样 95% 范围','留一题极值'],
          [[k,f"{r['observed_pp']:+.2f}",*[f"[{r[v][0]:+.2f}, {r[v][1]:+.2f}]" for v in
             ('task_percentiles_pp','leave_one_range_pp')]] for k,r in air['sensitivity']['comparisons'].items()])
    out.append('主优先级下单次改变判据为 (284−290)/600，即 −1.00 点。在 A 下再执行一次为 (286−290)/600，即 −0.67 点。前者减后者为 −0.33 点。两次完整 H 得 284，与单次相等。全部优先级对首轮划分的差值从 −3.00 至 +3.33 点。')
    a = air['certificates']
    table(['阶段','全量','事后下界','随机期望','入局优先','在榜优先','轮转','整题','A 规划','P 规划'],
          [[k,v['pool'],v['lower'],f"{v['uniform']:.2f}",*[v['reads'][u] for u in
            ('A_entrant','A_leader','A_cycle','A_rows','A_plan','P_plan')]]
           for k,v in zip(('一','二','合计'),[*a['by_stage'],a['total']],strict=True)])
    out.append('30 个初始搜索共享记录。将全体可读位置纳入核验，第二轮只看 H 第一轮的入选配置。A 规划在第一轮少于随机、第二轮多于随机。原生 H 可低成本取得时优先直接计算。')
    table(['补充分析对比','负','零','正','最小','下四分位','中位','上四分位','最大'],
          [[k,r['negative'],r['zero'],r['positive'],*[f'{x:+.2f}' for x in r['five_numbers']]]
           for k,r in grid['sensitivity_pp'].items()])
    out.append('分布单位为百分点，256 个额外划分 × 24 个平局顺序。两种判据各比较单次与双次，交互项等于 H 下增加执行的差减去 A 下增加执行的差。汇总与主划分分开展示。6,144 个格点不是独立样本，均值与符号频次不作显著性检验。')
    out.append('[原始分析记录](airline-plan.md) · [补充分析记录](airline-sensitivity-plan.md) · [主要计数](airline.json) · [6,144 行 CSV](airline-grid.csv) · [分折与原始数组](airline-sensitivity.json) · [图 7](figures/airline.png)')
    out.append('## 10　列总数准确时的核验代价')
    theory=read('count-advice')
    out.append('以下皆为数学实例。假定每列有 n 个二元单元，单元的位置相互独立可变，每次核验单价相等，'
               '提示用于安排顺序。列总数虽在这一类输入上正确，放行仍须对任意错误提示安全。若把列总数作为可信证明，'
               '排序本身即可确定结果。这个区别决定定理 4A 的用途。')
    out.append('下表仅取六选一。t 表示达到极值时各列相同的成功总数，可能不唯一。严格下界另用相差一个成功的两组。'
               '移动失败位置只讨论 n≥2。后两项均为下界。最坏比以同一张表的最小证书作分母。')
    table(['每列 n','极值 t','准确总数最优最坏比','严格下界','移动失败位置','一般上界'],
          [[s['n'],'、'.join(map(str,s['extremal_totals'])),*[f"{float(Fraction(s[key])):.4f}"
            if s[key] else '—' for key in ('worst','strict','displaced','upper')]]
           for s in theory['grid'] if s['C']==6 and s['k']==1])
    out.append('**一列只挪动一次失败。** 先令 k 不超过候选数的一半，入选者全胜，落选者各败一次且在平局时优先。'
               '预测也给出这些总数。每个落选者的真实失败在剔除预测失败位置后独立均匀分布。'
               '每个入选者须全查，找到每个落选者的失败至少平均读 n/2 条。分母为 kn+C−k。'
               '因此最坏比至少为 (C+k)n / [2(kn+C−k)]。逐格预测错误率仅为 2(C−k)/(Cn)。'
               'k 较大时交换两侧并反转优先级。入选组相对落选组严格领先。')
    out.append('**两列且无提示。** 对第二列取补，结果由 2n 位的和是否达到 n 决定。'
               '若达到阈值，必须读到 n 个 1，否则必须读到 n+1 个 0。设需 q 个支持项、实际有 b 个。'
               '均匀顺序期望为 q(2n+1)/(b+1)，除以 q 后最坏为 (2n+1)/(n+1)。'
               '恰有 n 个 1 且位置均匀时所有自适应策略至少需要相同的平均代价。'
               '这给出无提示的精确值，不能把准确总分条件下的有限公式外推到一般无提示场景。')
    out.append('独立枚举覆盖 '+format(sum(s['checked'] for s in theory['small']),',')+
               ' 个列总分向量。每个向量另枚举可行支持量，以跨界分差直接计算最少证据。'
               '[条件与核查范围](count-advice-plan.md) · [99 组精确分数](advice-grid.csv) · '
               '[原始计算](count-advice.json) · [零错误策略](../../analysis/count_advice.py) · '
               '[穷举测试](../../analysis/test_count_advice.py)')
    out.append('## 11　固定每列预测的分布，改变与题目的对应关系')
    d=read('placement')
    mob,air=d['mobile']['cuts'],d['airline']
    groups=[('移动首位',mob['1']['total']),('移动前二',mob['2']['total']),('航空合计',air['total']),
            *air['by_model'].items(),('航空首轮',air['by_stage']['1']),('航空次轮',air['by_stage']['2'])]
    out.append('各组均恢复相同参考晋级集合。先按原题号破平，跨列共用一个行置换或分别独立打乱每列预测。'
               '再只随机改变同分项的任务号优先级。看到航空读数对题号敏感后，按原来的 512 个抽取编号配对交叉复算。'
               '重复抽取只反映顺序与位置，对应的模拟误差不可推算为新任务上的区间。')
    table(['目标','原序','行置换','列置换','只换优先级','行置换且换序','列置换且换序'],
          [[name,r['original'],*[f"{r['permutations'][m]['mean']:.3f}"
            for m in ('rows','columns','ties','rows_ties','columns_ties')]] for name,r in groups])
    out.append('下表中每次列置换与原预测共用一个随机优先级，仅比较对应的读取数之差。'
               '按可查数归一化，便于比较不同来源。各小计不可与总数相加。')
    rows=[]
    for name,r in [*groups,*[(v['domain'],v) for v in mob['1']['panels']]]:
        s=r['permutations']['columns_paired']
        rows.append([name,r['available'],f"{s['mean']:.3f}",f"{100*s['mean']/r['available']:.2f}%",
                     f"{s['mc_se']:.3f}",f"{s['low']} 至 {s['high']}",s['cheaper'],s['same'],s['costlier']])
    table(['来源','可查','平均增量','占比','模拟标准误','观测范围','负','零','正'],rows)
    out.append('批量实现先按预测支持位置排序。对一个候选分隔者 w，设入选者断点为已知成功数减去破平所需的一票，'
               '落选者断点为可能总分上界加上相应一票。分隔分数 z 增大时，每越过一个断点，总配额的斜率增加一。'
               '在不另加限制时，第 C−k 小的断点给出最靠左的最小值，再截到可行区间，最后按总数、z、w 排序。'
               '程序对所有路径检查核定前一刻与核定时刻，并在每个面板的原序和五类条件各抽首尾一条完整轨迹，'
               '同逐格枚举分隔点的实现逐次核对，合计 792 条。')
    out.append('[预先说明](count-advice-plan.md) · [交叉检查前记录](placement-tie-plan.md) · '
               '[分面汇总](placement.json) · [全部 553 行 CSV](placement-grid.csv) · '
               '[批量复算](../../analysis/placement_replay.py) · [独立测试](../../analysis/test_placement_replay.py) · '
               '[图 8](figures/advice.png)。CSV 中 panel 表示 72 个输入面板，另有 7 个合计或小计。'
               '原序与换序等五组的单位为读取数，末两组为相同换序下打乱位置减原预测的配对差。'
               'uniform 和 ideal_count_only 按精确分数保存，导入表格软件时建议按文本读取。')
    out.append('## 12　固定航空选型，人工验证能说明什么')
    h=read('airline')['human_validation']
    cases=[*h['by_model'].items(), ('合计',h['pooled'])]
    out.append('复核减重跑。按四个字段识别同一条记录，合并执行顺序带来的重复，并抵消双方相同的使用次数。'
               '涉及指两组并集，覆盖指非零系数记录中已有人评的数量。绝对系数和计及一份人工裁决可同时解决的多个位置。'
               '对照[原论文](https://arxiv.org/abs/2611.14581v2)与[人评分析计划](airline-human-plan.md)。')
    table(['基座','配对','复核去重','重跑去重','涉及','抵消','非零','覆盖','覆盖权重','总权重','覆盖中与 H 不同'],
          [[m,x['pairs'],*x['distinct_arms'],x['union'],x['cancelled'],x['nonzero'],x['sampled_nonzero'],
            x['sampled_mass'],x['mass'],x['discordant_nonzero']] for m,x in cases])
    out.append('未标注处的取值允许任意变化。差值由已知的加权和加上缺失处的贡献给出。'
               '直接扩张把各层 A1 乘系数后按逆抽样率扩张，残差法将 A1 减 H 后作同样扩张并加上完整 H 差值。'
               '按层内等概率无放回、层间独立的假设，用方差上界得到的两种逐项 95% 设计区间与可行范围相交后，均保留整个范围。'
               '不将 60 条的未加权比例当作总体比例。所有差值与半径以百分点给出。')
    table(['基座','原生','混合','下界','上界','直接扩张','残差法','保守半径'],
          [[m,*[f"{value:+.3f}" for value in (x['native_pp'],x['bounds']['mixed_pp'],*x['bounds']['range_pp'],
            x['design']['direct']['pp'],x['design']['difference']['pp'])],
            f"{x['design']['conservative_radius_pp']:.3f}"] for m,x in cases])
    out.append('若只允许未标注处至多 E 个额外分歧，按翻转 H 的单条有符号影响排序，取至多 E 个有利项或不利项。'
               'E 为零就是已知用 A1、其余用 H 的混合情况。每个基座从头单独算，极值对应的分歧集合可以不同。')
    table(['基座','E','下界分子','上界分子','下界（点）','上界（点）'],
          [[m,r['at_most'],r['low'],r['high'],f"{100*r['low']/x['pairs']:.3f}",f"{100*r['high']/x['pairs']:.3f}"]
           for m,x in cases for r in x['bounds']['error_limits']])
    table(['基座','变为正','变为负','至少 +5 点','至多 −5 点','全宽 ≤10 点','≤5 点','≤1 点','精确值'],
          [[m,*x['bounds']['first_feasible'].values(),*x['bounds']['minimum_new_for_width_pp'].values()]
           for m,x in cases])
    out.append('前四列为达到指定方向或差值至少需多少处额外分歧，后四列为不依靠随机化时还需多少份可靠裁决。'
               '二者分别度量原生判据的脆弱性和补标工作量。')
    out.append('## 13　追加人工抽检的精确规划')
    out.append('这是[一次性抽样方案](airline-followup-plan.md)。未生成新标签。上游说明明确不提供完整模拟对话，v9 的 .sim.json 数为零，仅能核对 60 份航空标注包。剩余记录需另取得同一执行的完整授权材料才可补审。将所有待审负权项反向，目标分子是 −390 加上变换后的成功位置数。'
               '双倍记录有两个独立编号的位置，共用同一份固定裁决。抽样单位是位置。'
               '先全查双倍记录时，已知项加上两倍的反向编码后成功数，再对剩余单倍位置的总数作区间估计。')
    d=h['followup']
    rows=[]
    for scheme,title in [('positions','全部位置'),('census_first','先审双倍')]:
        for target,z in d[scheme]['targets'].items():
            unique=z['unique_including_census']
            rows.append([title,target,z['draw'],unique['minimum'],f"{unique['mean']:.3f}",unique['maximum'],
                         z['witness'],f"{z['limits'][0]} 至 {z['limits'][1]}",f"{z['coverage']['minimum_pct']:.5f}%"])
    table(['方案','全宽目标（点）','抽取位置','最少裁决','期望裁决','最多裁决','最宽时样本成功数例','该例成功总数范围','最低覆盖'],rows)
    out.append('裁决数含必查项。双倍记录优先方案的例子只列剩余 480 个位置的总数。'
               '对 N 个位置抽 n 个，真实成功数 K，观察成功数 x。设 A(K,x) 为至少含 x 个成功位置的 n 元子集数，'
               '下端点为首个满足 40A(K,x) 大于组合数 C(N,n) 的 K。每将一个失败位置改为成功，仅包含它且其他成功数恰为 x−1 的子集新增，'
               '故 A(K+1,x)−A(K,x) 等于 C(K,x−1)C(N−K−1,n−x)。上端点用成功与失败互换求得。'
               '两方案合计检查 1,258 个抽取量。对八个入表方案以直接概率质量求和独立复验所有 K 的最低覆盖。'
               '固定样本量保证不允许根据中途结果再换方案，也不能抵消人评误差或外部效度问题。')
    out.append('[原始 16 层及完整曲线](airline.json) · [归并与精确界](../../analysis/airline_human.py) · '
               '[区间程序](../../analysis/airline_followup.py) · [按上游 CSV 复核](../../analysis/test_airline_human.py) · '
               '[逐项超几何核对](../../analysis/test_airline_followup.py)')
    return '\n\n'.join(out)+'\n'


if __name__=='__main__':
    (ROOT/'data-tables.md').write_text(supplement(),encoding='utf8',newline='\n')
    (ROOT/'resource-grid.csv').write_text(budget_csv(),encoding='utf8',newline='\n')
    (ROOT/'advice-grid.csv').write_text(advice_csv(),encoding='utf8',newline='\n')
    (ROOT/'placement-grid.csv').write_text(placement_csv(),encoding='utf8',newline='\n')
    (ROOT/'airline-grid.csv').write_text(airline_csv(),encoding='utf8',newline='\n')
    (ROOT/'coverage-grid.csv').write_text(coverage_csv(),encoding='utf8',newline='\n')
