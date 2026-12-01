"""Draw input diagnostics or plots from collected GPSS World reports."""

import argparse
import csv
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

from prepare import ROOT, write_csv

METRICS = {'w': 'Среднее время ожидания', 'u': 'Среднее время пребывания',
           'p_loss': 'Вероятность потери', 'utilization': 'Фактическая загрузка'}
FLOW = {'T': 'Трасса', 'A': 'Аппроксимация', 'P': 'Простейший поток'}
SERVICE = {'exp': 'Экспоненциальное', 'erl2': 'Эрланг-2', 'h2': 'Гиперэкспоненциальное'}
FLOW_STYLE = {
    FLOW['T']: ('#348057', '^'),
    FLOW['A']: ('#315c94', 's'),
    FLOW['P']: ('#b66032', 'o'),
}


def figure(xlabel, ylabel):
    fig, ax = plt.subplots(figsize=(8.6, 4.8), layout='constrained')
    ax.set(xlabel=xlabel, ylabel=ylabel)
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(FuncFormatter(lambda value, _: f'{value:g}'.replace('.', ',')))
    ax.grid(alpha=0.22)
    return fig, ax


def save(fig, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(target, dpi=170, facecolor='white')
    plt.close(fig)


def table(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def input_plot(out, seconds):
    info = json.loads((out/'input_analysis.json').read_bytes())
    values = sorted(float(x) for x in (out/'numbers.txt').read_text().split())
    a, fit = info['mean'], info['fit']
    fig, ax = figure('Интервал, '+seconds, 'F(x)')
    ax.step([0]+values, [i/len(values) for i in range(len(values)+1)], where='post',
            label='Эмпирическая функция', color=FLOW_STYLE[FLOW['T']][0])
    points = [values[-1]*i/500 for i in range(501)]
    if fit['kind'] == 'h2':
        p, m1, m2 = (fit[k] for k in ('p', 'mean1', 'mean2'))
        ax.plot(points, [1-p*math.exp(-x/m1)-(1-p)*math.exp(-x/m2) for x in points],
                label='Аппроксимация H₂', color=FLOW_STYLE[FLOW['A']][0])
    ax.plot(points, [1-math.exp(-x/a) for x in points], '--',
            label='Экспоненциальное с тем же средним', color=FLOW_STYLE[FLOW['P']][0])
    ax.legend()
    save(fig, out/'figures'/'input_cdf.png')


def comparisons(out, rows, label, unit):
    for group in ('transition', 'flow', 'service', 'buffer', 'servers'):
        by_panel = defaultdict(list)
        for row in (r for r in rows if r['group'] == group):
            parts = row['id'].split('_')
            rho = f'{float(row["rho"]):.2f}'
            if group == 'transition':
                panel, category, x = parts[1] + '_' + parts[-1], FLOW[row['flow']], int(row['N'])
            elif group == 'flow':
                panel, category, x = '', FLOW[row['flow']], float(rho)
            elif group == 'service':
                panel, category, x = '', SERVICE[row['service']], float(rho)
            elif group == 'buffer':
                if int(row['E']) < 0:
                    continue
                panel, category, x = '', 'ρ = '+rho.replace('.', ','), int(row['E'])
            else:
                baseline = f'{int(parts[-1])/100:.2f}'.replace('.', ',')
                panel, category, x = parts[1], f'ρ при K = 1: {baseline}', int(row['K'])
            by_panel[panel].append((category, x, row))
        for panel, points in by_panel.items():
            xlabel = {
                'transition': 'Завершённые и потерянные заявки, N',
                'flow': 'Предложенная загрузка ρ',
                'service': 'Предложенная загрузка ρ',
                'buffer': 'Количество мест E',
                'servers': 'Число приборов K',
            }[group]
            keys = ('w', 'u') if group == 'servers' else tuple(METRICS) if group == 'transition' else ('w', 'u', 'p_loss')
            for metric in keys:
                fig, ax = figure(xlabel, METRICS[metric]+(', '+unit if metric in ('w', 'u') else ''))
                if group == 'transition':
                    ax.set_xscale('log')
                if group == 'servers':
                    ax.set_xticks([1, 2, 3])
                for category in sorted({p[0] for p in points}):
                    selected = sorted((x, r) for c, x, r in points if c == category and r[metric])
                    if selected:
                        color, marker = FLOW_STYLE.get(category, (None, 'o'))
                        ax.plot([x for x, _ in selected], [float(r[metric]) for _, r in selected],
                                label=category, color=color, marker=marker)
                if ax.lines:
                    ax.legend()
                    save(fig, out/'figures'/f'{label}_{group}_{panel}_{metric}.png')
                else:
                    plt.close(fig)


def distributions(out, label, case, unit):
    records = [r for r in table(out/'tables'/f'histograms_{label}.csv') if r['id'] == case]
    if not records:
        raise ValueError(f'No completed observations for {case}')
    last = max(int(r['N']) for r in records)
    summary = next(r for r in table(out/'tables'/f'form2_{label}.csv')
                   if r['id'] == case and int(r['N']) == last)
    fits = []
    for metric in ('w', 'u'):
        bins = Counter()
        for item in records:
            if int(item['N']) == last and item['table'] == metric:
                bins[item['interval']] += int(item['frequency'])
        bounds = {span: [float(x) for x in re.findall(r'\d+(?:\.\d+)?', span)] for span in bins}
        ends = {span: (math.inf if span.endswith('_') else nums[-1]) for span, nums in bounds.items()}
        total = sum(bins.values())
        counts = Counter()
        width = max(float(summary['a']), float(summary['b'])) / 5
        # GPSS omits empty bins. Restore them so the theoretical and sample CDFs use the same edges.
        atom = float(summary['p0_wait']) if metric == 'w' else 0.0
        for span, end in ends.items():
            counts[60 if math.isinf(end) else round(end/width)] += bins[span]
        if metric == 'w' and counts[0] != round(total*atom):
            raise ValueError(f'{case}: zero-wait atom inconsistent with GPSS histogram')
        last_bin = 60
        first_bin = 0 if metric == 'w' else 1
        average = float(summary[metric])
        scale = average/(1-atom) if atom < 1 else 0
        if case.startswith('theory_exp_'):
            # Stationary M/M/1 gives an exact comparator for the GPSS model.
            load = float(summary['rho'])
            atom_model = 1-load if metric == 'w' else 0.0
            scale = float(summary['b'])/(1-load)
            fit_label = 'Точное распределение M/M/1'
        else:
            atom_model = atom
            fit_label = 'Экспоненциальная модель'
        previous = sample_cdf = distance = 0.0
        predicted = []
        observed = []
        bucket_ids = list(range(first_bin,last_bin+1))
        for i in bucket_ids:
            expected_cdf = (1 - (1-atom_model)*math.exp(-i*width/scale)) if i < last_bin and scale else 1.0
            predicted.append(expected_cdf-previous)
            fraction = counts[i]/total
            observed.append(fraction)
            sample_cdf += fraction
            distance = max(distance, abs(sample_cdf-expected_cdf))
            previous = expected_cdf
        fits.append(dict(id=case, metric=metric, observations=total, mean=average, cv=summary[f'cv_{metric}'],
                         observed_p0=atom, model_p0=atom_model, scale=scale, max_cdf_difference=distance))
        fig, ax = figure(f'Правая граница интервала, {unit}', 'Доля завершённых заявок')
        last_nonzero = max(counts, default=1)
        shown = min(last_bin, max(last_nonzero+1, 12)) - first_bin+1
        positions = list(range(shown))
        ax.bar(positions, observed[:shown], color='#244e76', label='GPSS World')
        ax.step(positions, predicted[:shown], 'o-', color='#d06532', label=fit_label)
        ticks = positions[::max(1,(shown+10)//11)]
        ax.set_xticks(ticks, [
            '∞' if bucket_ids[i] == last_bin else f'{bucket_ids[i]*width:.1f}'.replace('.', ',')
            for i in ticks
        ])
        ax.legend()
        save(fig, out/'figures'/f'{case}_hist_{metric}.png')
    write_csv(out/'tables'/f'distribution_fit_{case}.csv', fits)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT/'results'/'uir1')
    parser.add_argument('--label', help='Manifest stem used by collect.py')
    parser.add_argument('--hist-case', help='Case ID in the collected histogram CSV')
    args = parser.parse_args()
    metadata = json.loads((args.out/'input_analysis.json').read_bytes())
    unit = 'с' if metadata['unit'].startswith('s ') else 'ед. времени'
    input_plot(args.out, unit)
    if args.label:
        comparisons(args.out, table(args.out/'tables'/f'form2_{args.label}.csv'), args.label, unit)
        if args.hist_case:
            distributions(args.out, args.label, args.hist_case, unit)


if __name__ == '__main__':
    main()
