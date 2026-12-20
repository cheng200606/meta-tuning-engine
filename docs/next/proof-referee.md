# 多轮配置核验理论的独立复核

2026-12-19 UTC。按 [英文稿](../paper/en/main.tex)第 3、4 节与附录 A、B、H、I 和[中文稿](../paper/manuscript.md)相应陈述独立推导。复核依据为提交 288a5fb 对应的稿件。小规模检查仅使用文末独立 Python 程序，未导入项目原实现或读取实验结果。这里的独立性指推导方法和计算实现独立。同一项目内的 AI 复核仍需外部同行核查。

## 1　结论摘要

| 陈述 | 正确性判断 | 投稿前需要说明的条件 |
|---|---|---|
| 命题 1，最不利补全 | 成立 | 分数单调，未决变量可独立赋值，平局采用固定严格全序。只核定集合 |
| 命题 2，最少证据 | 成立 | 成功数直接排序，固定基准与分母，一读一格，单位代价相等 |
| 命题 3，预测完全准确时最优 | 成立 | 每步选择属于某份当前最小证书的预测支持项，读后重新规划 |
| 命题 4，确定性最坏比 | 原上下界成立，可以加强为有限规模精确 minimax | 无外部提示，或对任意提示共同取最坏值。不能把最优策略的上界写成每个策略均达到 |
| 定理 4A，准确总分条件下的随机最坏比 | 成立 | 提示可错也必须始终正确，代价只在正确提示上度量，输入在随机数之前固定 |
| 共享开题费、同一评审标签、均匀随机基线 | 所核对的公式成立 | 固定单轮决策与指定付费单位。共用未知变量必须单独论证 |

最值得补入正文的是下节的确定性精确式。它将原来只在极限上相合的界收紧到每个整数规模。对于六选一、每列十二格，原稿下界与上界分别是 71/17 和 6，确定性最优最坏比实际为 72/16，即 4.5。正确总分提示下的零错误随机最优最坏比为 533/192。后二者的比较同时涉及信息条件和随机化。只有在相同提示条件下才能把差距归因于随机化。

## 2　确定性最坏比的精确式

令 C≥2，1≤k<C，n≥1，每列有 n 个可独立改变的二元标签，所有格初始未知、每次单独查询、代价相同。固定优先级的前 k 名由成功数决定。令 OPT(X) 为表 X 上能够核定名单的最少格数，T 为某个策略的查询数，m=min(k,C−k)。对始终正确的确定性策略有

$$
\min_A\max_X \frac{T_A(X)}{\operatorname{OPT}(X)}
= \frac{Cn}{mn+C-2m}.
$$

只需证明 k≤C/2。否则互补所有位且反转优先级，取前 C−k 个，再对所得集合取补。该变换不改变读取数或最少证据数。

### 2.1　上界只需按优先级扫描

按优先级顺次读列。已遇到 k 个满分列即可停止，否则至多查完整表。任何时候命题 1 提前核定也可停止。

任取一个最小证书，令 a 为其所有入选列中最少的已读成功数。如果 a≤n−1，则每个未入选列至少需要 n−a 个已读失败。否则该列能够严格超越这名入选者。因而

$$
\operatorname{OPT}\ge ka+(C-k)(n-a)\ge k(n-1)+(C-k).
$$

此时即使读完所有格，上界也成立。如果 a=n，所有入选列都是满分列。设第 k 个满分列之前另有 r 个未入选列，0≤r≤C−k。它们各自必须至少被读出一个失败，否则能凭优先级入选。顺查策略至多读 n(k+r) 格，而 OPT≥kn+r。因此代价比满足

$$
\frac{n(k+r)}{kn+r}
\le\frac{Cn}{kn+C-k}
\le\frac{Cn}{kn+C-2k}.
$$

第一步使用左边随 r 不减。这个上界属于所构造的策略。若故意先读所有低优先级列，亦可产生更高代价。

### 2.2　下界中的固定表

当 n≥2，令 A 是优先级最高的 k 列，B 是其余列。对任一固定确定性策略，在 A 中每列第一次被查询时返回 0，其后返回 1。在 B 中每列最后一次被查询时返回 0，其余返回 1。各列最终总分相同，均为 n−1。即使策略试图提前结束，也可按同样规则补全其未读格。确定性保证能在运行前用这一轨迹构造固定输入。

