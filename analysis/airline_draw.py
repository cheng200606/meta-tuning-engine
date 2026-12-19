"""Local, one-shot A1 sampling and scoring. No transcript retrieval or judge calls.

The v9 release contains no complete simulation logs for the unannotated rows.
Only use draw after arranging lawful access to the original selected records.
The coordinator keeps the receipt and mapping away from all reviewers.
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import random
import re

from airline_followup import limits, pascal
import airline_replay as ar

HERE = Path(__file__).resolve().parent
RESULT = HERE.parent / 'docs/paper/airline.json'
FOLDER = HERE / 'out/airline-a1'
NOTICE = 'Original complete evidence is missing from v9. A draw is a plan, never a human result.'


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return sha256(data).hexdigest()


def inputs():
    """Rebuild the contrast from the public source. Never use test or pilot data."""
    capture = {}
    panel, source = ar.load(capture=capture)
    file = RESULT.read_bytes()
    data = json.loads(file)
    folds = ar.split()
    methods, held = ar.scores(panel)
    primary = ar.path_summary(methods,held,folds)
    require(source == data['source'] and primary == data['staged'] and data['folds'] == folds,
            'Fixed reference inputs or winners changed')
    validation = data['human_validation']
    _,human,_,_,_ = capture['frame']
    coeff = Counter()
    for i, model in enumerate(ar.MODELS):
        for f,tasks in enumerate(folds):
            for j,(_,_,c) in enumerate(ar.TRIPLES):
                for kind, sign in [('review',1),('rerun',-1)]:
                    gate = ar.CANDIDATES[primary['selections'][kind][f][i][j]]
                    for t in tasks:
                        coeff[f'TB-airline-{t}-{gate}-R{c+1}@{model}'] += sign
    known = sum(coeff[k]*v for k,v in human.items())
    unknown = {k:v for k,v in sorted(coeff.items()) if v and k not in human}
    lo = known + sum(min(v,0) for v in unknown.values())
    hi = known + sum(max(v,0) for v in unknown.values())
    require([lo,hi]==validation['pooled']['bounds']['range_numerators']==[-390,386]
            and known==-10 and Counter(map(abs,unknown.values()))=={1:480,2:148}, 'Contrast changed')
    followup = validation['followup']
    require(followup['offset']==lo and followup['denominator']==600, 'Followup input')
    return unknown,followup,digest(file.replace(b'\r\n',b'\n'))


def population(weights, scheme):
    twins = [k for k,v in weights.items() if abs(v)==2]
    items = [k for k,v in weights.items() if abs(v)==1]
    require(len(twins)+len(items)==len(weights), 'Unsupported coefficient')
    if scheme == 'census_first':
        return twins,items
    require(scheme == 'positions', 'Unknown design')
    return [],items + twins + twins


def validate(manifest, info):
    weights, plan, version = info
    scheme, width = manifest['scheme'],manifest['width']
    fixed, positions = population(weights,scheme)
    rule = plan[scheme]['targets'][width]
    draws = manifest['positions']
    require(manifest['release']==ar.CHECK and manifest['analysis']==version and
            plan[scheme]['population']==len(positions), 'Mismatched archive or analysis')
    require(isinstance(draws,list) and len(draws)==rule['draw'] and
            all(type(i) is int and 0<=i<len(positions) for i in draws) and len(set(draws))==len(draws),
            'Wrong size, invalid or duplicate positions')
    selected = [positions[i] for i in draws]
    ids = manifest['records']
    require(isinstance(ids,dict) and list(ids)==[f'A{i+1:04}' for i in range(len(ids))]
            and len(set(ids.values()))==len(ids) and set(ids.values())==set(fixed+selected),
            'Records do not correspond to the selected positions')
    return fixed,selected,len(positions)


def blank(path, ids):
    with path.open('x',encoding='utf8',newline='') as f:
        w = csv.writer(f,lineterminator='\n')
        w.writerow(['case','A1'])
        w.writerows([key,''] for key in ids)


def draw(folder, info, scheme, width, generator):
    weights, plan, version = info
    fixed, positions = population(weights,scheme)
    n = plan[scheme]['targets'][width]['draw']
    indices = sorted(generator.sample(range(len(positions)),n))
    unique = sorted(set(fixed+[positions[i] for i in indices]))
    generator.shuffle(unique)
    ids = {f'A{i+1:04}':name for i,name in enumerate(unique)}
    manifest = dict(release=ar.CHECK,analysis=version,scheme=scheme,width=width,
                    positions=indices,records=ids)
    validate(manifest, info)
    folder.mkdir(parents=True,exist_ok=False)
    payload = (json.dumps(manifest,indent=2)+'\n').encode()
    with (folder/'coordinator.json').open('xb') as stream:
        stream.write(payload)
    for name in ('one','two'):
        blank(folder/(name+'.csv'),ids)
    return dict(status='unscored',receipt=digest(payload),unique=len(ids),random_positions=n,
                required_census=len(fixed),notice=NOTICE)


def receipt(folder, info, expected):
    raw = (folder/'coordinator.json').read_bytes()
    require(digest(raw)==expected, 'Receipt does not match the pre-label commitment')
    value = json.loads(raw)
    validate(value,info)
    return value


def sheet(path, expected):
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        reader = csv.reader(f,strict=True)
        require(next(reader,None)==['case','A1'],'Use the original CSV headers')
        result = {}
        for row in reader:
            require(len(row)==2 and row[0] in expected and row[0] not in result
                    and row[1] in ('yes','no','na'), 'Missing, invalid, unexpected or duplicate entry')
            result[row[0]] = row[1]
    require(set(result)==set(expected),'Missing case')
    return result

def adjudicate(folder, ids, prepare=False):
    files = [folder/(n+'.csv') for n in ('one','two')]
    one,two = [sheet(file,ids) for file in files]
    conflict = [k for k in ids if one[k]!=two[k] or one[k]=='na']
    hashes = [digest(path.read_bytes()) for path in files]
    form = folder/'third.csv'
    lock = folder/'first-pass.json'
    if prepare:
        require(not form.exists() and not lock.exists(),'First pass already locked')
        with lock.open('x',encoding='utf8') as stream:
            json.dump(hashes,stream)
        blank(form,conflict)
        return dict(disputed_or_na=len(conflict), first_pass_digests=hashes)
    require(json.loads(lock.read_bytes())==hashes,'First-pass sheets changed after arbitration request')
    final = {**one, **sheet(form,conflict)}
    return {ids[k]:int(v=='yes') for k,v in final.items() if v!='na'},len(conflict),hashes+[digest(form.read_bytes())]


def score(info, manifest, labels):
    weights, plan, _ = info
    fixed,selected,N = validate(manifest,info)
    keys = set(manifest['records'].values())
    require(keys >= labels.keys() and all(type(y) is int and y in (0,1) for y in labels.values()),
            'Labels must be binary and refer to sampled records only')
    votes = {k:y if weights[k]>0 else 1-y for k,y in labels.items()}
    lower = plan['offset'] + sum(abs(weights[k])*y for k,y in votes.items())
    upper = lower + sum(abs(v) for k,v in weights.items() if k not in votes)
    den = plan['denominator']
    def points(a,b):
        return [round(100*x/den,8) for x in [a,b]]
    result = dict(scheme=manifest['scheme'],width_pp=manifest['width'],assigned=len(keys),
                  adjudicated=len(labels),unavailable=len(keys)-len(labels),
                  possible_numerators=[lower,upper],denominator=den,possible_pp=points(lower,upper),
                  interval95_pp=None)
    if keys!=labels.keys():
        return dict(result,status='incomplete_no_design_interval')
    x = sum(votes[key] for key in selected)
    offset = plan['offset']+sum(abs(weights[k])*votes[k] for k in fixed)
    L,U = limits(N,len(selected),pascal(N))[x]
    require(100*(U-L)<=int(manifest['width'])*den, 'Draw precision mismatch')
    result.update(status='complete_fixed_sample', transformed_successes=x,positions_drawn=len(selected),
                  interval95_numerators=[offset+L,offset+U],interval95_pp=points(offset+L,offset+U),
                  note='Conditional on a single uniform draw, valid external records and fixed adjudications.')
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='mode',required=True)
    commands.add_parser('audit')
    for mode in ('draw','arbitrate','score'):
        parser = commands.add_parser(mode)
        parser.add_argument('name',help='New batch name under analysis/out/airline-a1')
        if mode=='draw':
            parser.add_argument('--scheme',required=True,choices=['positions','census_first'])
            parser.add_argument('--width',required=True,choices=['0','1','5','10'])
        else:
            parser.add_argument('--receipt',required=True,help='Pre-label SHA-256 printed by draw')
    args = cli.parse_args()
    info = inputs()
    if args.mode=='audit':
        answer = dict(status='no_draw',unlabeled_active=len(info[0]),analysis=info[2],notice=NOTICE)
    else:
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',args.name),'Invalid batch name')
        folder = FOLDER/args.name
        require(folder.resolve().parent==FOLDER.resolve(),'Batch directory escaped root')
        if args.mode=='draw':
            answer = draw(folder,info,args.scheme,args.width,random.SystemRandom())
        else:
            saved = receipt(folder,info,args.receipt)
            if args.mode=='arbitrate':
                answer = adjudicate(folder,saved['records'],prepare=True)
            else:
                ys,count,hashes = adjudicate(folder,saved['records'])
                answer = dict(score(info,saved,ys),disputed_or_na=count,sheet_digests=hashes)
            answer['receipt'] = args.receipt
    print(json.dumps(answer,indent=2))


if __name__=='__main__':
    main()
