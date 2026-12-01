"""Draw network diagrams and reproduce the figures from GPSS report statistics."""

from collections import defaultdict
import math
from experiment import B, K, ROOT, VISITS, prior, read_list, OPEN_GRID, OPEN_VARIATION
from prepare import write_csv

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from matplotlib.ticker import FuncFormatter
import json

FIG = ROOT/'figures'
FIG.mkdir(exist_ok=True)
RES = ROOT/'results'
NAME = {1:'Экспоненциальное', 2:'Эрланга-2', 3:'Гиперэкспоненциальное H₂'}
COLOR = {1:'#315d89', 2:'#37765a', 3:'#a95136', 4:'#796791'}
FORMAT = FuncFormatter(lambda n,_: f'{n:g}'.replace('.',','))
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,
                     'axes.spines.right':False,'legend.fontsize':9})


def save(fig, name):
    fig.savefig(FIG/f'{name}.png',dpi=205,facecolor='white')
    plt.close(fig)


def style(ax,x=None,y=None):
    ax.grid(axis='y',alpha=.23)
    ax.set_axisbelow(True)
    ax.xaxis.set_major_formatter(FORMAT)
    ax.yaxis.set_major_formatter(FORMAT)
    ax.set(xlabel=x,ylabel=y)


def legend(ax, columns=1):
    ax.legend(frameon=False,ncols=columns,loc='best')


def line(ax,x,y,label,color=COLOR[1],marker='o',**kwargs):
    ax.plot(x,y,label=label,color=color,marker=marker,markersize=3.5,linewidth=1.55,**kwargs)


def diagram(closed):
    fig,ax = plt.subplots(figsize=(8.8,3.38),layout='constrained')
    ax.set(xlim=(0,12),ylim=(0,4.55))
    ax.axis('off')

    def box(x,y,text,w=2.35,h=.93,boundary=False):
        bg = '#f5f5f5' if boundary else '#f0f4f8'
        ax.add_patch(FancyBboxPatch((x-w/2,y-h/2),w,h,boxstyle='round,pad=0.03,rounding_size=0.09',
                                    facecolor=bg,edgecolor='#3d4d5c',lw=1.15,zorder=2))
        ax.text(x,y,text,ha='center',va='center',linespacing=1.16,zorder=3)

    def edge(a,b,text,label,color='#364655'):
        ax.add_patch(FancyArrowPatch(a,b,arrowstyle='-|>',mutation_scale=12,color=color,lw=1.25))
        ax.text(*label,text,ha='center',va='center',color=color,zorder=4,
                bbox=dict(facecolor='white',edgecolor='none',pad=1.0))

    def node(i,x,y):
        def fmt(n):
            return f'{n:g}'.replace('.',',')
        box(x,y,f'У{i}   K = {K[i-1]}\nb = {fmt(B[i-1])} с   e = {fmt(VISITS[i-1])}')

    node(1,4.9,2.4)
    for i,y in [(2,3.85),(3,2.4),(4,.95)]:
        node(i,10.15,y)
    for i,y,p,outlabel,backlabel in (
        (2,3.85,'0,5',(7.72,3.63),(7.28,2.91)),
        (3,2.4,'0,1',(7.72,2.72),(7.28,2.11)),
        (4,.95,'0,2',(7.72,1.73),(7.28,1.21)),
    ):
        # Parallel edges end on different sides of each port.
        center_y = {2:2.71,3:2.40,4:2.04}[i]
        edge((6.10,center_y+.09),(8.94,y+.135),f'p₁{i} = {p}'.replace('₁2','₁₂').replace('₁3','₁₃').replace('₁4','₁₄'),
             outlabel,'#315d89')
        edge((8.94,y-.135),(6.10,center_y-.09),'1',backlabel)
    if closed:
        box(1.30,2.4,'Граница 0\ne₀ = 1',w=1.95,boundary=True)
        edge((2.31,2.60),(3.68,2.60),'1',(2.96,2.78),'#315d89')
        edge((3.68,2.20),(2.31,2.20),'p₁₀ = 0,2',(2.98,2.02))
        ax.text(1.3,1.52,'M заявок в сети',ha='center',color='#394858')
    else:
        box(1.30,3.00,'Источник 0\nλ, заявок/с',w=1.95,boundary=True)
        box(1.30,1.75,'Выход 0\ne₀ = 1',w=1.95,boundary=True)
        edge((2.31,2.96),(3.68,2.58),'1',(2.95,2.92),'#315d89')
        edge((3.68,2.20),(2.31,1.76),'p₁₀ = 0,2',(2.99,1.72))
    save(fig,'closed_topology' if closed else 'open_topology')


