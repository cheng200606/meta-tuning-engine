"""Allow residual-guided certificate replanning once the full-table cap is harmless.

This is a supplementary decision rule. It never replaces a registered method.
All observations are obtained through the callback. The condition uses only
observed failures in the priority order (or the complemented order).
"""
from __future__ import annotations

from typing import NamedTuple

if __package__:
    from . import consistency as c, screen
else:
    import consistency as c
    import screen


class Run(NamedTuple):
    decision: screen.Outcome
    switch_after: int | None


def lower_bound(candidates,n,k,ruled_out):
    """Minimum possible certificate size, bounded below given the current transcript."""
    m,q = c.dimensions(candidates,n,k)
    if any(i not in range(candidates) for i in ruled_out):
        raise ValueError("Unknown column")
    floor = m*n+q-m
    count = 0
    priority = range(candidates) if k==m else reversed(range(candidates))
    for h,i in enumerate(priority,1):
        if i not in ruled_out:
            count += 1
            if count==m:
                return min(floor,m*n+h-m)
    return floor


class _Switch(Exception):
    """Internal signal, raised before the next read, never sent to a real oracle."""


def play(prior,k,read,alpha=1,*,release=True):
    if any(not 0<=x<=1 for col in prior for x in col):
        raise ValueError("Invalid probability")
    prediction = tuple(tuple(int(x>=.5) for x in col) for col in prior)
    C,n = c.validate(prediction,k)
    beta = c.frontier(C,n,k,alpha)
    seen, ruled = set(),set()
    values = [list(col) for col in prediction]
    record = []
    mismatch = False

    def charged(i,t):
        nonlocal mismatch
        if (i,t) in seen:
            raise AssertionError("Repeated query")
        y = read(i,t)
        if type(y) not in (bool,int) or y not in (0,1):
            raise ValueError("Non-binary reply")
        seen.add((i,t))
        if y==int(k>C-k):
            ruled.add(i)
        previous = prediction[i][t]
        mismatch = mismatch or y!=previous
        values[i][t] = int(y)
        record.append((i,t,previous,int(y)))
        return int(y)

    def prefix(i,t):
        if release and beta*lower_bound(C,n,k,ruled)>=C*n:
            raise _Switch
        return charged(i,t)

    try:
        terminal = c.verify(prediction,k,prefix,alpha)
    except _Switch:
        switch_after = len(record)
    else:
        result = screen.outcome(values,k,record)
        if result.kept!=terminal.kept or len(result.reads)!=len(terminal.reads):
            raise AssertionError("Prefix strategy disagrees")
        return Run(result,None)

    while True:
        low,left,high = screen.bounds(values,seen)
        kept = screen.certified_set(low,high,k)
        if kept is not None:
            out = screen.outcome(values,k,record)
            if kept!=out.kept:
                raise AssertionError("Unstable certificate")
            return Run(out,switch_after)
        # Accurate binary predictions must remain feasible until contradicted.
        probabilities = screen.forecasts(values,seen,prior,mismatch)
        i,t = screen.replan(low,left,k,probabilities,seen)
        charged(i,t)


def sequential(prediction,k,read):
    """Priority scan to first failure, followed by remaining cells in fixed order."""
    C,n = c.validate(prediction,k)
    values = [list(col) for col in prediction]
    seen,log = set(),[]
    priority = tuple(range(C) if k<=C-k else reversed(range(C)))
    for finish in (False,True):
        for i in priority:
            for t in range(n):
                if (i,t) in seen:
                    continue
                screen.read_once(values,log,(i,t),read)
                seen.add((i,t))
                low,_,high = screen.bounds(values,seen)
                if screen.certified_set(low,high,k) is not None:
                    return screen.outcome(values,k,log)
                if not finish and values[i][t]==int(k>C-k):
                    break
    raise AssertionError("Could not certify full scan")
