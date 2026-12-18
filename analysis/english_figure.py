"""Linked panels for the English submission-style draft. No external data calls."""
from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1] / 'docs/paper'
sources = json.loads((ROOT/'mobile-cost.json').read_bytes())['by_anchor']['1']
records = [r for r in json.loads((ROOT/'schedules.json').read_bytes())['results']
           if r['base']=='deepseek-v3' and not r['binary']]

plt.rcParams.update({'font.family':'DejaVu Sans','font.size':8,'axes.spines.top':False,
                     'axes.spines.right':False,'axes.spines.left':False,'axes.edgecolor':'#bdcbd7',
                     'axes.spines.bottom':False,'axes.labelcolor':'#264356','text.color':'#112f42',
                     'xtick.color':'#4f6472','ytick.color':'#112f42'})
navy, orange, teal = '#203f61', '#b74e1b', '#007972'
fig,(a,b) = plt.subplots(1,2,figsize=(7.5,2.88),gridspec_kw={'width_ratios':[1,1.23]})
fig.subplots_adjust(left=.078,bottom=.19,right=.978,top=.76,wspace=.55)
for ax in (a,b):
    ax.tick_params(length=0,pad=4)
    ax.set_axisbelow(True)
    ax.grid(axis='x',color='#dce3e6',lw=.65)
    ax.axhline(0,color='#afc1ca',lw=.6)
fig.text(.051,.91,'A    Partial corrections',weight='bold',fontsize=10)
fig.text(.516,.91,'B    Calibration charged once',weight='bold',fontsize=10)
fig.text(.051,.814,'Winners differing from reference (of 432)',fontsize=8.1)
a.set_xlim(-52,940)
a.set_ylim(-7,81)
a.set_yticks([0,20,40,60,80])
a.set_xticks([0,200,400,600,800])
a.set_xlabel('Labels read across schedules',labelpad=6)
methods = [('none','Unreviewed',navy,(6,3)),('pivotal','Single flip',orange,(5,-1)),
           ('random','Random flip',navy,(5,2)),('first','First flagged',navy,(-61,-2)),
           ('certified','Verified',teal,(-16,9))]
for name, label, color, offset in methods:
    x = sum(r['stats'][name]['reviews'] for r in records)
    y = sum(r['stats'][name]['winnerMismatch'] for r in records)
    a.scatter(x,y,s=33,color=color,zorder=3)
    a.annotate(label,(x,y),xytext=offset,textcoords='offset points',color=color,fontsize=7.6)
b.set_xlim(370,537)
b.set_ylim(-.6,5.6)
b.set_xlabel('Labels read across six sources',labelpad=6)
b.set_xticks([380,420,460,500,530])
b.set_yticks(range(6),['A3','Arena','Lab','World','BMoCA','SPA'])
b.invert_yaxis()
b.axvline(517,color='#526374',ls=':',lw=1)
b.text(517,-.83,'Cyclic',ha='center',size=7,color='#526374')
for i,source in enumerate(sources.values()):
    low,high = source['agent']['plan'],source['agent_steps']['plan']
    b.plot([low,high],[i,i],lw=1.4,color='#b7c7ce')
    b.scatter(low,i,s=28,marker='s',c=navy,zorder=3,label='Agent only' if not i else None)
    b.scatter(high,i,s=36,marker='o',facecolor='white',edgecolors=teal,linewidths=1.4,zorder=4,
              label='Agent + steps' if not i else None)
b.legend(loc='lower left',bbox_to_anchor=(-.11,1.015),ncol=2,frameon=False,fontsize=7.5,
         handletextpad=.28, borderaxespad=0,columnspacing=1.1)
fig.savefig(ROOT/'en'/'comparison.png',dpi=375,facecolor='white',metadata={'Software':'meta-tuning-engine'})
plt.close(fig)