def closed_figures(s, m_star):
    ms = list(range(1,17))
    closed = [s[f'c_m{m:02}'] for m in ms]
    fig,(top,bottom) = plt.subplots(2,1,figsize=(8.1,6.25),sharex=True,layout='constrained')
    style(top,y='Производительность, заявок/с')
    style(bottom,'Число заявок M','Время, с')
    top.errorbar(ms,[float(r['X']) for r in closed], yerr=[float(r['X_ci']) for r in closed],
                 color=COLOR[1],marker='o',ms=3.5,lw=1.4,capsize=2,label='GPSS, 95 % ДИ')
    line(top,ms,[float(r['exact_X']) for r in closed],'Стационарный расчёт','#70808c','',linestyle='--')
    top.axhline(.02,color=COLOR[3],linestyle=':',lw=1.3,label='Предел 0,02 заявок/с')
    for ax in (top,bottom):
        ax.axvline(m_star,color='#777777',linestyle=':',lw=1,label=f'M* = {m_star}')
    line(bottom,ms,[float(r['W']) for r in closed],'Ожидание',COLOR[2])
    line(bottom,ms,[float(r['T']) for r in closed],'Пребывание')
    bottom.set_xticks(ms)
    legend(top,2)
    legend(bottom,2)
    save(fig,'closed_load')

    fig,(top,bottom) = plt.subplots(2,1,figsize=(8.1,5.7),sharex=True,layout='constrained')
    style(top,y='Доля занятого времени')
    style(bottom,'Число заявок M','Средняя длина очереди, заявок')
    for i in range(1,5):
        line(top,ms,[float(r[f'U{i}']) for r in closed],f'У{i}',COLOR[i])
        line(bottom,ms,[float(r[f'Q{i}']) for r in closed],f'У{i}',COLOR[i])
    bottom.set_xticks(ms)
    legend(top,2)
    legend(bottom,2)
    save(fig,'closed_nodes')

    fig,axes = plt.subplots(1,2,figsize=(8.1,3.15),layout='constrained')
    three=[s[f'c_m{m_star:02}'],s['b_fast'],s['b_two']]
    for ax,metric,unit in zip(axes,('X','T'),('Производительность, заявок/с','Пребывание, с')):
        style(ax,y=unit)
        ax.bar(range(3),[float(r[metric]) for r in three],color=[COLOR[j] for j in (1,2,3)],
               yerr=[float(r[f'{metric}_ci']) for r in three],capsize=3,width=.58)
        ax.set_xticks(range(3),['Исходный','b₁ = 5 с','K₁ = 2'])
    save(fig,'bottleneck')

    closed_svc = sorted({int(r['M']) for r in s.values() if r['group']=='closed_service'})
    fig,axes = plt.subplots(2,2,figsize=(8.3,5.75),layout='constrained')
    for n,(ax,metric,unit) in enumerate(zip(axes.flat,('X','T','W2','Q2'),('Производительность, заявок/с','Пребывание в сети, с',
                                       'Ожидание в У2, с','Длина очереди У2, заявок'))):
        style(ax,'Число заявок M' if n>=2 else None,unit)
        for i,tag in ((1,'m'),(2,'erl'),(3,'hyp')):
            line(ax,closed_svc,[float(s[f'c_{tag}{m:02}'][metric]) for m in closed_svc],NAME[i],COLOR[i])
        ax.set_xticks(closed_svc)
    legend(axes[0,0])
    save(fig,'closed_service')


