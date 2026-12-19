"""Second R2 scorer. The task supplies a trusted family and spec, never a target plan."""
import json
import re


_ALPHABET = re.compile(r"[0-9,\[\] \t\r\n]*")


def _dispatch(spec, plan):
    # Test the assignment relation directly, independent of action order.
    orders = spec["orders"]
    capacity = spec["capacity"]
    if sorted(order for order, _ in plan) != list(range(len(orders))):
        return False
    if any(truck >= len(capacity) or truck not in orders[order][1] for order, truck in plan):
        return False
    return all(sum(orders[o][0] for o, t in plan if truck == t) <= bound
               for truck, bound in enumerate(capacity))


def _calendar(spec, plan):
    # A job consumes one resource at each integer slot in its half-open interval.
    jobs = spec["jobs"]
    entries = sorted(plan)
    if [j for j, _, _ in entries] != list(range(len(jobs))):
        return False
    ends = [start + jobs[j][0] for j, _, start in entries]
    for j, machine, start in entries:
        _, release, deadline, allowed, parents = jobs[j]
        if machine not in allowed or start < release or ends[j] > deadline:
            return False
        if any(ends[k] > start for k in parents):
            return False
    occupied = {(machine, t) for j, machine, start in entries for t in range(start, ends[j])}
    return len(occupied) == sum(job[0] for job in jobs)


def _stacks(spec, plan):
    # Moving the rightmost item is a partial bijection. Walk backwards from the
    # required destination. Every inverse must exist and recover the input.
    if len(plan) > spec["limit"]:
        return False
    state = [tuple(row) for row in spec["to"]]
    for src, dst in reversed(plan):
        if src == dst or max(src, dst) >= len(state) or not state[dst]:
            return False
        state[src] += state[dst][-1:]
        state[dst] = state[dst][:-1]
    return state == [tuple(row) for row in spec["from"]]


_RULES = {"dispatch": (2, _dispatch), "calendar": (3, _calendar), "stacks": (2, _stacks)}


def check(task: dict, text: str) -> bool:
    """Return a verdict for a submitted plan. Invalid task metadata is an error."""
    arity, predicate = _RULES[task["family"]]
    if not isinstance(text, str) or _ALPHABET.fullmatch(text) is None:
        return False
    try:
        plan = json.loads(text)
    except (ValueError, RecursionError):
        return False
    if not isinstance(plan, list) or any(
        not isinstance(row, list) or len(row) != arity or any(type(x) is not int for x in row)
        for row in plan
    ):
        return False
    return predicate(task["spec"], plan)