A 的每个 1 都必须被读取。少读一个，把它变为 0 就能改变名单。B 的每个 0 同样必须被读取。这些标签合在一起已足够，所以 OPT=k(n−1)+(C−k)。由于 A 中最后一个 1 和 B 中唯一的 0 都在各列最后一次查询时出现，T=Cn。上下界相等。

当 n=1，上述构造不保证 A 的末位有必读的 1。另取 A、B 分组，名单恰为 A 当且仅当 A 全为 1 或 B 全为 0。把两组中使该条件分别成立的回答称为支持值。前期各组都答支持值。第一组即将被读完时，令该组最后一格取反值，另一组始终答支持值。首组读完以前，两组各有至少一格未读，名单还可能是 A 或非 A。首组读完后，第二组每一剩余格都必须读取。故 T=C，而第二组全部标签构成大小至多 C−k 的证书。结合上界得 C/(C−k)。

### 2.3　提示与度量

- 若任意提示均纳入最坏输入，可以固定一个无信息的提示重复下界构造。
- 若要求对任意提示始终正确，而代价只在总分提示准确的实例上计算，n≥2 的确定性精确式仍成立。下界取固定提示向量 (n−1,…,n−1)，恰好和构造出的表相符。不能用该提示排除改变一个未查格的补全，因为算法在提示出错时也必须正确。
- 在后一种度量下，n=1 的正确总分提示已经逐格给出标签，命题 3 使最坏比为 1。若直接把总分当作可信输入，则无需核验即可排序，已经改变了问题。

## 3　命题 1 至 3 的独立重推

**最不利补全。** 写 i 的可行分数区间为 [Lᵢ,Uᵢ]，优先级序号越小越好。固定集合 K 在所有补全下成立，相当于所有 i∈K、j∉K 均有 (Lᵢ,−i)>(Uⱼ,−j)，其中比较采用字典序。若有一对违反，独立可赋值保证其两个极端同时可取。若所有对满足，其他补全只能改善这些相对次序。这也证明用一个同时取极端的表就够了。即使某些未知位权重为零，结论仍然成立。

两列共享同一未知位、分数都等于该位时，优先者始终获胜。若错误地允许它们分别取 0 和 1，就会误报尚不可核定。这个反例说明统计上相关与逻辑上共享标签须区分。前者不自动破坏结论，后者需要重新指定可行补全集。多轮归纳要求下一轮依赖已认证的集合和固定排程。若根据上一轮分差决定下一轮的投入，同一集合并不能保证后续行为一致。

**最少证据。** 对固定真实表和真实晋级集合 W，令 xᵢ 为入选列已读的新成功数或未入选列已读的新失败数，bᵢ 是该列可供读取的此类证据总数。任一证书必须满足

$$
 x_i+x_j\ge f_j+u_j-f_i+\mathbf1\{i>j\},
 \qquad i\in W,\ j\notin W,\quad 0\le x_i\le b_i,\quad x_i\in\mathbb Z.
$$

fᵢ 和 uᵢ 是初始已知成功与初始未知数。约束直接来自两列下界与上界的次序。读到反方向的结果不改善这些约束。最小化 Σxᵢ 即得独立形式的证书优化。对任意可行整数解，取入选列中最小的 (fᵢ+xᵢ,−i) 为 (z,−w)。入选列的最低 xᵢ 为 max(0,z+1[i>w]−fᵢ)，未入选列的最低 xⱼ 为 max(0,fⱼ+uⱼ−z+1[j<w])。令这些下界同时取等，w 的下界恰好为 z，所有跨界约束仍成立，故得到原稿命题 2。注意不能给所有平分一概额外加一票。

**重规划。** 设当前还需最少 v 格证据。在预测正确的条件下，只要查询位置包含在某个最少剩余证书中，查询后证书剩余长度至多 v−1。若小于 v−1，把刚才一票和更短证书合并即与 v 最小矛盾。任意具有正配额的列中任一预测支持格都能取代同列一个等价支持格，满足上述条件。完美预测时查到停止恰需初始 v 次。错误预测可能让每一步的证据目标更换，但每步仍会消耗一个未查格，完成时的正确性只来自命题 1。对中途耗尽预算的策略不提供正确性担保。

## 4　随机提示定理的独立上界

