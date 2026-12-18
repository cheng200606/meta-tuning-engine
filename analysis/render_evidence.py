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
    return '\n\n'.join(out)+'\n'


if __name__=='__main__':
    (ROOT/'data-tables.md').write_text(supplement(),encoding='utf8',newline='\n')
    (ROOT/'resource-grid.csv').write_text(budget_csv(),encoding='utf8',newline='\n')
