"""Matched coverage and direction power under one explicitly hypothetical law."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Rectangle
import numpy as np

PAPER = Path(__file__).resolve().parents[1]/'docs/paper'
NAVY = '#132f46'


def draw(english):
    def lang(cn, en):
        return en if english else cn
    plt.rcParams.update({'font.sans-serif': ['DejaVu Sans'] if english else ['Microsoft YaHei', 'DejaVu Sans'],
                         'text.color': NAVY, 'axes.labelcolor': NAVY, 'axes.edgecolor': 'white',
                         'xtick.color': NAVY, 'ytick.color': NAVY, 'font.size': 11})
    def scenario(name):
        rows = json.loads((PAPER/(name+'.json')).read_bytes())['scenarios']['sparse']['grid']
        return {(row['searches'], row['families']):row for row in rows}
    cover, power = scenario('crossed-coverage'), scenario('direction-power')
    sizes = sorted({k[0] for k in cover})
    assert list(cover) == list(power) and len(cover) == len(sizes)**2
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.98))
    fig.subplots_adjust(left=.09, right=.992, top=.855, bottom=.185, wspace=.202)
    for j, ax in enumerate(axes):
        x = np.array([[(cover[n,m]['percentile']['coverage_pct'] if not j else power[n,m]['positive_pct'])
                       for m in sizes] for n in sizes])
        cm = LinearSegmentedColormap.from_list('scale',
                    ['#eff6f4', '#9ad2c7', '#06655f'] if not j else ['#f2f6fa', '#aac9de', '#174e78'])
        ax.imshow(x, vmin=0, vmax=100, cmap=cm, aspect='auto', interpolation='none')
        ax.set_title(lang('A   双向百分位区间覆盖率（%）', 'A   Percentile coverage (%)') if not j else
                     lang('B   正确判出正方向的概率（%）', 'B   Correct positive declaration (%)'),
                     fontsize=11.6, pad=14, weight='bold', loc='left')
        ax.set_xticks(range(5), sizes)
        ax.set_yticks(range(5), sizes)
        ax.set_xticks(np.arange(4)+.5, minor=True)
        ax.set_yticks(np.arange(4)+.5, minor=True)
        ax.grid(which='minor', color='white', linewidth=2)
        ax.tick_params(axis='both', which='both', length=0, pad=5)
        ax.set_xlabel(lang('独立终评族数 M', 'Independent evaluation families M'), labelpad=5)
        if not j:
            ax.set_ylabel(lang('独立搜索数 N', 'Independent searches N'), labelpad=7)
        for (a, b), v in np.ndenumerate(x):
            value = f'{v:.1f}' if v >= .05 else '<0.1'
            ax.text(b, a, value, ha='center', va='center', fontsize=11, weight='bold' if (a,b)==(1,1) else 'normal',
                    color='white' if v >= 73 else NAVY)
        ax.add_patch(Rectangle((.52, .52), .96, .96, fill=False, ec='#b84415', lw=2.2, zorder=5))
    fig.savefig(PAPER/('en' if english else 'figures')/'coverage.png', dpi=300,
                facecolor='white', metadata={'Software':'meta-tuning-engine'})
    plt.close(fig)


if __name__ == '__main__':
    draw(False)
    draw(True)
