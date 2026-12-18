"""Prepare a balanced, development-only design. This module cannot start an evaluation."""
from ast import Assign, Name, literal_eval, parse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
SPLIT = HERE.parent / 'configs/retail-calibration-split.json'
SALT = 'retail-dev-order-20261218-v1'
REPLICATES = ('r1', 'r2', 'r3', 'r4')
# Williams design for six configurations. Adjacent differences are 1,4,3,2,5 modulo six.
OFFSETS = (0, 1, 5, 2, 4, 3)


def checksum(data):
    return sha256(data).hexdigest()


def canonical(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def ordered(values, *group):
    return sorted(values, key=lambda v: checksum(canonical([SALT, *group, v])))


def constants(filename, name):
    # Read the candidates without importing a provider, simulator or runtime.
    tree = parse((HERE / filename).read_text(encoding='utf8'))
    assignments = [node.value for node in tree.body if isinstance(node, Assign)
                   and any(isinstance(t, Name) and t.id == name for t in node.targets)]
    if len(assignments) != 1:
        raise ValueError(f'Expected one definition of {name}')
    return literal_eval(assignments[0])


def partition(tasks):
    groups = defaultdict(list)
    for task in tasks:
        groups[task['stratum']].append(task['task_id'])
    singles = ordered([key for key in groups if len(groups[key]) == 1], 'singletons')
    if Counter(map(len, groups.values())) != {1: 4, 2: 4}:
        raise ValueError('Unexpected development strata')
    halves = [[], []]
    for key, ids in sorted(groups.items()):
        if len(ids) == 2:
            for j, task in enumerate(ordered(ids, key)):
                halves[j].append(task)
        else:
            halves[singles.index(key) % 2].extend(ids)
    return [ordered(half, 'selection', i) for i, half in enumerate(halves)]


def build(split):
    tasks = split['development']
    ids = [t['task_id'] for t in tasks]
    held = split['held_out']
    for key in ('task_id', 'family'):
        members = {t[key] for t in tasks}
        if len(members) != 12 or members.intersection(t[key] for t in held):
            raise ValueError(f'Invalid or leaking development {key}')
    prompts = constants('retail_agent.py', 'PROMPT_STYLES')
    limits = constants('retail_agent.py', 'TOOL_LIMITS')
    models = constants('run-retail-deepseek-calibration.py', 'MODELS')
    configs = [f'{style}-p{cap}' for style, cap in product(prompts, limits)]
    if len(set(configs)) != 6 or len(set(models.values())) != 2:
        raise ValueError('Revisit the design when the candidates change')
    bases = sorted(models)
    rotation = ordered(ids, 'base-order')
    starts = {task: set() for task in ids}
    for pair in (0, 2):
        for i, task in enumerate(ordered(rotation, 'base-pair', pair)):
            starts[task].add(pair + i % 2)
    blocks, slots = [], []
    for wave, rep in enumerate(REPLICATES):
        first_group = ordered([t for t in ids if wave in starts[t]], rep, 'first')
        second_group = ordered([t for t in ids if wave not in starts[t]], rep, 'second')
        paired = [t for duo in zip(first_group, second_group, strict=True) for t in duo]
        for batch in range(2):
            mapping = ordered(configs, rep, batch, 'permutation')
            shifts = ordered(range(6), rep, batch, 'shifts')
            for idx, shift in enumerate(shifts):
                task = paired[batch * 6 + idx]
                sequence = [mapping[(shift + x) % 6] for x in OFFSETS]
                base_order = bases if wave in starts[task] else bases[::-1]
                blocks.append(dict(window=len(blocks)+1, task_id=task, replicate_id=rep,
                                   base_order=base_order, configuration_order=sequence))
                for config, base in product(sequence, base_order):
                    slots.append([task, rep, config, base])
    if len(slots) != 576 or len(set(map(tuple, slots))) != len(slots):
        raise ValueError('Duplicate or missing coordinates')
    return dict(status='planned_only', live_execution=False, salt=SALT,
                upstream=split['tau2_commit'], tasks_sha256=split['tasks_sha256'],
                development_sha256=checksum(canonical(tasks)),
                candidate_source_sha256=checksum((HERE/'retail_agent.py').read_bytes().replace(b'\r\n',b'\n')),
                models=models, configurations=configs,
                replicates=list(REPLICATES), planned_trajectories=len(slots), observed_trajectories=0,
                selection_task_halves=partition(tasks),
                order='window then configuration_order then base_order',
                order_sha256=checksum(canonical(slots)), windows=blocks)


if __name__ == '__main__':
    print(json.dumps(build(json.loads(SPLIT.read_bytes())), indent=2))
