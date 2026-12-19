"""Screening failure and sensitivity of selection to task splits. No synthetic points."""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

PAPER = Path(__file__).resolve().parents[1]/'docs/paper'
NAVY,TEAL,RUST,MUTED = '#142f48','#07776c','#b44822','#657d91'


def draw(english):
    def tr(cn, en):
        return en if english else cn
    plt.rcParams.update({'font.sans-serif':['DejaVu Sans'] if english else ['Microsoft YaHei','DejaVu Sans'],
        'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False,
        'text.color':NAVY,'xtick.color':NAVY,'ytick.color':NAVY,'axes.labelcolor':NAVY,'font.size':10,
        'axes.axisbelow':True, 'axes.unicode_minus':True})
    d=json.loads((PAPER/'airline-sensitivity.json').read_bytes())
    primary=json.loads((PAPER/'airline.json').read_bytes())
    f,(a,b)=plt.subplots(1,2,figsize=(10,3.68),gridspec_kw={'width_ratios':[.87,1.2]})
    f.subplots_adjust(left=.042,right=.978,wspace=.22,top=.786,bottom=.232)
    a.set_title(tr('A   双票分歧能检出多少偏离','A   How many discrepancies are flagged?'),
                loc='left',pad=27,weight='bold',fontsize=10.6)
    a.set_xlim(0,100)
    a.set_ylim(-.33,2.46)
    a.tick_params(length=0)
    a.set_yticks([])
    a.set_xticks([0,25,50,75,100], ['0','25','50','75','100%'])
    a.set_xlabel(tr('相对原生判据的分歧占比','Share of discrepancies vs. native'),labelpad=6)
    a.text(0,1.065,tr('检出','Flagged'),transform=a.transAxes,weight='bold',color=TEAL)
    a.text(.4,1.065,tr('遗漏','Missed'),transform=a.transAxes,weight='bold',color=RUST)
    for pos,(seq,name) in zip((1.68,.8,-.08),[
        (0,tr('任一票通过','Ties pass')), (6,tr('两票均通过','Ties fail')),
        (1,tr('任一票通过，另查平票','Ties pass, inspect all ties'))],strict=True):
        v=d['thresholds'][seq]
        r=v['recall_pct']
        a.barh(pos,r,color=TEAL,height=.24)
        a.barh(pos,100-r,left=r,color='#f0c9b7',height=.24)
        a.text(0,pos+.25,name,va='bottom',fontsize=9.5)
        a.text(99,pos+.25,f"{v['covered']} / {v['disagreements']}",va='bottom',ha='right',weight='bold',fontsize=9.5)
        a.text(98,pos,tr(f"漏 {v['missed']}",f"{v['missed']} missed"),color='#773319',
               fontsize=8.6,ha='right',va='center')
    b.set_title(tr('B   复核与重跑的验证差随设计变动','B   Review minus rerun across designs'),
                loc='left',pad=27,weight='bold',fontsize=10.6)
    vals=np.array(d['values'])
    diff=(vals[:,:,1]-vals[:,:,2]).flatten()
    xs,counts=np.unique(diff,return_counts=True)
    b.bar(xs/6,counts,width=.153,color=[RUST if x<0 else TEAL if x>0 else MUTED for x in xs],zorder=2)
    b.set_xlim(-6.6,6.6)
    b.set_xticks([-6,-4,-2,0,2,4,6])
    b.grid(axis='y',color='#dae4ea')
    b.tick_params(length=0,pad=4)
    b.set_ylim(0,1.16*max(counts))
    b.set_xlabel(tr('复核减重跑（百分点）','Validation gap (percentage points)'),labelpad=6)
    for x,attr,c,cn,en in [(0,'negative',RUST,'负','negative'),(.37,'zero',MUTED,'零','zero'),(.65,'positive',TEAL,'正','positive')]:
        count=d['sensitivity_pp']['review_minus_rerun'][attr]
        b.text(x,1.065,f"{count:,} "+tr(cn,en),transform=b.transAxes,color=c,weight='bold',fontsize=9.6)
    gap=primary['staged']['review_minus_rerun_pp']
    b.axvline(gap,color=NAVY,ls='--',lw=1.4,zorder=3)
    b.text(-.64,.953*max(counts),tr('主划分 −0.33','Primary −0.33'),ha='right',fontsize=9)
    f.savefig(PAPER/('en' if english else 'figures')/'airline.png',dpi=300,facecolor='white',
              metadata={'Software':'meta-tuning-engine'})
    plt.close(f)


if __name__=='__main__':
    draw(False)
    draw(True)
