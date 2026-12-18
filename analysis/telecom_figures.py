"""Plot complete finite-population task-size curves in the two manuscript languages."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

PAPER = Path(__file__).resolve().parents[1]/'docs/paper'
PANELS = json.loads((PAPER/'telecom-size.json').read_bytes())['panels']


def draw(english):
    plt.rcParams.update({'font.sans-serif':['DejaVu Sans'] if english else ['Microsoft YaHei','DejaVu Sans'],
        'axes.unicode_minus':False,'font.size':10 if english else 11,'axes.spines.top':False,
        'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False,
        'text.color':'#182e46','axes.labelcolor':'#2c4958','xtick.color':'#37536a','ytick.color':'#37536a'})
    fig,axes=plt.subplots(1,2,sharey=True,figsize=(9.35,3.55))
    fig.subplots_adjust(left=.105,bottom=.20,top=.74,right=.97,wspace=.13)
    for ax,name,title in zip(axes,('default','op'),
            ('A   Default interaction','B   Oracle plan supplied') if english else ('A   默认交互','B   预先提供参考计划')):
        for key,caption,color,line in [('original','Original first' if english else '平局优先原版','#006b67','-'),
                                        ('workflow','Workflow first' if english else '平局优先工作流版','#b54b2e','--')]:
            rows=PANELS[name]['curves'][key]
            x=[r['size'] for r in rows[:-1]]
            if x!=list(range(1,66)):
                raise ValueError('Missing task counts')
            ax.plot(x,[r['review_minus_rerun_pp'] for r in rows[:-1]],color=color,ls=line,label=caption,lw=2.1)
        ax.axhline(0,color='#445768',lw=.85)
        ax.set_ylim(-1.32,1.32)
        ax.set_xlim(.5,65.4)
        ax.set_xticks([1,8,16,32,48,65])
        ax.set_yticks([-1,-.5,0,.5,1])
        ax.set_title(title,loc='left',fontsize=11,weight='bold')
        ax.grid(axis='y',color='#dee8e9',lw=.8)
        ax.set_axisbelow(True)
        ax.tick_params(length=0,pad=5)
        ax.set_xlabel('Selection tasks' if english else '选型题目数',labelpad=6)
    axes[0].set_ylabel('Review minus rerun (pp)' if english else '复核减重跑（百分点）')
    fig.legend(*axes[0].get_legend_handles_labels(),loc='upper center',bbox_to_anchor=(.52,1.0),ncol=2,frameon=False)
    dest=PAPER/('en' if english else 'figures')/'telecom.png'
    fig.savefig(dest,dpi=320,facecolor='white',metadata={'Software':'meta-tuning-engine'})
    plt.close(fig)


if __name__=='__main__':
    for lang in (False,True):
        draw(lang)
