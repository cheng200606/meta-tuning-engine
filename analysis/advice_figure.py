"""Different questions, different axes: worst-case ratio and observed label placement."""
from fractions import Fraction
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

PAPER = Path(__file__).resolve().parents[1]/'docs/paper'
NAVY, TEAL, RUST, MUTED = '#142f48', '#07776c', '#b44822', '#61758c'


def draw(english):
    def tr(cn, en):
        return en if english else cn

    plt.rcParams.update({'font.sans-serif': ['DejaVu Sans'] if english else ['Microsoft YaHei','DejaVu Sans'],
        'axes.spines.top': False, 'axes.spines.right': False, 'axes.spines.left': False, 'axes.spines.bottom': False,
        'text.color': NAVY, 'xtick.color': NAVY, 'ytick.color': NAVY, 'axes.labelcolor': NAVY,
        'font.size': 10.6, 'axes.axisbelow': True, 'axes.unicode_minus': True})
    counts = json.loads((PAPER/'count-advice.json').read_bytes())['grid']
    location = json.loads((PAPER/'placement.json').read_bytes())
    f, (a, b) = plt.subplots(1, 2, figsize=(10, 3.86), gridspec_kw={'width_ratios': [1.02, .91]})
    f.subplots_adjust(left=.052, right=.96, wspace=.50, top=.802, bottom=.201)
    a.set_title(tr('A   六个候选，总分准确时的最坏比值', 'A   Exact totals, six candidates'), weight='bold',
                loc='left', pad=20, fontsize=11.7)
    a.grid(axis='y', color='#dce5ea')
    a.set_ylim(.78, 6.17)
    a.set_yticks([1, 2, 3, 4, 5, 6], ['1×', '2×', '3×', '4×', '5×', '6×'])
    a.set_xscale('log', base=2)
    a.set_xlim(.88, 4700)
    a.set_xticks([1, 4, 16, 64, 256, 1024, 4096], labels=['1','4','16','64','256','1024','4096'])
    a.tick_params(length=0, pad=5, labelsize=9.5)
    a.set_xlabel(tr('每列二元单元数', 'Binary cells per column'), labelpad=7)
    for k, color, marker in [(1, RUST, 'o'), (2, TEAL, 's'), (3, NAVY, 'D')]:
        rows = [r for r in counts if r['C'] == 6 and r['k'] == k]
        a.plot([r['n'] for r in rows], [float(Fraction(r['worst'])) for r in rows],
               color=color, lw=1.7, marker=marker, markersize=4, markeredgewidth=.4,
               markeredgecolor='white', label=f'k = {k}')
    a.legend(loc='upper left', frameon=False, borderaxespad=.13, fontsize=9.6)
    b.set_title(tr('B   打乱列内预测后多读的比例', 'B   Extra reads after shuffling'), weight='bold',
                loc='left', pad=20, fontsize=11.7)
    b.set_xlim(-11.5, 36.6)
    b.set_xticks([-10, 0, 10, 20, 30], ['−10', '0', '10', '20', '30%'])
    b.tick_params(length=0, pad=5, labelsize=9.5)
    b.grid(axis='x', color='#dce5ea')
    b.axvline(0, color=MUTED, lw=1.1)
    b.set_xlabel(tr('配对差占可查项的比例', 'Difference / available cells'), labelpad=7)
    b.set_ylim(7.65, -.59)
    tasks = location['mobile']['cuts']['1']['panels'] + list(location['airline']['by_model'].values())
    b.set_yticks(range(8), ['A3', 'AndroidArena', 'AndroidLab', 'AndroidWorld', 'BMoCA',
                            'SPA-Bench', 'GPT-4.1-mini', 'GPT-4.1'])
    b.axhline(5.5, color='#c1cdd6', ls='--', lw=.9)
    for pos, group in enumerate(tasks):
        p = group['permutations']['columns_paired']
        lo, mid, hi = [100*p[key]/group['available'] for key in ('low', 'mean', 'high')]
        color = TEAL if pos < 6 else RUST
        b.plot([lo, hi], [pos]*2, color=color, alpha=.65, lw=1.7, marker='|', markersize=5)
        b.scatter(mid, pos, marker='o' if pos < 6 else 'D', color=color, s=39, zorder=4,
                  edgecolor='white', linewidth=.65)
        b.text(36.55, pos, f'{mid:.2f}', color=color, va='center', ha='right',
               weight='bold', fontsize=9.1)
    f.savefig(PAPER/('en' if english else 'figures')/'advice.png', dpi=300, facecolor='white',
              metadata={'Software': 'meta-tuning-engine'})
    plt.close(f)


if __name__ == '__main__':
    draw(False)
    draw(True)