记 p=k，q=C−k，f(x)=x/(x+1)。将原式先除以 n+1，记相应最大值为

$$
 M=\max_{0\le t\le n,\ t\in\mathbb Z}
 \frac{p f(t)+q f(n-t)}{pt+q(n-t)}.
$$

准确总数给出预测支持数 bᵢ 和一份最小证书的配额 dᵢ，但不能缩小允许补全集。逐列均匀无放回读到 dᵢ 份支持项，同一列 bᵢ 份支持项在 n 个位置中均匀分布，bᵢ+1 个间隔的期望相同，故读到第 dᵢ 份平均需 (n+1)dᵢ/(bᵢ+1) 次，零配额不读取。全部配额完成前，支持总数小于最少证据数，不能提前核定。提示正确时总期望正好是这些期望之和，且至多 (n+1)Σ f(dᵢ)。若提示给出的配额无法满足或未核定，则须继续读到真实停止条件成立。

这里可不用连续插值。任取一对入选、未入选列的配额 x,y，令 s=x+y≥n。从 x 枚红筹码和 y 枚蓝筹码中均匀无放回抽 n 枚，记红筹码数为 T。由于 T≤x 且 n−T≤y，有

$$
 \mathbb E f(T)\ge\mathbb E[T]/(x+1)=\frac ns f(x),\qquad
 \mathbb E f(n-T)\ge\frac ns f(y).
$$

把 T 代入 M 的定义后取期望，消除 n/s 得 p f(x)+q f(y)≤M(px+qy)。对所有 pq 对入选和未入选列求平均，得到 Σ f(dᵢ)≤M Σdᵢ。因为 Σdᵢ=OPT，已得上界 (n+1)M。这一论证与原稿的分段线性凹性证明相互独立。

下界取各列恰有 t 个成功，逐列独立打乱。任何一个入选列的成功、任何一个落选列的失败，只改动它就可能颠倒一对排名，因此它们全部必读，且合在一起已经充分。一个可行的固定提示为每列的真分 t。改动一格后的提示可能不准确，算法仍不得在两张表上给出同一错误结论。给定固定提示，总输入表只有有限多个，取各输入零错误事件的交仍有概率一。即使跨列交替自适应查询，同一列的未读标签仍可视作预先均匀排列的一叠牌。含 b 个支持项的列读取最后一个的期望位置为 b(n+1)/(b+1)。对所有列求和，以共同的最少证据数归一化即得对应 t 的比率。分布平均给出至少一张在策略抽随机数之前就可固定的输入，其期望比不低于该平均。最大化 t 得到匹配下界。

严格领先的构造也成立。入选列成功数 n−d+1，未入选列成功数 n−d，未入选者平局优先。每个支持项仍然必读。取 d=⌊√n⌋ 时，两组的支持数均趋于无穷，d/n 趋零，故比率趋于 C/k。逐格提示先固定在任意具有正确总数的位置，各列至多 2d 个误差。这一极限并不能推出无提示的有限随机 minimax 值。

## 5　相关附录的边界

- 随机顺序的支持子序列和其位置相互独立，首达时间可先计支持项数再算对应位置期望。附录 A 按唯一最弱入选下界分组，枢轴计数必须取等，其他列取下界及以上，因而没有重复计数。若 B=0，真实表没有任何能改善分界的支持，名单必已稳定，期望按零计。
- 共用一条人工标签评判两个二元评审时，相同回答对相对得分抵消。若 D 次分歧中已经给 i 计入 x 次胜利，把所有尚未查明的分歧都给 j，最坏差为 2x−D。加上平局优先级即得附录 B 的条件。不需要让所有列对的最坏赋值同时实现。
- 单独开题费与按格计费可以分开计算，是因为一份已打开的任务内可任意选取标签。若一个操作同时改写多条标签，原配额加开题费的可行性证明不再适用。
- 单冠军、所有未查项初值均为通过、每次只查当前上界最高者的公式成立。若某落选列需再读到其最后一个必要失败才能降到最终边界，恰在该次读取前，冠军若还有未揭露失败则会优先领跑。故此时冠军已无未读失败。该落选列降到边界后又迫使冠军每个真实成功都被读到。若所有落选列原本均不需下降，冠军只需读到区分初始最高竞争者的成功配额。该论证不覆盖普通的双向标签修正。
- 两列无提示且等长时，互补第二列后的总和至少为 n 即第一列胜。支持阈值为 n 或 n+1。均匀顺序的最坏期望比为 (2n+1)/(n+1)，恰有 n 个 1 的均匀位置给出下界。

