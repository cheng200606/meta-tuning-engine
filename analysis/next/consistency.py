"""Zero-error top-k from binary cells with untrusted cell predictions.

Costs count individual reads, initially no true entries are visible. Every
candidate has the same number of cells. Columns have fixed increasing tie
priority. The allocation and all queries can be run using predictions and a
one-cell callback. Never pass the reference scores to the planner.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from typing import Callable, NamedTuple

Matrix = tuple[tuple[int,...],...]


def dimensions(c: int, n: int, k: int):
    if not all(type(x) is int for x in (c,n,k)) or not 0 < k < c or n < 1:
        raise ValueError("Expected positive n and 0 < k < C")
    return min(k,c-k),max(k,c-k)


def rational(alpha):
    if type(alpha) not in (F,int) or alpha < 1:
        raise ValueError("Pass alpha >= 1 as an integer or an exact Fraction")
    return F(alpha)


def steps(c: int,n: int,k: int):
    """No-prediction optimum and affine denominators L_t, t < n."""
    m,q = dimensions(c,n,k)
    return F(c*n,m*n+q-m), tuple(m*t+q*(n-t) for t in range(n))


def frontier(c: int,n: int,k: int,alpha=1):
    alpha = rational(alpha)
    d,levels = steps(c,n,k)
    m = min(k,c-k)
    return max([d]+[F(size+m,m*n) for size in levels if (alpha-1)*size<1])


def threshold(c: int,n: int,k: int):
    """Smallest alpha permitting the optimum no-advice worst-case guarantee."""
    d,levels = steps(c,n,k)
    m = min(k,c-k)
    relevant = [size for size in levels if size+m > m*n*d]
    return 1+F(1,min(relevant)) if relevant else F(1)


def staircase(c: int,n: int,k: int):
    d,levels = steps(c,n,k)
    result = [(F(1),frontier(c,n,k))]
    for alpha in sorted({1+F(1,size) for size in levels}):
        beta = frontier(c,n,k,alpha)
        if beta!=result[-1][1]:
            result.append((alpha,beta))
    if result[-1]!=(threshold(c,n,k),d):
        raise AssertionError("Unmatched threshold")
    return result


def validate(matrix: Matrix,k: int):
    if not matrix:
        raise ValueError("Empty matrix")
    c,n = len(matrix),len(matrix[0])
    dimensions(c,n,k)
    if any(len(col)!=n or any(type(x) not in (int,bool) or x not in (0,1) for x in col)
           for col in matrix):
        raise ValueError("Require a rectangular binary matrix")
    return c,n


def top(scores,k):
    return tuple(sorted(sorted(range(len(scores)),key=lambda i:(-scores[i],i))[:k]))


@dataclass(frozen=True)
class Allocation:
    winners: tuple[int,...]
    min_positive: int
    pivot: int
    quota: tuple[int,...]

    @property
    def size(self):
        return sum(self.quota)


def allocations(forecast: Matrix,k: int) -> tuple[Allocation,...]:
    """All minimum allocations of supportive cells. Includes quotas of zero."""
    c,n = validate(forecast,k)
    sums = tuple(map(sum,forecast))
    winners = top(sums,k)
    available = [x if i in winners else n-x for i,x in enumerate(sums)]
    plans = []
    for z in range(n+1):
        for w in winners:
            quota = tuple(z+(i>w) if i in winners else n-z+(i<w) for i in range(c))
            if all(q<=a for q,a in zip(quota,available,strict=True)):
                plans.append(Allocation(winners,z,w,quota))
    size = min(p.size for p in plans)
    return tuple(p for p in plans if p.size==size)


class Read(NamedTuple):
    column: int
    task: int
    predicted: int
    value: int
    phase: str


@dataclass(frozen=True)
class Result:
    kept: tuple[int,...]
    reads: tuple[Read,...]
    prediction_opt: int


def verify(forecast: Matrix,k: int,read: Callable[[int,int],int],alpha=1,*,allocation=0):
    """Read the physical truth one entry at a time. Return at the first stable prefix.

    alpha=1 uses a shortest predicted certificate. alpha=2 always permits a
    single guard when available. Choosing any exact alpha >= 1 attains the
    deterministic minimax frontier. 'allocation' breaks ties among optima.
    """
    c,n = validate(forecast,k)
    alpha = rational(alpha)
    if k>c-k:
        reverse = tuple(tuple(1-x for x in col) for col in reversed(forecast))
        def complement(i,t):
            y = read(c-i-1,t)
            if type(y) not in (int,bool) or y not in (0,1):
                raise ValueError("Nonbinary observation")
            return 1-y
        other = verify(reverse,c-k,complement,alpha,allocation=allocation)
        kept = tuple(i for i in range(c) if c-i-1 not in other.kept)
        log = tuple(Read(c-e.column-1,e.task,1-e.predicted,1-e.value,e.phase) for e in other.reads)
        return Result(kept,log,other.prediction_opt)

    plan = allocations(forecast,k)[allocation]
    winners = plan.winners
    low, high = [0]*c, [n]*c
    seen, log = set(), []
    completed = None

    def ask(i,t,phase):
        nonlocal completed
        if (i,t) in seen or completed is not None:
            raise AssertionError("Query duplicated or after a certificate")
        y = read(i,t)
        if type(y) not in (int,bool) or y not in (0,1):
            raise ValueError("Nonbinary observation")
        seen.add((i,t))
        log.append(Read(i,t,int(forecast[i][t]),int(y),phase))
        low[i] += y
        high[i] -= 1-y
        group = top(low,k)
        # The weakest selected lower bound must outrank every outside upper bound.
        if min((low[j],-j) for j in group)>max((high[j],-j) for j in range(c) if j not in group):
            completed = Result(group,tuple(log),plan.size)
        return y

    def scan():
        for i in range(c):
            if high[i]<n:
                continue
            for t in range(n):
                if (i,t) not in seen:
                    y = ask(i,t,"scan")
                    if completed:
                        return completed
                    if not y:
                        break
        for i in range(c):
            for t in range(n):
                if (i,t) not in seen:
                    ask(i,t,"finish")
                    if completed:
                        return completed
        raise AssertionError("Full matrix still undecided")

    def rescue(required):
        for i in winners:
            for t in range(n):
                if low[i]>=required:
                    break
                if (i,t) not in seen:
                    y = ask(i,t,"rescue")
                    if completed:
                        return completed
                    if not y:
                        return scan()
        return scan()

    zeros = [tuple(t for t,x in enumerate(col) if not x) for col in forecast]
    guard = None
    if plan.min_positive<n and (alpha-1)*plan.size>=1:
        guard = next((i for i in winners if zeros[i]),None)
    # The guard must be inserted in priority order in the FIRST layer.
    for s in range(n):
        for i in range(c):
            if i not in winners and plan.quota[i]>s:
                phase = "layer"
            elif i==guard and s==0:
                phase = "guard"
            else:
                continue
            y = ask(i,zeros[i][s],phase)
            if completed:
                return completed
            if y:
                return scan() if s==0 else rescue(n-s+(i<max(winners)))
    for i in winners:
        for t,p in enumerate(forecast[i]):
            if low[i]>=plan.quota[i]:
                break
            if p:
                y = ask(i,t,"support")
                if completed:
                    return completed
                if not y:
                    return scan()
    raise AssertionError("Exhausted a consistent plan without certifying")
