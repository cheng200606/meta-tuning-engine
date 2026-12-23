"""Fresh R3 paired design. Generate partial sketches without observing any model."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from random import Random

if __package__:
    from . import tasks, independent
else:
    import tasks
    import independent

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/"docs/next/paired-tasks.json"
SEED = 20261223
VERSION = "r3.0"
SIZES = dict(smoke=1, cal=16, comparison=96, evaluation=24)
CONDITIONS = {
    "smoke": [("plain", 0), ("sketch", 0), ("sketch", 1)],
    "cal": [("sketch", 0), ("sketch", 1)],
    "comparison": [("plain", 0), ("sketch", 0), ("sketch", 1)],
    "evaluation": [("plain", 0), ("sketch", 0)],
}
LEAD = "另有一份未完成的计划草案。问号表示要推断的非负整数。可以补全草案，也可另拟合法方案。请交付完整动作数组。草案为"


def domains(family, spec, action):
    if family == "dispatch":
        return [(1, len(spec["capacity"]))]
    if family == "calendar":
        return [(1, max(max(j[3]) for j in spec["jobs"])+1), (2, spec["jobs"][action[0]][2]+1)]
    return [(0, 3), (1, 3)]


def sketch_for(family, spec, solution, hard, rng):
    """Mask one or two genuinely constrained arguments on distinct actions."""
    task = dict(family=family, spec=spec)
    choices = []
    for i, act in enumerate(solution):
        candidates = []
        for j, size in domains(family, spec, act):
            other = deepcopy(solution)
            for x in range(size):
                other[i][j] = x
                if not independent.check(task, tasks.compact(other)):
                    candidates.append((i, j, size))
                    break
        if candidates:
            choices.append(candidates)
    if len(choices) < 1+hard:
        return None
    hidden = sorted(rng.choice(c) for c in rng.sample(choices, 1+hard))
    sketch = deepcopy(solution)
    for i, j, _ in hidden:
        sketch[i][j] = "?"
    accepted = 0
    all_ways = 0
    for values in product(*(range(size) for _, _, size in hidden)):
        guess = deepcopy(sketch)
        for (i, j, _), x in zip(hidden, values, strict=True):
            guess[i][j] = x
        accepted += independent.check(task, tasks.compact(guess))
        all_ways += 1
    if not 0 < accepted < all_ways:
        raise AssertionError("Sketch is impossible or vacuous")
    return dict(sketch=sketch, positions=hidden, valid_fills=accepted, possible_fills=all_ways)


def manifest():
    r2 = json.loads((ROOT/"docs/next/tasks.json").read_bytes())
    seen = {t["instruction"] for t in r2["tasks"]}
    out = []
    for part, count in SIZES.items():
        for block in range(count):
            for stage in range(2):
                cell = []
                for family, gen in zip(tasks.FAMILIES, (tasks.dispatch, tasks.calendar, tasks.stacks), strict=True):
                    for hard in (0, 1):
                        tid = f"r3-{part}-{block:02}-{stage}-{family}-{hard}"
                        rng = Random(f"{VERSION}|{SEED}|{tid}")
                        masks = Random(f"mask|{VERSION}|{SEED}|{tid}")
                        for draw in range(1, 1001):
                            spec, witness = gen(rng, hard)
                            instruction = tasks.prompt(family, spec) + tasks.SUFFIX
                            if instruction in seen:
                                continue
                            info = sketch_for(family, spec, witness, hard, masks)
                            if info is not None:
                                break
                        else:
                            raise ValueError("No fresh constrained task")
                        seen.add(instruction)
                        cell.append(dict(id=tid, split=part, block=block, stage=stage, family=family,
                                         harder=hard, spec=spec, instruction=instruction, witness=witness,
                                         draw=draw, **info))
                Random(f"order|{SEED}|{part}|{block}|{stage}").shuffle(cell)
                out.extend(cell)
    return dict(version=VERSION, seed=SEED, models=tasks.MODELS, judge=tasks.JUDGE, styles=tasks.CANDIDATES,
                prefix=tasks.PREFIX, rubric=tasks.RUBRIC, sketch_lead=LEAD,
                conditions={s: [list(row) for row in pairs] for s, pairs in CONDITIONS.items()}, tasks=out)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true", help="Create a new file exclusively")
    args = parser.parse_args()
    design = manifest()
    raw = tasks.compact(design)
    if args.create:
        with SOURCE.open("x", encoding="utf8", newline="\n") as target:
            target.write(raw+"\n")
    if raw != SOURCE.read_text(encoding="utf8").strip():
        raise ValueError("Frozen R3 task file differs")
    print(len(design["tasks"]), tasks.digest(design))
