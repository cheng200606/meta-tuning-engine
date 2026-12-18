"""Coverage at fixed caps and attribution to fallback choice, historical Telecom replay."""
from pathlib import Path
from fractions import Fraction
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]/'docs/paper'
NAVY,TEAL,AMBER,GREY='#122f47','#087b77','#b5451d','#69829a'


def draw(english):
    def lang(cn,en):
        return en if english else cn
    plt.rcParams.update({'font.sans-serif':(['DejaVu Sans'] if english else ['Microsoft YaHei','DejaVu Sans']),
        'axes.unicode_minus':True,'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
        'axes.spines.bottom':False,'axes.axisbelow':True,'axes.labelcolor':NAVY,'text.color':NAVY,
        'xtick.color':'#405867','ytick.color':'#405867','font.size':10 if english else 11})
    d=json.loads((ROOT/'telecom-budget.json').read_bytes())
    rows=d['panels']['default']['original']
    panel=d['panels']['op']['original']['1/8']
    fig,(left,right)=plt.subplots(1,2,figsize=(10,3.82))
    fig.subplots_adjust(left=.071,right=.973,top=.795,bottom=.255,wspace=.275)
    for ax in (left,right):
        ax.grid(True,axis='y',color='#dae5eb',linewidth=.8)
        ax.tick_params(length=0,pad=4)
    left.set_title(lang('A    默认交互的核定完成率','A    Certification under default interaction'),
                   weight='bold',loc='left',fontsize=11,pad=31)
    xs=[float(Fraction(x)) for x in d['levels']]
    for method,name,color,style,marker,size in [
        ('directed',lang('定向','Directed'),TEAL,'-','o',7),
        ('within_leader',lang('列内随机','Leader'),AMBER,'--','s',3),
        ('uniform',lang('全池随机','Pool'),GREY,':','^',5)]:
        vals=[r['review'][method]['certified_pct'] for r in rows.values()]
        left.plot(xs,vals,ls=style,color=color,marker=marker,markersize=size,lw=1.85,label=name)
    left.set_xticks([0,.125,.25,.5,.75,1],['0','1/8','1/4','1/2','3/4','1'])
    left.set_xlim(-.035,1.035)
    left.set_ylim(-5,105)
    left.set_yticks([0,25,50,75,100],['0','25','50','75','100%'])
    left.set_xlabel(lang('增量上限比例 t','Cap fraction t'),labelpad=6)
    left.legend(loc='lower left',bbox_to_anchor=(-.018,1.012),ncol=3,frameon=False,borderaxespad=0,
                handlelength=1.75,columnspacing=1.4,handletextpad=.45,fontsize=9.4)
    right.set_title(lang('B    有参考计划时，复核减重跑（百分点）','B    Review minus rerun with oracle plan (pp)'),
                    loc='left',weight='bold',fontsize=11,pad=31)
    right.axhline(0,color='#6d8091',lw=1,zorder=1)
    for key,label,color,mark in [('fallback_original',lang('回退原版','Original fallback'),TEAL,'o'),
                             ('fallback_primary',lang('沿用初判','Initial choice'),AMBER,'s')]:
        values=[panel['review']['directed'][key]['success_pct']-p['success_pct'] for p in panel['rerun'].values()]
        right.plot(range(4),values,lw=2,label=label,color=color,marker=mark,markersize=5)
        right.annotate(f'{values[1]:+.2f}'.replace('-','−'),(1,values[1]),xytext=(0,8 if color==TEAL else -16),
                       textcoords='offset points',ha='center',color=color,weight='bold',fontsize=10)
    right.set_xticks(range(4),['1/4','1','4','16'])
    right.set_ylim(-.8,3.0)
    right.set_yticks([-.5,0,1,2,3])
    right.set_xlabel(lang('一次执行相对复核的假设单价 p','Assumed execution / review price p'),labelpad=6)
    right.legend(loc='lower left',bbox_to_anchor=(-.018,1.012),ncol=2,frameon=False,borderaxespad=0,
                 handlelength=1.75,columnspacing=1.4,handletextpad=.45,fontsize=9.4)
    right.text(1.5,1.04,lang('核定完成   0 / 24','Certified   0 / 24'),ha='center',color=NAVY,fontsize=10.5)
    fig.savefig(ROOT/('en' if english else 'figures')/'budget.png',dpi=300,facecolor='white',
                metadata={'Software':'meta-tuning-engine'})
    plt.close(fig)


if __name__=='__main__':
    draw(False)
    draw(True)
