"""Validate paper outputs in place. No paid APIs, no one-shot benchmark evaluation."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
from subprocess import check_output
import sys
from fractions import Fraction

from render_english_refs import bibliography
from render_bibliography import library
from render_evidence import supplement, budget_csv, coverage_csv, airline_csv, advice_csv, placement_csv

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / 'docs/paper'
SCRIPTS = Path(__file__).resolve().parent
MANIFEST = PAPER / 'checksums.json'


def read(key):
    return json.loads((PAPER / (key + '.json')).read_bytes())


def require(ok, description):
    if not ok:
        raise ValueError(description)


def checksums():
    files = [ROOT / n for n in ['tasks/g0/tasks.manifest.json', 'configs/retail-calibration-split.json',
                                'docs/g0-protocol.md', 'pnpm-lock.yaml', 'packages/search/src/halving.ts',
                                'packages/search/src/index.ts', 'packages/search/src/review-rerun.ts',
                                'packages/search/src/review-certificate.ts', 'scripts/stratify-tasks.ts',
                                'packages/search/src/cost-ledger.ts', 'scripts/manifest-hash.ts', 'scripts/run-search.ts',
                                'configs/bases.yaml','configs/availability.yaml',
                                'packages/search/src/g0-report.ts', 'packages/action-space/src/index.ts',
                                'packages/runner/src/answer-normalize.ts', 'packages/search/src/artifacts.ts',
                                'docs/g0-decision-v11.md', 'docs/review-vs-rerun-preregistration.md',
                                'package.json', 'pnpm-workspace.yaml', 'packages/search/package.json',
                                'packages/search/src/review-certificate.test.ts', 'packages/search/src/review-rerun.test.ts']]
    for date in ['2026-11-10', '2026-11-19']:
        root = ROOT / 'experiments' / (date + '-m1-g0-full')
        files.extend(root / name for name in ('episodes.jsonl', 'config.snapshot.json', 'report.json'))
    files.append(ROOT / 'experiments/2026-11-10-m1-g0-full/repair-episodes.jsonl')
    files.extend(SCRIPTS / s for s in (
        'audit-schedules.ts', 'replay-g0-selection.ts', 'v11_recompute.ts', 'v11_recompute.test.ts', 'g0_crossfit.py', 'masked_replay.py',
        'arb_audit.py', 'arb_uncertainty.py', 'arb_grouped.py', 'arb_transfer.py', 'arb_variants.py', 'certificate_cost.py', 'paired_design.py',
        'mobile_audit.py', 'mobile_sensitivity.py', 'forecast_audit.py', 'fetch-mobile-labels.ps1', 'shared_audit.py',
        'active_selection.py', 'active_order.py', 'test_active_order.py',
        'advice_figure.py', 'count_advice.py', 'test_count_advice.py', 'placement_replay.py', 'test_placement_replay.py',
        'telecom_replay.py', 'telecom_size.py', 'test_telecom_replay.py', 'telecom_figures.py', 'fetch-telecom.ps1',
        'telecom_components.py', 'telecom_budget.py', 'budget_figures.py', 'test_telecom_budget.py',
        'airline_draw.py', 'test_airline_draw.py',
        'airline_human.py', 'test_airline_human.py', 'airline_followup.py', 'test_airline_followup.py',
        'airline_replay.py', 'airline_sensitivity.py', 'test_airline.py', 'airline_figure.py', 'fetch-airline.ps1',
        'render_evidence.py', 'export_paper_bundle.py', 'profile_replays.py',
        'english_figure.py', 'render_english_refs.py', 'render_bibliography.py', 'build-english.ps1', 'check_paper_pdf.py',
        'plan_retail_panel.py', 'test_retail_panel.py',
        'paired_search_blocks.py', 'test_paired_search_blocks.py',
        'crossed_coverage.py', 'crossed_direction.py', 'coverage_figure.py',
        'test_crossed_coverage.py', 'test_crossed_direction.py',
        'test_selection_audit.py', 'test_shared_audit.py', 'test_forecast_audit.py', 'test_paired_holdout.py',
        'verify_retail_evidence.py', 'export-retail-calibration-review.py', 'retail-calibration-annotations.json',
        'summarize-retail-calibration.py', 'paper_figures.py', 'render_paper.py', 'verify_paper.py',
        'retail-calibration-worker.ts', 'run-retail-deepseek-calibration.py', 'fetch-arb-dev.ps1',
        'retail_agent.py', 'retail_scoring.py', 'luna_retail_protocol.py', 'paired_holdout.py'))
    files.extend(p for p in PAPER.rglob('*') if p.is_file() and p != MANIFEST)
    result = {}
    for file in sorted(files):
        raw = file.read_bytes()
        if file.suffix.lower() not in ('.pdf', '.png'):
            raw = raw.replace(b'\r\n', b'\n')
        result[file.relative_to(ROOT).as_posix()] = hashlib.sha256(raw).hexdigest()
    return result


def check_english(tables):
    """Check all printed numeric rows in both languages, including reordered excerpts."""
    tex = (PAPER/'en/main.tex').read_text(encoding='utf8')
    bib = (PAPER/'en/references.tex').read_text(encoding='utf8')
    require(bib == bibliography(), 'Stale English references')
    bodies = re.findall(r'\\begin\{tabular\}.*?\n(.*?)\\end\{tabular\}',tex,re.S)
    selected = [tables[0],tables[2],tables[5]+tables[6],tables[8],
                [tables[10][i][:-1] for i in (0,1,6,7,8,9)],tables[11],tables[12],tables[13],tables[14],tables[15],tables[16]]
    def numeric(values):
        return [None if value in ('--','—') else [float(x.replace(',','')) for x in value.replace('\\','').replace('$','').replace('−','-').rstrip('%').split('/')]
                for value in values[1:]]
    for body,expected in zip(bodies,selected,strict=True):
        rows = [[v.strip() for v in line.rstrip()[:-2].split('&')] for line in body.splitlines()
                if line.rstrip().endswith('\\\\') and re.match(r'^[^&]*&\s*\d',line)]
        for actual,row in zip(rows,expected,strict=True):
            require(numeric(actual)==numeric(row), 'English table: '+str(actual))
    return bib.count(r'\bibitem{')


def check_telecom(tables):
    data, sizes = read('telecom'), read('telecom-size')
    components = read('telecom-components')
    require(components['revision']==data['revision'] and components['excluded_task_count']==3, 'Omission data')
    require(data['revision']==sizes['revision'] and len(data['files'])==8, 'Telecom provenance')
    panels = data['panels']
    require(list(panels)==['default','op'], 'Telecom panels')
    rows = [v for p in panels.values() for v in p['counts']['by_model_policy'].values()]
    for row,obs in zip(tables[7],rows,strict=True):
        keys = ['primary','joint','changed','primary_discordant','joint_discordant']
        require(list(map(int,row[2:]))==[obs[k] for k in keys] and obs['records']==456 and obs['pairs']==684,row)
        require(obs['primary']-obs['joint']==obs['changed'],'Non-nested proxy')
    keys = ['fixed_original','fixed_workflow','primary','review','rerun','mixed','full_pair']
    for row,name in zip(tables[8],keys,strict=True):
        expected=[]
        for panel in panels.values():
            value = panel['primary']['methods'][name]
            rate = 100*value['earned']/value['possible']
            require(round(rate,8)==value['success_pct'],'Selection percentage')
            expected.extend([str(value['workflow']),f'{rate:.2f}%'])
        require(row[1:]==expected,row)
    for mode,ref in [('default',[-1.21,.66]),('op',[-.51,4.93])]:
        panel = panels[mode]
        for subset,raw in [('all', panel),('complete',panel['complete_tasks'])]:
            part = components['panels'][mode][subset]
            for axis in ('has_action','rule_set'):
                for key,value in raw['counts']['total'].items():
                    require(sum(cell[key] for cell in part[axis].values())==value,'Rule decomposition: '+key)
            require(part['multiple']==0 and part['isolated']==raw['counts']['total']['changed'],'Unexplained reversals')
            for item in part['omissions'].values():
                for key in ('changed','eligible'):
                    require(sum(r[key] for r in item['by_model_policy'].values())==item[key],key)
                for key,source in [('original','primary'),('workflow','workflow_priority')]:
                    if source in raw:
                        for ours,theirs in [('full_once','review'),('full_twice','full_pair')]:
                            require(item['selection'][key]['methods'][ours]==raw[source]['methods'][theirs],
                                    'Independent selector mismatch')
        rules=components['panels'][mode]['all']['omissions']
        require([x['changed'] for x in rules.values()]==([13,4,4,31] if mode=='default' else [3,3,0,17]),
                'Single-omission counts')
        extra = sizes['panels'][mode]
        require([round(x,2) for x in panel['bootstrap']['review_minus_rerun_pp']]==ref,'Task bootstrap')
        for priority,setting in [('original','primary'),('workflow','workflow_priority')]:
            curve = extra['curves'][priority]
            full = panel[setting]
            require(full['decisions']==72 and [x['size'] for x in curve]==[*range(1,66),'all_available'],
                    'Telecom selection grid')
            for method in ('primary','review','rerun','full_pair'):
                require(curve[-1][method]==full['methods'][method]['success_pct'],'Full pool sanity check')
            for trial in curve:
                require(abs(trial['review_minus_rerun_pp']-trial['review']+trial['rerun'])<2e-8,trial)
        orders = extra['orders']
        w = panel['primary']['workload']
        require(len(orders['rows'])==w['distinct_initial_searches']==24, 'Initial searches')
        for key,value in orders['total'].items():
            total = sum(Fraction(r[key]) for r in orders['rows'])
            require(float(total)==value,'Telecom workload: '+key)
        for x,y in [('over_pool','uniform_expected'),('available','eligible'),('directed','directed_reads'),
                    ('hindsight','hindsight')]:
            require(abs(orders['total'][x]-w[y])<1e-9,x)
    require([round(v[3]['review_minus_rerun_pp'],4) for v in
             sizes['panels']['default']['curves'].values()]==[-1.0846,.4129],'Small subsets')


def check_budgets(rows):
    data = read('telecom-budget')
    published = read('telecom')
    require(data['revision']==published['revision'],'Changed capped panel source')
    require(data['levels']==['0','1/16','1/8','1/4','1/2','3/4','1'] and
            data['prices']==['1/4','1','4','16'],'Missing budget conditions')
    expected = []
    for mode,panel in data['panels'].items():
        for priority,group in panel.items():
            target = published['panels'][mode]['primary' if priority=='original' else 'workflow_priority']
            require(list(group)==data['levels'],'Cap levels')
            for level,x in group.items():
                n = x['searches']
                cap = x['total_cap']
                require(n==24 and cap==16*sum(int(m*Fraction(level)) for m in (65,78,85)),'Search caps')
                require(x['initial']['success_pct']==target['methods']['primary']['success_pct'],'Initial choice')
                require(list(x['rerun'])==data['prices'],'Missing unit price')
                for kind,r in x['review'].items():
                    require(abs(r['read_expected']+r['unused']-cap)<1e-6 and r['unused']>=0,'Audit charge')
                    require(abs(r['certified_pct']-float(Fraction(r['certified_fraction'])*100/n))<1e-7,
                            'Certification percentage')
                    if level=='1':
                        require(r['certified_pct']==100 and r['fallback_primary']['success_pct']==
                                target['methods']['review']['success_pct'],'Review endpoint')
                    if r['certified_fraction']=='0':
                        require(r['certified_selection_pp']==0 and r['fallback_original']['success_pct']==
                                target['methods']['fixed_original']['success_pct'],'No release under cap')
                    for choice in ('fallback_primary','fallback_original'):
                        score = x['initial']['success_pct']+r['certified_selection_pp']
                        if choice=='fallback_original':
                            score += r['fallback_effect_pp']
                        require(abs(score-r[choice]['success_pct'])<1e-6,'Attribution')
                for price,v in x['rerun'].items():
                    require(v['extra_executions']*Fraction(price)==v['spent'] and
                            v['spent']+v['unused']==cap and v['unused']>=0,'Rerun charges')
                    require(abs(v['success_pct']-x['initial']['success_pct']-v['rerun_effect_pp'])<1e-6,'Rerun effect')
                    if level=='1' and price=='1':
                        require(v['success_pct']==target['methods']['rerun']['success_pct'],'Rerun endpoint')
                    if not cap:
                        require(v['success_pct']==x['initial']['success_pct'],'Initial endpoint')
        main = panel['original']['1/8']
        for audit in main['review'].values():
            expected.append([f"{audit['certified_pct']:.2f}%", f"{audit['read_expected']:.2f}",
                             f"{audit['fallback_original']['success_pct']:.2f}%",
                             f"{audit['fallback_primary']['success_pct']:.2f}%",f"{main['rerun']['1']['success_pct']:.2f}%"])
        reference = published['panels'][mode]['primary']
        require(main['review']['directed']['read_expected']==reference['workload']['directed_capped_reads']
                and main['review']['directed']['fallback_original']['success_pct']==
                reference['methods']['capped_directed']['success_pct'],'Original deterministic cap')
    require(expected==[r[1:] for r in rows],'Capped comparison table')
    grid=budget_csv()
    require(len(grid.splitlines())==309 and (PAPER/'resource-grid.csv').read_text(encoding='utf8')==grid,
            'Missing resource rows')


def check_crossed(rows):
    """No numeric dependencies for the quick check. Recompute uses the analytic programs."""
    coverage, direction = read('crossed-coverage'), read('direction-power')
    require(coverage['alpha']==direction['alpha']=='1/40', 'Crossed error rates')
    require(coverage['type'].startswith('hypothetical_') and direction['type'].startswith('hypothetical_'),
            'Analytic planning labels')
    require((PAPER / 'coverage-grid.csv').read_text(encoding='utf8')==coverage_csv(), 'Stale planning grid')
    below = 0
    for row, (key, info) in zip(rows, coverage['scenarios'].items(), strict=True):
        test = direction['scenarios'][key]
        laws = [info[k] for k in ['search', 'family']]
        probabilities = [Fraction(v['positive_probability']) for v in laws]
        expected = math.prod(v['support'][0]*(1-p)+p for v, p in zip(laws, probabilities, strict=True))
        require(test['effect_pp']==float(expected*100), 'Target gap')
        coords = [(n,m) for n in [12,24,48,96,192] for m in [12,24,48,96,192]]
        cells = {}
        for coord, c, d in zip(coords, info['grid'], test['grid'], strict=True):
            require(all((r['searches'],r['families'])==coord for r in (c,d)), 'Count axes')
            require(c['effect_pp']==test['effect_pp'],'Planning truth')
            mass = 1-math.prod(1-(1-p)**n if v['support'][0]==0 else 1
                               for v,p,n in zip(laws, probabilities, coord, strict=True))
            require(abs(c['all_zero_axis_pct']-100*float(mass))<1e-8, 'No disagreement probability')
            rate = c['percentile']['coverage_pct']
            if expected:
                require(rate <= 100*(1-float(mass))+1e-8, 'Percentile impossibility bound')
            else:
                require(abs(rate+c['percentile']['positive_pct']+c['percentile']['negative_pct']-100)<1e-8,
                        'Null false positive rate')
            require(min(c[k]['coverage_pct'] for k in ('known_support','ternary'))>=97.5-1e-8, 'Exact coverage')
            require(d['negative_pct']+(0 if expected else d['positive_pct']) <= 2.5+1e-8, 'Directional error')
            below += rate < 97.5
            cells[coord]=rate
        fields = ['%.2f'%test['effect_pp']]+['%.2f'%cells[c] for c in [(24,24),(96,24),(24,96),(96,96)]]
        if test['planning']:
            equal, best = (test['planning'][k] for k in ('first_equal','minimum_count_sum'))
            require(min(equal['positive_pct'],best['positive_pct'])>=80, 'Planned directional power')
            fields += [str(equal['searches']),f"{best['searches']}/{best['families']}"]
        else:
            require(not expected, 'Unplanned alternative')
            fields += ['—','—']
        require(row[1:]==fields,'Planning table '+key)
    require(below==123, 'Coverage diagnostic count')


def check_airline_humans(labels, plans):
    data = read('airline')
    r = data['human_validation']
    require(data['source']['materials']==dict(full_simulations=0, airline_annotation_packets=60) and
            data['source']['human']['public_groups']==dict(distinct=58, multiplicities={'1':56,'2':2},
                conflicting_labels=0), 'Scope of public human labels')
    strata = r['strata']
    require(len(strata)==16 and sum(s['population'] for s in strata.values())==1200 and
            sum(s['sampled'] for s in strata.values())==60 and
            all(Fraction(s['weight'])==Fraction(s['population'],s['sampled']) for s in strata.values()),
            'A1 frame')
    a = r['pooled']
    require((a['union'],a['cancelled'],a['nonzero'],a['mass'],a['sampled_mass'],a['sampled_nonzero'],
             a['discordant_nonzero'])==(670,10,660,820,44,32,7),'Validation coverage')
    values = [*r['by_model'].values(), a]
    for row, q in zip(labels, values, strict=True):
        w = {int(k):v for k,v in q['coefficients'].items()}
        den = q['pairs']
        b = q['bounds']
        lo, hi = b['range_numerators']
        require(sum(w.values())==q['nonzero'] and sum(x*v for x,v in w.items())==0 and
                sum(abs(x)*v for x,v in w.items())==q['mass'] and
                hi-lo==q['mass']-q['sampled_mass'] and b['unknown_nonzero']==q['nonzero']-q['sampled_nonzero'],
                'Signed multiplicities')
        num = q['native_counts'][0]-q['native_counts'][1]
        require(list(map(int,row[1:4]))==[den,q['nonzero'],q['sampled_nonzero']] and
                [float(v.replace('−','-')) for v in row[4:]]==
                [round(100*x/den,2) for x in (num,b['mixed_numerator'],lo,hi)], 'Human endpoints table')
        for k in ('direct','difference'):
            est = q['design'][k]
            require(est['intersected_95_pp']==b['range_pp'] and
                    round(float(100*Fraction(est['estimated_total'])/den),8)==est['pp'], 'A1 estimator')
    b = a['bounds']
    require(b['first_feasible']==dict(positive=0,negative=1,plus_5pp=15,minus_5pp=16) and
            b['error_limits'][1]==dict(at_most=1,low=-1,high=3) and
            b['known_numerator']==-10 and b['unknown_by_magnitude']=={'1':480,'2':148}, 'A1 sensitivity')
    d = r['followup']
    require(d['offset']==-390 and d['denominator']==600 and d['tail']=='1/40', 'A1 draw target')
    for t, row in zip(('10','5','1','0'),plans,strict=True):
        for scheme,N in [('positions',776),('census_first',480)]:
            p = d[scheme]
            info = p['targets'][t]
            n = info['draw']
            require(p['population']==N and len(p['max_width'])==N+1 and
                    n==next(i for i,x in enumerate(p['max_width']) if x<=6*int(t)) and
                    info['limits'][1]-info['limits'][0]==p['max_width'][n], 'A1 precision')
            f = Fraction(info['coverage']['minimum_fraction'])
            require(Fraction(19,20)<=f<=1 and info['coverage']['minimum_pct']==round(float(100*f),8),
                    'A1 worst-case coverage')
        light, both = [d[x]['targets'][t] for x in ('census_first','positions')]
        m = both['draw']
        mean = Fraction(m)-Fraction(148*m*(m-1),776*775)
        require(Fraction(both['unique_including_census']['mean_fraction'])==mean and
                row[1:]==[str(b['minimum_new_for_width_pp'][t]),str(light['draw']),str(light['draw']+148),
                           f"{light['coverage']['minimum_pct']:.2f}%",str(m),f"{float(mean):.2f}"],
                'A1 follow-up table')


def check_airline(table):
    """Check the full sensitivity grid without NumPy or the upstream ZIP."""
    from itertools import permutations
    air, sensitivity = read('airline'), read('airline-sensitivity')
    require(air['sha256']==sensitivity['source'] and air['source']['files_checked']==3600, 'Airline source')
    require(air['source']['terminal']=={'completed':1178,'safe_stop':3,'timeout':19}, 'Airline status')
    a = air['observations']['all']
    require(a['covered']==19 and a['missed']==573 and a['flagged']==51 and
            a['versus_native']['A']['discordant']==592 and a['repeated_disagreements']['H']==280, 'Native checks')
    for row in sensitivity['thresholds']:
        require(row['covered']+row['missed']==row['disagreements'] and
                row['covered']<=row['flagged'] and row['missed']>=549, 'Screening counts')
    human = air['source']['human']
    for name, item in human['unweighted'].items():
        require(item['both_pass']+item['both_fail']+item['discordant']==60 and
                item['pass_only']+item['reference_only']==item['discordant']==(13 if name=='H' else 27),
                'Airline human adjudication')
    methods = air['staged']['methods']
    for row,k in zip(table,[*air['candidates'],'initial','policy','hybrid','review','rerun','full_pair'],strict=True):
        s = methods[k]
        require([*s['by_model'].values(),s['successes'],s['winner_disagreements'],
                 air['direct']['methods'][k]['successes']]==list(map(int,row[1:])), 'Airline table '+k)
        require(sum(s['by_model'].values())==sum(s['by_fold'])==s['successes'] and
                sum(s['winners'])==60 and s['denominator']==600, 'Airline denominators')
    require(methods['uniform']['expected_successes']==sum(methods[k]['successes'] for k in air['candidates'])/4==290.5,
            'Fixed configurations')
    require((methods['review']['successes'],methods['rerun']['successes'],
             methods['rerun']['winner_disagreements'])==(284,286,41), 'Airline comparison')
    ref = air['sensitivity']['comparisons']['pooled']
    require(ref['task_percentiles_pp']==[-6.,5.16666667] and
            ref['leave_one_range_pp']==[-3.40136054,1.36054422], 'Airline sensitivity')
    records = [item for path in air['certificates']['paths'] for item in path['rounds']]
    total = air['certificates']['total']
    require(len(records)==total['stages']==60 and sum(r['pool'] for r in records)==total['pool']==3600 and
            sum(r['lower'] for r in records)==total['lower']==1850 and
            abs(sum(Fraction(r['uniform']) for r in records)-total['uniform'])<1e-8,
            'Airline certificate costs')
    for method,value in total['reads'].items():
        require(sum(r['reads'][method] for r in records)==value,'Airline audit order '+method)
    require(sensitivity['priorities']==[''.join(p) for p in permutations('0123')] and
            len(sensitivity['values'])==len(sensitivity['task_folds'])==256, 'Stress layout')
    all_gaps = []
    for i, (folds,values) in enumerate(zip(sensitivity['task_folds'],sensitivity['values'],strict=True)):
        ranking = sorted(range(50), key=lambda t:hashlib.sha256(f'airline-v9-stress:{i}:{t}'.encode()).digest())
        require(folds==[sorted(ranking[k::5]) for k in range(5)] and len(values)==24, 'Stress folds')
        gaps = []
        for initial,h,b,g,d,changed in values:
            require(0<=changed<=d<=60 and abs(h-b)<=10*changed and
                    all(0<=v<=600 for v in (initial,h,b,g)), 'Airline design counts')
            gaps.append(h-b)
        all_gaps.append(gaps)
    require(sum(min(x)<0<max(x) for x in all_gaps)==sensitivity['partition_sign_changes_with_priority']==205 and
            sum(min(x)<0<max(x) for x in zip(*all_gaps,strict=True))==sensitivity['priority_sign_changes_with_partition']==24,
            'Airline sign changes')
    flat=[v for g in all_gaps for v in g]
    require((sum(v<0 for v in flat),flat.count(0),sum(v>0 for v in flat),min(flat),max(flat))==
            (2581,237,3326,-38,36), 'Airline gap distribution')
    require((PAPER/'airline-grid.csv').read_text(encoding='utf8')==airline_csv(), 'Stale Airline CSV')


def check_active():
    shared, a = read('shared'), read('active-order')
    require((a['seed'],a['draws'],a['tie_tolerance_bits'])==(2026121901,512,1e-12)
            and all(a[k]==shared[k] for k in ('revision','manifests','judges'))
            and set(a['domains'])==set(shared['domains']), 'Active source and design')
    n = a['draws']
    def check_dist(row):
        h = {int(k):v for k,v in row['histogram'].items()}
        require(sum(h.values())==n and min(h.values())>0 and
                (min(h),max(h))==(row['low'],row['high']), 'Active histogram')
        mean = sum(k*v for k,v in h.items())/n
        error = (sum((k-mean)**2*v for k,v in h.items())/(n*(n-1)))**.5
        require(mean==row['mean'] and round(error,8)==row['mc_se'], 'Active summary moments')
        return h
    cases = [(a['pooled'],shared['pooled']['1'])]+[(s,shared['domains'][k]) for k,s in a['domains'].items()]
    for s,ref in cases:
        require(all(s[k]==ref[k] for k in ('trajectories','minimum','disagreements'))
                and [s['winner']]==ref['selected'] and s['scores']==ref['correct']
                and s['uniform']==ref['exact']['shared']['fraction'], 'Panel alignment')
        methods=s['methods']
        require(set(methods)=={'boundary','id','split','coda_code','coda_eq',
                                'ms_46','ms_35','ms_41','ms_45','ms_49'}
                and set(s['boundary_minus'])==set(methods)-{'boundary'}, 'Predefined methods')
        for m,q in methods.items():
            if m in ('id','split','boundary'):
                r=ref['orders'][m]
                require(q['fixed']==r['shared'] and q['trace_sha256']==r['trace_sha256'], 'Simple baseline')
            if m.startswith('coda_'):
                doubled=q['double_grid']
                require(doubled['matches'] and q['fixed']==doubled['fixed'] and
                        q['trace_sha256']==doubled['trace_sha256'], 'Integration sensitivity')
            h=check_dist(q['randomized'])
            require(s['minimum']<=min(min(h),q['fixed']) and max(max(h),q['fixed'])<=s['disagreements'],
                    'Query bounds')
        for m,d in s['boundary_minus'].items():
            h=check_dist(d)
            require(d['mean']==methods['boundary']['randomized']['mean']-methods[m]['randomized']['mean']
                    and d['fewer']==sum(v for k,v in h.items() if k<0) and d['equal']==h.get(0,0)
                    and d['more']==sum(v for k,v in h.items() if k>0), 'Paired query differences')
    main=a['pooled']
    require([main['methods'][m]['fixed'] for m in ('boundary','ms_46','coda_code','coda_eq')]
            ==[25,25,27,38] and [main['boundary_minus']['ms_46'][k] for k in
            ('fewer','equal','more','mean','mc_se')]==[188,149,175,.00390625,.05825848], 'Active comparison')
    for doc,items in [('manuscript.md',['跨界与前者各读 25 票','少读 188 次、持平 149 次、多读 175 次']),
                      ('en/main.tex',['ties our pair rule at 25 reads','188 times, ties 149 times and costs more 175 times'])]:
        body=(PAPER/doc).read_text(encoding='utf8')
        require(all(x in body for x in items), 'Active result '+doc)


def check_advice(table):
    from count_advice import count_plan
    for name, expected, count in [('advice-grid.csv',advice_csv(),99),('placement-grid.csv',placement_csv(),553)]:
        require((PAPER/name).read_text(encoding='utf8')==expected and len(expected.splitlines())==count+1,
                'Stale CSV '+name)
    math_panel = read('count-advice')
    rows, small = math_panel['grid'], math_panel['small']
    require(len(rows)==99 and len({(r['C'],r['k'],r['n']) for r in rows})==99, 'Advice design grid')
    require(len(small)==30 and sum(x['checked'] for x in small)==7792 and
            all(x['checked']==(x['n']+1)**x['C'] for x in small), 'Count vector grid')
    for r in rows + small:
        n,c,k = r['n'],r['C'],r['k']
        # Evaluate the maximum independently, clearing the two denominators.
        fractions=[]
        for t in range(n+1):
            b=n-t
            fractions.append(Fraction((n+1)*(c*t*b+k*t+(c-k)*b),
                                      (t+1)*(b+1)*(k*t+(c-k)*b)))
        bound=max(fractions)
        require(bound==Fraction(r.get('worst',r.get('max_ratio'))), 'Count minimax')
        if 'd' not in r:
            continue
        m,d=min(k,c-k),r['d']
        a=n-d+1
        strict=(n+1)*(Fraction(m*a,a+1)+Fraction((c-m)*d,d+1))/(m*a+(c-m)*d)
        require([t for t,v in enumerate(fractions) if v==bound]==r['extremal_totals']
                and math.isqrt(n)==d and strict==Fraction(r['strict'])<=bound<=Fraction(c,m)
                and Fraction(r['upper'])==Fraction(c,m), 'Strict lower bound')
        require(r['displaced']==(str(Fraction((c+m)*n,2*(m*n+c-m))) if n>1 else None)
                and r['no_hint_two_columns']==(str(Fraction(2*n+1,n+1)) if c==2 else None),
                'Two-column and displaced cases')
    p, mobile, air=read('placement'),read('mobile'),read('airline')
    require((p['seed'],p['draws'])==(2026121902,512) and p['mobile']['sha256']==mobile['sha256']
            and p['airline']['sha256']==air['sha256'], 'Placement inputs')
    def stats(s):
        modes=s['permutations']
        require(set(modes)=={'rows','columns','ties','rows_ties','columns_ties','rows_paired','columns_paired'},
                'Permutation methods')
        for key,r in modes.items():
            n=p['draws']
            se=math.sqrt((n*r['square']-r['total']**2)/(n*n*(n-1)))
            require(r['cheaper']+r['same']+r['costlier']==r['n']==n and r['total']/n==r['mean']
                    and r['low']<=r['mean']<=r['high'] and round(se,8)==r['mc_se'], 'Shuffle moments')
            if key.endswith('_paired'):
                require(r['total']==modes[key[:-7]+'_ties']['total']-modes['ties']['total'], 'Matched ties')
            else:
                require(s['minimum']<=r['low']<=r['high']<=s['available']
                        and r['minus_original']==r['mean']-s['original'], 'Permutation bounds')
    def original(s):
        stats(s)
        plan = count_plan(s['true_counts'],s['k'],s['n'])
        require(list(plan.winners)==s['retained'] and list(plan.quota)==s['quota']
                and plan.minimum_if_correct==s['minimum'] and s['available']==s['n']*s['c']
                and plan.expected_if_correct(s['n'])==Fraction(s['ideal_count_only']), 'Count cost')
    def total(s,panels):
        stats(s)
        require(len(panels)==s['panels'] and
                all(sum(Fraction(row[key]) for row in panels)==Fraction(s[key]) for key in
                    ('minimum','available','uniform','ideal_count_only','original')), 'Aggregation')
        for key,r in s['permutations'].items():
            require(sum(v['permutations'][key]['total'] for v in panels)==r['total'], 'Shuffle aggregation')
    cuts=p['mobile']['cuts']
    for k,v in cuts.items():
        require(len(v['panels'])==6, 'Mobile panel count')
        for s in v['panels']:
            original(s)
            r=mobile['domains'][s['domain']]['cuts'][k]
            require(s['original']==r['calibrated']['methods']['plan']['calls'] and
                    s['true_counts']==r['successes'] and s['uniform']==r['costs']['uniform_fraction'] and
                    s['predicted_counts']==r['calibrated']['successes'], 'Mobile original panel')
        total(v['total'],v['panels'])
    a=p['airline']
    require(len(a['panels'])==60,'Airline panel count')
    for i,s in enumerate(a['panels']):
        original(s)
        path=air['certificates']['paths'][i//2]
        r=path['rounds'][i%2]
        require((s['model'],s['fold'],s['trial'],s['stage'])==
                (path['model'],path['fold'],path['trial'],i%2+1) and
                [s['columns'][j] for j in s['retained']]==r['retained'] and
                s['uniform']==r['uniform'] and s['minimum']==r['lower'] and
                s['original']==r['reads']['A_plan'], 'Airline certified path')
    total(a['total'],a['panels'])
    for key in ('model','stage'):
        for item,s in a['by_'+key].items():
            total(s,[d for d in a['panels'] if str(d[key])==item])
    panels=[cuts['1']['total'],cuts['2']['total'],a['total'],
            *a['by_model'].values(),*a['by_stage'].values()]
    for s,row in zip(panels,table,strict=True):
        expected = [s['available'],s['minimum'],float(Fraction(s['uniform'])),
                    float(Fraction(s['ideal_count_only'])),s['original'],
                    *[s['permutations'][m]['mean'] for m in ('ties','rows_paired','columns_paired')]]
        require([round(x,2) for x in expected]==list(map(float,row[1:])), 'Placement table '+row[0])
    for s,rate,sign in [(panels[0],8.76,512),(panels[2],.52,509)]:
        v=s['permutations']['columns_paired']
        require(round(100*v['mean']/s['available'],2)==rate and v['costlier']==sign,'Placement narrative')


def check_resources():
    from statistics import median
    info = read('runtime')
    review = (PAPER/'submission-review.md').read_text(encoding='utf8')
    commands = result_commands(True, False)
    passes = info['passes']
    require(len(commands)==23 and len(passes)==3, 'Expected three timing passes')
    for seq, p in enumerate(passes, 1):
        require(p['repetition']==seq and [v['report'] for v in p['runs']]==list(commands),
                'Timed outputs')
        require(all(v['program']==commands[v['report']][-1] and v['samples']>0 and v['seconds']>0
                    and v['largest_process_group']>=1 for v in p['runs']), 'Timed commands')
        require(round(sum(v['seconds'] for v in p['runs']), 4)==p['total_seconds'] and
                p['largest_sampled_rss_bytes']==max(v['sampled_peak_rss_bytes'] for v in p['runs']),
                'Timing summary')
    require(median(v['total_seconds'] for v in passes)==info['median_seconds'] and
            max(v['largest_sampled_rss_bytes'] for v in passes)==info['largest_sampled_rss_bytes'],
            'Timing aggregation')
    for i, key in enumerate(commands):
        values = [p['runs'][i] for p in passes]
        seconds = [v['seconds'] for v in values]
        peak = max(v['sampled_peak_rss_bytes'] for v in values)/2**20
        line = (f"| [{key}]({key}.json) | {median(seconds):.2f} | "
                f"{min(seconds):.2f}–{max(seconds):.2f} | {peak:.1f} |")
        require(line in review, 'Timing table '+key)


def check_manuscript():
    doc = (PAPER / 'manuscript.md').read_text(encoding='utf8')
    lit = (PAPER / 'literature.md').read_text(encoding='utf8')
    refs = read('references')
    require(len({r['url'] for r in refs}) == len(refs) == 61, 'Reference list')
    require(library(refs) == (PAPER / 'references.bib').read_text(encoding='utf8'), 'Stale BibTeX library')
    require(sum(len(v['authors']) for v in refs) == 266 and
            len({v['doi'] for v in refs if 'doi' in v}) == 22, 'Bibliographic metadata')
    for i, ref in enumerate(refs, 1):
        linked = f"[{ref['title']}]({ref['url']})"
        require(f"[{i}] {ref['author']} ({ref['year']}). {linked}. {ref['venue']}." in doc and
                f'| {i} | {linked}' in lit, f'Reference {i}')
    cited_ids=set()
    for group in re.findall(r'\[([0-9,–\- ]+)\]',doc.split('### 参考文献\n')[0]):
        for part in group.split(','):
            if not re.fullmatch(r'\d+(?:[–\-]\d+)?',part.strip()):
                continue
            ends=list(map(int,re.split('[–-]',part)))
            cited_ids.update(range(ends[0],ends[-1]+1))
    require(set(range(1,len(refs)+1))<=cited_ids,'Unused Chinese bibliography entries: '+
            str(sorted(set(range(1,len(refs)+1))-cited_ids)))
    for md in PAPER.glob('*.md'):
        for path in re.findall(r'\]\(([^)]+)\)', md.read_text(encoding='utf8')):
            if path != MANIFEST.name and not path.startswith(('http://', 'https://', '#')):
                require((PAPER / path.split('#')[0]).is_file(), f'{md.name}: {path}')
    tables = re.findall(r'(?m)(?:^\|.*\|\n)+', doc)
    tables = [[[v.strip() for v in line.strip('|').split('|')] for line in t.splitlines()[2:]] for t in tables]
    require(list(map(len, tables)) == [8, 9, 4, 10, 5, 7, 6, 8, 7, 2, 10, 6, 7, 10, 7, 3, 4], 'Unexpected table structure')
    cited = check_english(tables)
    check_telecom(tables)
    check_budgets(tables[11])
    check_crossed(tables[12])
    check_airline(tables[13])
    check_airline_humans(tables[15],tables[16])
    check_active()
    check_advice(tables[14])
    check_resources()
    require((PAPER/'data-tables.md').read_text(encoding='utf8')==supplement(),'Stale secondary results')
    from plan_retail_panel import build, SPLIT
    require(build(json.loads(SPLIT.read_bytes()))==read('retail-design'),'Changed development plan')
    records = [r for r in read('schedules')['results'] if not r['binary'] and r['base'] == 'deepseek-v3']
    for line, method in zip(tables[0], ['none','first','pivotal','random','batch','bounds','certified','all'], strict=True):
        values = [sum(r['bounds']['random'] for r in records), 0, 0] if method == 'bounds' else [
            sum(r['stats'][method][k] for r in records) for k in ('reviews','pathMismatch','winnerMismatch')]
        for part, value in zip(line[1:], values, strict=True):
            require(abs(float(part.replace(',', '')) - value) < .0051, line)
    for row, method in zip(tables[1], ['fixed','uniform','cap_only','prompt_only','shared','per_base','random_pair',
                                        'repeat_top2','repeat_all'], strict=True):
        rates = [r['scores'][method]['macro'] for r in read('crossfit')['scenarios'].values()]
        expected = '–'.join(f'{x:.2%}' for x in sorted(set([min(rates), max(rates)])))
        require(row[2] == expected, row)
    ext = read('external')['domains']
    metrics = read('uncertainty')['metrics']
    require(all(m['undefined'] == 0 for m in metrics.values()), 'Unexpected undefined resamples')
    require([round(x, 2) for x in metrics['rule_minus_judge_error_pp']['percentile_95']] == [-12.67,4.67],
            'Error sensitivity')
    require([round(x, 2) for x in metrics['screen_recall_pct']['percentile_95']] == [57.14,100],
            'Recall sensitivity')
    for row, v in zip(tables[2], ext.values(), strict=True):
        numbers = [str(v['tasks'])] + ['/'.join(map(str, v['successes'][m])) for m in ('rule','hybrid','human')]
        numbers += [str(v['cuts']['1']['queries'][n]) for n in ('hybrid_entrant','human_entrant')]
        require(row[1:] == numbers, row)
    for row, variant in zip(tables[3], read('variants')['judges'].values(), strict=True):
        domains = list(variant['domains'].values())
        counts = [sum(r['counts'][k] for r in domains) for k in ('dispute','shared_error')]
        cuts = [r['cuts']['1'] for r in domains]
        good = sum(c['groups']['hybrid'] == c['groups']['human'] for c in cuts)
        total = sum(c['queries']['prioritized_leader'] for c in cuts)
        require(row[2:] == [*map(str, counts), f'{good}/4', str(total)], row)
    group = [d['1'] for d in read('grouped')['domains'].values()]
    for row, method in zip(tables[4], ['individual','by_id','reuse','reuse_dispute','oracle'], strict=True):
        if method == 'oracle':
            numbers = [sum(d['oracle']['min_tasks'] for d in group)]
            numbers += [sum(d['oracle']['mixed_optimum'][p] for d in group) for p in ('0','1','3','10')]
        else:
            policies = [d['policies'][method] for d in group]
            numbers = [sum(d['tasks'] for d in policies)]
            numbers += [sum(d['costs'][p] for d in policies) for p in ('0','1','3','10')]
        require(list(map(int, row[1:])) == numbers, row)
    mobile = read('mobile')['domains']
    require(sum(d['tasks'] for d in mobile.values())==289 and sum(d['observed'] for d in mobile.values())==931,
            'Mobile source counts')
    values = []
    for d in mobile.values():
        cut = d['cuts']['1']
        require(d['complete']+len(d['missing_agents'])==d['tasks'], 'Missing mobile tasks')
        values.append([d['complete'],cut['costs']['minimum'],cut['costs']['uniform']]+
                      [cut['calibrated']['methods'][m]['calls'] for m in ('entrant','leader','plan')])
    totals = list(map(sum,zip(*values)))
    for row, cells in zip(tables[5],values+[totals],strict=True):
        require(row[1:]==[f'{v:.2f}' if j==2 else str(v) for j,v in enumerate(cells)], row)
    secondary = read('mobile-cost')
    sources = secondary['by_anchor']['1']
    require(list(sources)==list(mobile), 'Source mismatch')
    for row, source in zip(tables[6], sources.values(), strict=True):
        expected = [source['calibration'],source['agent']['plan']]+[source['agent_steps'][m] for m in
                                                                   ('entrant','leader','plan_no_confidence','plan')]
        require(list(map(int,row[1:]))==expected, row)
    require(sum(a['agent']['plan']<a['agent_steps']['plan'] for a in sources.values())==3, 'Source comparison')
    plan = [t['costs']['plan'] for t in secondary['by_order']['1']]
    require((len(plan),min(plan),max(plan),sum(plan)/len(plan))==(24,337,367,352),'Tie priority sensitivity')
    runs = [r for r in read('retail')['runs'] if 'agent_responses' in r]
    for row, r in zip(tables[9], sorted(runs, key=lambda x: x['agent_responses']), strict=True):
        require(int(row[2]) == r['agent_responses'] and float(row[5])*1e6 == r['estimated_cny_micros']
                and int(row[3]) == r['luna_calls']-int(r['language_status']=='scored'), row)
    shared = read('shared')
    cases = list(shared['pooled'].values()) + list(shared['domains'].values()) + [v['result'] for v in shared['views'].values()]
    for row, case in zip(tables[10],cases,strict=True):
        orders = case['orders']
        exact = case['exact']['shared']
        vals = [str(case['disagreements']), str(case['minimum']), f"{exact['uniform']:.2f}"]
        vals += [str(orders[m]['shared']) for m in ('id','split','boundary')]+[str(orders['boundary']['independent'])]
        require(row[1:]==vals and exact['minimum']==case['minimum'],row)
        n=case['disagreements']
        omitted=sum(x/math.comb(n,i) for i,x in enumerate(exact['certified_by_omitted_size']) if i)
        require(abs(n-omitted-exact['uniform'])<1e-10,'Shared random-order mean')
    outcomes = []
    for scenario in read('masked')['scenarios'].values():
        count = sum(r['cases'] for r in scenario.values())
        require(count == 3456, 'masked count')
        diff = sum(r['policies']['reveal_9']['successes']-r['policies']['rerun_9']['successes'] for r in scenario.values())
        outcomes.append(100*diff/(6*count))
    require(round(min(outcomes),3) == -.096 and round(max(outcomes),3) == .174, 'masked effect')
    # Direct binomial expansion, independent of iterative power calculation and scipy.
    for r in read('power')['rows']:
        q = r['discordance']
        p = (q + r['effect']) / (2*q)
        result = 0
        for d in range(25):
            mass = math.comb(24,d)*q**d*(1-q)**(24-d)
            for i in range(d+1):
                if 2*sum(math.comb(d,j) for j in range(min(i,d-i)+1)) / 2**d <= .025:
                    result += mass * math.comb(d,i)*p**i*(1-p)**(d-i)
        require(abs(result-r['power']['24']) < 1e-9, 'Exact planning calculation')
    print(f'Validated 17 Chinese and 11 English tables, 7,792 score vectors, 512 active-order priorities, 6,144 Airline designs, 308 budget rows, 175 coverage designs, 61 references ({cited} cited in English), '
          'Telecom counts, masked effect range and 8 planning scenarios.')


def result_commands(include_external, include_local):
    outputs = {'schedules': ['node','--import','tsx/esm','analysis/audit-schedules.ts']}
    for key, file in [('crossfit','g0_crossfit'),('masked','masked_replay'),('power','paired_design'),
                      ('count-advice','count_advice'),('crossed-coverage','crossed_coverage'),('direction-power','crossed_direction'),
                      ('external','arb_audit'),('transfer','arb_transfer'),('grouped','arb_grouped'),('uncertainty','arb_uncertainty'),('variants','arb_variants')]:
        if key in ('external','transfer','grouped','uncertainty','variants') and not include_external:
            continue
        outputs[key] = [sys.executable, 'analysis/' + file + '.py']
    if include_external:
        outputs.update({key:[sys.executable,'analysis/'+filename+'.py'] for key,filename in
                        [('mobile','mobile_audit'),('mobile-cost','mobile_sensitivity'),('shared','shared_audit'),
                         ('active-order','active_order'),
                         ('telecom','telecom_replay'),('telecom-size','telecom_size'),
                         ('telecom-components','telecom_components'),('telecom-budget','telecom_budget'),
                         ('airline','airline_replay'),('airline-sensitivity','airline_sensitivity'),
                         ('placement','placement_replay')]})
    if include_local:
        outputs['retail'] = [str(SCRIPTS / 'out/tau2-bench-v2.0.0/.venv/Scripts/python.exe'),
                             'analysis/verify_retail_evidence.py']
    return outputs


def regenerate(include_external, include_local):
    def run(*args):
        return check_output(args, cwd=ROOT, env={**os.environ,'PYTHONUTF8':'1'})
    run('node','--import','tsx/esm','analysis/v11_recompute.ts')
    for key, args in result_commands(include_external, include_local).items():
        require(json.loads(run(*args)) == read(key), 'Changed source results: ' + key)
        print('Reproduced', key, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-manifest', action='store_true')
    parser.add_argument('--recompute', action='store_true')
    parser.add_argument('--external', action='store_true')
    parser.add_argument('--local-retail', action='store_true')
    args = parser.parse_args()
    check_manuscript()
    if args.recompute or args.external or args.local_retail:
        regenerate(args.external, args.local_retail)
    current = checksums()
    if args.write_manifest:
        MANIFEST.write_text(json.dumps(current, indent=2)+'\n', encoding='utf8', newline='\n')
    else:
        saved = read('checksums')
        require(saved == current, 'Changed inputs: '+str(sorted(k for k in set(saved)|set(current) if saved.get(k)!=current.get(k))))
    print('SHA-256 entries:',len(current))