## 6　独立穷举与使用说明

采用 Python 3.11 标准库。两段代码均可单独保存运行，不加 -O，以保留断言。它们不依赖项目内的证书程序、历史标签或既有参数表。

**计算一。** 每列状态只保留已读成功数、已读失败数。任何没有提示的下一次查询，在该列任意未读位置的两种回答都可实现。固定列内重标号保持答案与最少证据不变，因此计数状态足以计算最优确定性决策树。终止状态的最坏比为已读数除以所有兼容真表中最小的 OPT。非终止状态对查询列取最小、对回答取最大。证明分母不依赖位置的方法是把一个位置证书按同列置换映至任意同总分的表。

另在每个总分向量上枚举全部最少配额，直接用一次取一票的递推计算均匀列内随机次序的期望。取最慢的最少配额算法后，其最坏比也等于准确提示下的理论最优最坏比。该计算验证的是构造的策略及下界数值，不是对所有随机决策树进行枚举。

| 候选数 | 每列格数 | 名额 | 确定性 minimax | 准确总分下的随机 minimax |
|---:|---:|---:|---:|---:|
| 2 | 1 | 1 | 2 | 1 |
| 2 | 12 | 1 | 2 | 13/7 |
| 3 | 3 | 1 | 9/4 | 5/3 |
| 3 | 6 | 1 | 18/7 | 28/15 |
| 8 | 1 | 4 | 2 | 1 |

首段合计 62 组设计，跨设计计 379,100 个部分揭示计数状态、9,298 个真总分向量。末行输出为 `62 379100 9298`。这些是有限枚举规模，不能计作 379,100 次独立实验。

```python
from fractions import Fraction as F
from itertools import product
from functools import lru_cache

def run(C, n, k):
    m = min(k, C-k)
    I = tuple(range(C))
    # 一列状态 (s,t) 表示已见 s 个成功与 t 个失败。
    grids = tuple(product(range(n+1), repeat=C))
    def winners(x):
        return frozenset(sorted(I, key=lambda i:(-x[i], i))[:k])
    win = {x:winners(x) for x in grids}
    opt = dict.fromkeys(grids, n*C+1)
    cost, safe, least = {}, {}, {}
    states = [(s,t) for s in range(n+1) for t in range(n+1-s)]
    for r in product(states, repeat=C):
        cost[r] = sum(a+b for a,b in r)
        comp = list(product(*(range(a,n+1-b) for a,b in r)))
        safe[r] = len({win[x] for x in comp}) == 1
        W = win[comp[0]]
        worst = tuple(a if i in W else n-b for i,(a,b) in enumerate(r))
        assert safe[r] == (win[worst] == W)
        if safe[r]:
            for x in comp:
                opt[x] = min(cost[r],opt[x])
    for r in cost:
        if safe[r]:
            xs = product(*(range(a,n+1-b) for a,b in r))
            least[r] = min(opt[x] for x in xs)
    # 分母逐真表由所有已核定状态的最小成本算出，不用分隔点公式。
    @lru_cache(None)
    def dp(r):
        if safe[r]:
            return F(cost[r], least[r])
        return min(max(dp(r[:i]+((a+1,b),)+r[i+1:]),
                       dp(r[:i]+((a,b+1),)+r[i+1:]))
                   for i,(a,b) in enumerate(r) if a+b<n)
    det = dp(((0,0),)*C)
    assert det == F(C*n,m*n+C-2*m)
    # 逐次揭示递推，避免直接调用次序统计量期望公式。
    @lru_cache(None)
    def draw(s,f,q):
        if q == 0:
            return F(0)
        a = F(s,s+f) * draw(s-1,f,q-1)
        b = F(f,s+f) * draw(s,f-1,q) if f else F(0)
        return 1+a+b
    def bnd(t):
        return (k*draw(t,n-t,t)+(C-k)*draw(n-t,t,n-t))/(k*t+(C-k)*(n-t))
    target = max(bnd(t) for t in range(n+1))
    ratio = F(0)
    for x in grids:
        # 对同一总分的多种最少配额，取其中最慢的方案。
        W = win[x]
        supports = [x[i] if i in W else n-x[i] for i in I]
        best = n*C+1
        slow = F(0)
        for q in product(*(range(t+1) for t in supports)):
            r = tuple((q[i],0) if i in W else (0,q[i]) for i in I)
            if safe[r] and sum(q) <= best:
                t = sum(draw(d,n-d,h) for d,h in zip(supports,q))
                if sum(q)<best:
                    slow = F(0)
                slow = max(slow,t)
                best = sum(q)
        assert best==opt[x]
        ratio=max(ratio,slow/best)
    assert ratio == target
    return len(cost), len(grids),det,ratio

def all_cases():
    count = states = vectors = 0
    for C,end in [(2,12),(3,6),(4,4),(5,2),(6,1),(7,1),(8,1)]:
        for n in range(1,end+1):
            for k in range(1,C):
                a,b,d,r = run(C,n,k)
                count += 1
                states += a
                vectors += b
                print(C,n,k,a,b,d,r,flush=True)
    print(count,states,vectors)
all_cases()
```

