"""Regenerate the three paper figures from the checked JSON summaries."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from paired_design import power_curve

PAPER = Path(__file__).resolve().parents[1] / 'docs/paper'
OUT = PAPER / 'figures'
OUT.mkdir(exist_ok=True)
plt.rcParams.update({'font.sans-serif': ['Microsoft YaHei', 'DejaVu Sans'], 'axes.unicode_minus': False,
                     'font.size': 11, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.spines.left': False, 'axes.edgecolor': '#cbd5d9', 'text.color': '#172f46',
                     'xtick.color': '#445367', 'ytick.color': '#172f46'})
navy, teal, orange, gray = '#1d4164', '#06796f', '#bb5329', '#8297aa'


def read(file):
    return json.loads((PAPER / (file + '.json')).read_bytes())


def save(fig, name):
    fig.savefig(OUT / (name + '.png'), dpi=300, facecolor='white',
                metadata={'Software': 'meta-tuning-engine'})
    plt.close(fig)


def bars(ax, labels, numbers, title, colors, limit):
    y = np.arange(len(labels))
    ax.barh(y, numbers, height=.5, color=colors)
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.tick_params(length=0, pad=6)
    ax.set_xlim(0, limit)
    ax.set_axisbelow(True)
    ax.grid(axis='x', color='#e2e9ee')
    for i, v in enumerate(numbers):
        ax.text(v + limit*.022, i, f'{v:,.0f}', va='center', fontweight='bold', color=colors[i])
    ax.set_title(title, loc='left', fontsize=12, pad=13, color=navy, weight='bold')


def history():
    records = [r for r in read('schedules')['results'] if r['base'] == 'deepseek-v3' and not r['binary']]
    def total(method, key):
        return sum(row['stats'][method][key] for row in records)
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 2.68))
    fig.subplots_adjust(left=.13, right=.97, top=.77, bottom=.20, wspace=.57)
    bars(axes[0], ['不复核', '单条定向', '持续核验'],
         [total(k, 'winnerMismatch') for k in ('none','pivotal','certified')],
         'A   冠军偏离次数 / 432', [navy, orange, teal], 85)
    bars(axes[1], ['整轮触发', '随机顺序', '定向顺序', '事后最低'],
         [total('batch','reviews'), sum(r['bounds']['random'] for r in records),
          total('certified','reviews'), sum(r['bounds']['minimum'] for r in records)],
         'B   相同路径下的标签读取次数', [gray, navy, teal, gray], 1180)
    save(fig, 'selection')


def external():
    rows = list(read('external')['domains'].values())
    fig, ax = plt.subplots(figsize=(9.4, 3.05))
    fig.subplots_adjust(left=.205, right=.96, top=.75, bottom=.17)
    x = np.arange(len(rows))
    for i, (label, values, color) in enumerate([
        ('事后最低', [r['cuts']['1']['costs']['human']['minimum'] for r in rows], gray),
        ('定向核验', [r['cuts']['1']['queries']['human_entrant'] for r in rows], teal),
        ('随机顺序期望', [r['cuts']['1']['costs']['human']['uniform'] for r in rows], navy)]):
        ax.barh(x+(i-1)*.24, values, height=.19, color=color, label=label)
        for a, value in enumerate(values):
            ax.text(value+.6, a+(i-1)*.24, f'{value:.1f}' if i == 2 else str(value), va='center', color=color, size=9.5)
    ax.set_xlim(0, 67)
    ax.set_yticks(x, ['AssistantBench', 'VisualWebArena', 'WebArena', 'WorkArena'])
    ax.invert_yaxis()
    ax.set_axisbelow(True)
    ax.grid(axis='x', color='#e2e9ee')
    ax.tick_params(length=0, pad=7)
    ax.legend(loc='lower left', bbox_to_anchor=(0,1.04), ncol=3, frameon=False)
    save(fig, 'external')


def planning():
    fig, ax = plt.subplots(figsize=(9.4, 3.7))
    fig.subplots_adjust(left=.09, right=.97, top=.83, bottom=.21)
    rows = [r for r in read('power')['rows'] if r['effect'] == .05]
    for r, color, style in zip(rows, [teal, navy, orange, '#796594'], ['-', '--', '-.', ':']):
        q = r['discordance']
        curve = power_curve(q, .05, max_n=2100)
        assert np.flatnonzero(curve >= .8)[0] == r['n_first_80']
        ax.plot(100*curve, label=f'q = {q:.0%}', color=color, lw=2, ls=style)
        ax.scatter(r['n_first_80'], 80, color=color, zorder=5, s=22)
    ax.set_xlim(0,2100)
    ax.set_ylim(0,101)
    ax.set_yticks([0,20,40,60,80,100], ['0%','20%','40%','60%','80%','100%'])
    ax.set_xlabel('独立配对任务数')
    ax.set_axisbelow(True)
    ax.grid(axis='y', color='#e2e9ee')
    ax.axhline(80, color='#68798a', lw=.8)
    ax.axvline(24, color='#68798a', lw=.9, ls='--')
    ax.text(45, 90, '24 题', color='#47586a', size=10)
    ax.tick_params(length=0, pad=5)
    ax.legend(loc='lower center', bbox_to_anchor=(.5,1.01), ncol=4, frameon=False)
    save(fig, 'power')


if __name__ == '__main__':
    history()
    external()
    planning()