def open_figures(s):
    open_load = [s[f'o_l{round(rate*1000):02}'] for rate in OPEN_GRID]
    # Add the higher matched exponential load when it is beyond the planned grid.
    open_load.extend(r for r in s.values() if r['group']=='matched' and r['service']=='1' and float(r['rate'])>.019)
    open_load.sort(key=lambda r:float(r['rate']))
    ls = [float(r['rate']) for r in open_load]
    fig,(top,bottom) = plt.subplots(2,1,figsize=(8.15,5.75),sharex=True,layout='constrained')
    style(top,y='Время, с')
    style(bottom,'Интенсивность λ, заявок/с','Доля занятого времени')
    for metric,color,label in [('W',COLOR[2],'Ожидание'),('T',COLOR[1],'Пребывание')]:
        top.errorbar(ls,[float(r[metric]) for r in open_load], yerr=[float(r[f'{metric}_ci']) for r in open_load],
                     color=color,marker='o',ms=3.5,lw=1.4,capsize=3,label=label)
    line(top,ls,[float(r['exact_T']) for r in open_load],'Пребывание по модели Джексона','#777777','',linestyle='--')
    for i in range(1,5):
        line(bottom,ls,[float(r[f'U{i}']) for r in open_load],f'У{i}',COLOR[i])
    bottom.set_xticks(OPEN_GRID)
    legend(top,2)
    legend(bottom,2)
    save(fig,'open_load')

    fig,axs = plt.subplots(1,3,figsize=(10.8,3.8),sharey=True,layout='constrained')
    for svc,ax in enumerate(axs,1):
        style(ax,'Заданная λ, заявок/с','Пребывание в сети, с' if svc==1 else None)
        rows = sorted((r for r in s.values() if r['group']=='matched' and r['service']==str(svc)),
                      key=lambda r:float(r['rate']))
        ls = [float(r['rate']) for r in rows]
        line(ax,ls,[float(r['T']) for r in rows],'РСеМО',COLOR[svc])
        line(ax,ls,[float(s[r['match']]['T']) for r in rows],'ЗСеМО',COLOR[svc],'s',linestyle='--')
        ax.set_title(NAME[svc],fontsize=9)
        ax.set_xticks([.014,.016,.018,.020])
    legend(axs[0])
    save(fig,'matched')

    rows = {}
    for rate in OPEN_VARIATION:
        key = round(rate*1000)
        for service,tag in ((1,'exp'),(2,'erl'),(3,'hyp')):
            rows[(key,service,1)] = s[f'o_l{key:02}'] if service==1 else s[f'poi_{tag}{key:02}']
            rows[(key,service,2)] = s[f'det_{tag}{key:02}']
    fig,axs = plt.subplots(2,2,figsize=(8.6,5.45),layout='constrained')
    for i,key in enumerate((18,19)):
        for j,(metric,label) in enumerate((('T','Пребывание в сети, с'),('W2','Ожидание в У2, с'))):
            ax = axs[i,j]
            style(ax,y=label)
            ax.set_title(f'λ = 0,{key:03}',fontsize=9)
            for svc in (1,2,3):
                for arrival in (1,2):
                    position = svc + (-.18 if arrival==1 else .18)
                    d = rows[(key,svc,arrival)]
                    ax.bar(position,float(d[metric]),color=COLOR[svc],edgecolor=COLOR[svc],
                           fill=arrival==1,hatch='' if arrival==1 else '///',width=.30)
            ax.set_xticks([1,2,3],['Эксп.','Эрланга-2','H₂'])
    fig.supxlabel('Сплошная заливка — простейший поток                   Штриховка — детерминированный поток',fontsize=9)
    save(fig,'open_variation')