**计算二。** 对任意部分已知状态，不用支持项约束直接搜索最短读取路径。每个剩余格的实际答案在真实总分给定时由余量约束，事后最优查询可以选取任一个存在的结果。比较原文配额公式，并检查每项最优配额允许的支持性查询恰好使最短路径减一。最后一行应为 `51321 80142`，分别是 51,321 个兼容状态与真表的组合及 80,142 项最优下一步检查。

```python
from itertools import product
from functools import lru_cache
def audit(C,n,k):
    indices=range(C)
    score=list(product(range(n+1),repeat=C))
    win={x:frozenset(sorted(indices,key=lambda i:(-x[i],i))[:k]) for x in score}
    @lru_cache(None)
    def cert(r):
        return len({win[x] for x in product(*(range(a,n+1-b) for a,b in r))})==1
    def update(r,d):
        return tuple((a+(i in W)*y, b+(i not in W)*y)
                     for i,((a,b),y) in enumerate(zip(r,d)))
    tests=moves=0
    for x in score:
        W=win[x]
        def supports(r):
            return tuple(x[i]-a if i in W else n-b-x[i] for i,(a,b) in enumerate(r))
        @lru_cache(None)
        def optimum(r):
            if cert(r): return 0
            return 1+min(optimum(r[:i]+((a+(t==1),b+(t==0)),)+r[i+1:])
                         for i,(a,b) in enumerate(r) for t in [0,1] if (a<x[i] if t else b<n-x[i]))
        for r in product(*([(a,b) for a in range(d+1) for b in range(n-d+1)] for d in x)):
            tests+=1
            v=optimum(r)
            cap=supports(r)
            Q=set()
            for j in W:
                for z in range(r[j][0],x[j]+1):
                    q=tuple(max(0,z+(i>j)-a if i in W else n-b-z+(i<j)) for i,(a,b) in enumerate(r))
                    if all(q[i]<=cap[i] for i in indices):
                        assert cert(update(r,q))
                        Q.add(q)
            assert min(map(sum,Q))==v
            for q in Q:
                if sum(q)!=v:continue
                for i in indices:
                    if q[i]:
                        assert optimum(update(r,[j==i for j in indices]))==v-1
                        moves+=1
    return tests,moves
tests=moves=0
for C,n in [(2,4),(3,3),(4,2),(5,1)]:
    for k in range(1,C):
        result=audit(C,n,k)
        tests+=result[0]
        moves+=result[1]
        print(C,n,k,*result)
print(tests,moves)
```

## 7　关于创新性的保留意见

正确性复核不能证明文献优先权。本节只依据原稿内已给的相关工作定位，不构成独立文献检索。边界判定属于最不利补全思想，随机读取中的间隔期望属于次序统计量，准确预测时挑选最小证书中的一票属于一般证书归纳。建议把这些写成分析工具。可供进一步检查优先权的数学结果是本报告第 2 节的有限确定性表达式和第 4 节的准确总分随机表达式。符号变换后还需与固定破平的分组布尔阈值、多赢家投票、带提示查询复杂度、实例竞争比及无标号证书文献核对。未完成这一步之前，避免使用“首次”“一般情形最优”或“已获独立同行认可”。