def candidate_cdfs(mean,sd,p0):
    positive = 1-p0
    mu = mean/positive
    sd_positive = math.sqrt(max(0,(mean**2+sd**2)/positive-mu**2))
    cv = sd_positive/mu
    k = max(2,min(20,round(1/cv**2))) if cv else 20
    def erlang(x):
        t = x*k/mu
        return 1-math.exp(-t)*sum(t**j/math.factorial(j) for j in range(k)) if t < 700 else 1.
    cdfs = {'Экспоненциальное':lambda x: -math.expm1(-x/mu), f'Эрланга-{k}':erlang}
    if cv>1:
        p = (1-math.sqrt((cv**2-1)/(cv**2+1)))/2
        cdfs['Гиперэксп. H₂'] = lambda x: 1-p*math.exp(-2*p*x/mu)-(1-p)*math.exp(-2*(1-p)*x/mu)

    def wrap(cdf):
        return lambda x: 0 if x < 0 else p0+positive*cdf(x)
    return cv,{name:wrap(cdf) for name,cdf in cdfs.items()}


def fit_histogram(id,table,moments,grouped):
    info = moments[id,table]
    mean,sd,p0,n = [float(info[key]) for key in ('mean','sd','p0','n')]
    width = next(x for x in sorted(grouped[id,table]) if 0<x<math.inf)
    bounds = [i*width for i in range(1,70)] + [math.inf]
    if table.startswith('W'):
        bounds.insert(0,0)
    frequencies = [grouped[id,table].get(end,0)/n for end in bounds]
    assert math.isclose(sum(frequencies),1,abs_tol=1e-8),(id,table,width)
    ecdf = []
    cumulative = 0.
    for mass in frequencies:
        cumulative += mass
        ecdf.append(cumulative)
    cv,candidates = candidate_cdfs(mean,sd,p0)
    scores = {name:max(abs(cdf(x)-y) for x,y in zip(bounds,ecdf)) for name,cdf in candidates.items()}
    best = min(scores,key=scores.get)
    predicted = []
    previous = 0.
    for x in bounds:
        current = candidates[best](x)
        predicted.append(current-previous)
        previous = current
    fit = dict(id=id,table=table,n=int(n),mean=mean,sd=sd,cv=sd/mean,p0=p0,
               positive_cv=cv,model=best,ecdf_error=scores[best])
    return bounds,frequencies,predicted,ecdf,fit


def distribution_figures(m_star):
    moments = {(r['id'],r['table']):r for r in read_list(RES/'moments.csv')}
    grouped = defaultdict(dict)
    for row in read_list(RES/'histogram_bins.csv'):
        grouped[(row['id'],row['table'])][float(row['upper'])] = int(row['count'])
    fit = []
    for id,filename in ((f'c_m{m_star:02}','closed_hist'),('o_l19','open_hist')):
        fig,axs = plt.subplots(2,2,figsize=(8.6,4.8),layout='constrained')
        for ax,(table,title) in zip(axs.flat,(('WNETWORK','Ожидание в сети'),('TNETWORK','Пребывание в сети'),
                                             ('WTWO','Ожидание в У2'),('TTWO','Пребывание в У2'))):
            bounds,frequencies,predicted,ecdf,summary = fit_histogram(id,table,moments,grouped)
            stop = next((i+1 for i,mass in enumerate(ecdf) if mass>=.99),len(bounds))
            shown = min(len(bounds),max(12,stop+1))
            positions = list(range(shown))
            style(ax,'Правая граница интервала, с','Доля наблюдений')
            ax.set_title(title,fontsize=10)
            ax.bar(positions,frequencies[:shown],color='#cad9e8',edgecolor=COLOR[1],linewidth=.55,label='GPSS')
            ax.step(positions,predicted[:shown],where='mid',lw=1.35,color=COLOR[3],label=summary['model'])
            ticks = positions[::max(1,shown//5)]
            ax.set_xticks(ticks,['∞' if math.isinf(bounds[i]) else f'{bounds[i]:g}' for i in ticks])
            legend(ax)
            fit.append(summary)
        save(fig,filename)
    fit.append(fit_histogram('c_erl01','TTWO',moments,grouped)[-1])
    write_csv(RES/'distribution_fits.csv',fit)


def main():
    s = prior(RES/'summary.csv')
    m_star = json.loads((RES/'critical.json').read_bytes())['M_star']
    diagram(True)
    diagram(False)
    closed_figures(s,m_star)
    open_figures(s)
    distribution_figures(m_star)


if __name__ == '__main__':
    main()
