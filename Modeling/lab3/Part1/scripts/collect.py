"""Validate and summarize exported GPSS World Standard Reports."""

import argparse
import csv
import hashlib
import json
import math
import re
import statistics as stats
from collections import defaultdict
from pathlib import Path

from prepare import ROOT, write_csv

T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228,
       2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086,
       2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042)
NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?'


def read_report(path, run, n):
    raw = path.read_bytes()
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        document = raw.decode('utf-16')
    else:
        document = raw.decode('utf-8-sig', errors='replace')
    lines = [line.upper().split() for line in document.splitlines() if line.strip()]
    if not any(line[:5] == ['GPSS', 'WORLD', 'SIMULATION', 'REPORT', '-'] and
               len(line) > 5 and line[5].split('.')[0] == run['run'].upper() for line in lines):
        raise ValueError(f'{path.name}: expected the Standard Report for {run["run"]}')

    def row(key, after=None, optional=False):
        start = next(i for i, line in enumerate(lines) if line[:len(key if after is None else after)] == (key if after is None else after))
        if after is None:
            return lines[start + 1]
        found = next((line for line in lines[start + 1:] if line[:len(key)] == key), None)
        if found is None and not optional:
            raise ValueError(f'{path.name}: missing {key}')
        return found

    elapsed = row(['START', 'TIME', 'END', 'TIME'])
    start, elapsed = map(float, elapsed[:2])
    if start != 0 or elapsed <= 0:
        raise ValueError(f'{path.name}: expected cumulative statistics from time zero')
    for name, expected in [('RUNCODE', run['code']), ('SERVERS', run['K']), ('BUFFERCAP', run['E']), ('MEANGAP', run['a']), ('MEANSVC', run['b'])]:
        observed = float(row([name], ['NAME', 'VALUE'])[1])
        if not math.isclose(observed, expected, abs_tol=0.00051, rel_tol=0):
            raise ValueError(f'{path.name}: {name} differs from the manifest')
    arrivals, served, lost, zero = (int(float(row([key], ['SAVEVALUE', 'RETRY', 'VALUE'])[2]))
                                    for key in ('ARRIVALS', 'COMPLETED', 'LOSSES', 'ZEROWAIT'))
    slots = row(['SLOTS'], ['STORAGE', 'CAP.'])
    capacity, free, _, busy_max = map(int, slots[1:5])
    util = float(slots[8])
    # The queue section precedes Storage. It can be omitted when never entered.
    queue = None
    if any(line[:2] == ['QUEUE', 'MAX'] for line in lines):
        queue = row(['WAITING'], ['QUEUE', 'MAX'], optional=True)
    qmax, current_q, lq = (int(queue[1]), int(queue[2]), float(queue[5])) if queue else (0, 0, 0.0)
    # LEAVE can grant a slot before the woken transaction reaches DEPART.
    delayed = int(slots[10])
    remaining = capacity - free + delayed
    if served + lost != n or arrivals != n + remaining or not (0 <= lost <= n and 0 <= zero <= served):
        raise ValueError(f'{path.name}: job accounting failed for N={n}')
    if capacity != run['K'] or not 0 <= capacity-free <= busy_max <= capacity or not 0 <= util <= 1:
        raise ValueError(f'{path.name}: invalid server occupancy')
    if not (0 <= delayed <= current_q <= qmax and current_q-delayed <= capacity-free) or (
            run['E'] >= 0 and (qmax > run['E'] or lq > run['E'])):
        raise ValueError(f'{path.name}: waiting buffer exceeded')
    if run['E'] == -1 and lost:
        raise ValueError(f'{path.name}: an unlimited queue cannot reject arrivals')

    moments = {}
    hist = []
    if served:
        for table, key in [('WAITHIST', 'w'), ('STAYHIST', 'u'), ('SVCHIST', 'svc')]:
            record = row([table], ['TABLE', 'MEAN'])
            moments[key], moments['sd_' + key] = map(float, record[1:3])
            index = lines.index(record)
            for line in lines[index + 1:]:
                match = re.fullmatch(rf'(.+?)\s+(\d+)\s+({NUMBER})\s*%?', ' '.join(line))
                if not match or not re.search(r'[-<>*]', match[1]):
                    break
                hist.append(dict(table=key, interval=match[1], frequency=int(match[2])))
        if not 0 <= moments['w'] <= moments['u'] or abs(moments['u'] - moments['w'] - moments['svc']) > 0.002:
            raise ValueError(f'{path.name}: invalid wait/stay/service moments')
        if any(moments['sd_'+key] < 0 for key in ('w', 'u', 'svc')):
            raise ValueError(f'{path.name}: negative SD')
        for key in ('w', 'u', 'svc'):
            if sum(h['frequency'] for h in hist if h['table'] == key) != served:
                raise ValueError(f'{path.name}: incomplete histogram for {key}')
    else:
        moments = dict.fromkeys(('w', 'u', 'svc', 'sd_w', 'sd_u', 'sd_svc'))

    per_server = {}
    for i, suffix in enumerate(('ONE', 'TWO', 'THREE'), 1):
        facility = row(['DESK'+suffix], ['FACILITY', 'ENTRIES'], optional=True) if any(
            line[:2] == ['FACILITY', 'ENTRIES'] for line in lines) else None
        per_server[f'U{i}'] = (float(facility[2]) if facility else 0.0) if i <= capacity else None
    if abs(sum(value for value in per_server.values() if value is not None) / capacity - util) > 0.0011:
        raise ValueError(f'{path.name}: facility and pool utilization differ')
    if run['id'] == 'smoke_loss' and (arrivals, served, lost, remaining, elapsed, moments['w'], moments['u']) != (5, 1, 3, 1, 5, 0, 2.4):
        raise ValueError(f'{path.name}: deterministic smoke expectations failed')
    result = dict(id=run['id'], run=run['run'], group=run['group'], N=n, K=run['K'], E=run['E'],
                  flow=run['flow'], a=run['a'], b=run['b'], nu_b=run['nu_b'], rho=run['rho'],
                  service=run['service'], arrivals=arrivals, served=served, lost=lost, remaining=remaining,
                  completed_time=elapsed, qmax=qmax, busy_max=busy_max, Lq=lq, utilization=util,
                  throughput=served/elapsed, p_loss=lost/n, p_loss_arrivals=lost/arrivals, zero_wait=zero,
                  **per_server, **moments, report=str(path), report_sha256=hashlib.sha256(raw).hexdigest())
    for row_hist in hist:
        row_hist.update(run=run['run'], id=run['id'], N=n)
    return result, hist


def summarize(rows, criteria):
    by_case_size = defaultdict(list)
    for row in rows:
        by_case_size[row['id'], row['N']].append(row)
    summary = []
    previous = {}
    for (case, n), samples in sorted(by_case_size.items()):
        first = samples[0]
        group = {k: first[k] for k in ('group', 'id', 'K', 'E', 'flow', 'a', 'b', 'nu_b', 'rho', 'service')}
        group.update(N=n, replications=len(samples), lost=sum(s['lost'] for s in samples),
                     served=sum(s['served'] for s in samples), max_queue=max(s['qmax'] for s in samples))
        for metric in ('p_loss', 'p_loss_arrivals', 'Lq', 'utilization', 'U1', 'U2', 'U3', 'throughput', 'w', 'u', 'svc', 'sd_w', 'sd_u', 'sd_svc'):
            xs = [s[metric] for s in samples if s[metric] is not None]
            group[metric] = stats.mean(xs) if xs else None
            if metric in ('p_loss', 'utilization', 'w', 'u'):
                group[f'{metric}_ci_half'] = (T95[len(xs)-2] * stats.stdev(xs)/math.sqrt(len(xs))) if len(xs) >= 2 else None
        for key in ('w', 'u', 'svc'):
            count = group['served']
            if count:
                pooled_mean = sum(s['served'] * s[key] for s in samples if s['served']) / count
                ss = sum((s['served'] - 1) * s['sd_'+key] ** 2 + s['served'] * (s[key]-pooled_mean)**2
                         for s in samples if s['served'])
                group['sd_'+key] = math.sqrt(ss / (count - 1)) if count > 1 else 0
                group['cv_'+key] = group['sd_'+key] / pooled_mean if pooled_mean else None
            else:
                group['cv_'+key] = None
        group['p0_wait'] = sum(s['zero_wait'] for s in samples)/group['served'] if group['served'] else None
        group['w_over_b'] = group['w']/group['b'] if group['w'] is not None else None
        group['u_over_b'] = group['u']/group['b'] if group['u'] is not None else None
        prev = previous.get(case, {})
        for key in ('p_loss', 'w', 'u'):
            group[f'delta_{key}_pct'] = (100*abs(group[key]-prev[key])/abs(prev[key])
                                         if prev.get(key) and group[key] is not None else None)
        group['w_ci_pct'] = 100*group['w_ci_half']/group['w'] if group['w_ci_half'] is not None and group['w'] else None
        group['w_ci_low'] = max(0.0, group['w'] - group['w_ci_half']) if group['w_ci_half'] is not None else None
        group['w_ci_high'] = group['w'] + group['w_ci_half'] if group['w_ci_half'] is not None else None
        group['stable_step'] = False
        if prev and len(samples) == prev['replications'] == criteria['replications']:
            floors = dict(utilization=criteria['absolute_utilization'], p_loss=criteria['absolute_loss'],
                          w=criteria['absolute_time_fraction_of_a']*first['a'], u=criteria['absolute_time_fraction_of_a']*first['a'])
            group['stable_step'] = all(group[key] is not None and prev[key] is not None and
                group[f'{key}_ci_half'] is not None and
                abs(group[key]-prev[key]) <= max(floor, criteria['relative_change']*abs(prev[key])) and
                group[f'{key}_ci_half'] <= max(floor, criteria['relative_ci']*abs(group[key]))
                for key, floor in floors.items())
        previous[case] = group
        summary.append(group)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path, help='results/<dataset>/runs/<group>.json')
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_bytes())
    out = args.manifest.parent.parent
    label = args.manifest.stem
    rows, hist, missing = [], [], []
    for run in manifest['runs']:
        source = args.manifest.parent / run['run'] / (run['run']+'.txt')
        if hashlib.sha256(source.read_bytes()).hexdigest() != run['model_sha256']:
            raise ValueError(f'Source changed after preparation: {source}')
        for n in run['sizes']:
            path = out / 'reports' / run['run'] / f'n{n}.txt'
            if not path.is_file():
                missing.append(f'{run["run"]}/n{n}.txt')
                continue
            result, bins = read_report(path, run, n)
            rows.append(result)
            hist.extend(bins)
    if missing:
        print(f'{len(missing)} missing Standard Reports. First: {missing[0]}')
        raise SystemExit(1)
    table = out / 'tables'
    write_csv(table / f'runs_{label}.csv', rows)
    if hist:
        write_csv(table / f'histograms_{label}.csv', hist)
    summary = summarize(rows, manifest['stability'])
    write_csv(table / f'form2_{label}.csv', summary)
    form2 = {
        'Вариант': 'id', 'K': 'K', 'E': 'E', 'Поток': 'flow', 'a': 'a', 'b': 'b', 'КВ': 'nu_b',
        'Заявок на репликацию': 'N', 'Репликаций': 'replications', 'Потери (сумма)': 'lost',
        'Вероятность потери': 'p_loss', 'П (%)': 'delta_p_loss_pct', 'Длина очереди': 'Lq',
        'Загрузка': 'utilization', 'Ср. вр. ожид.': 'w', 'О (%)': 'delta_w_pct', 'СКО вр. ожид.': 'sd_w',
        'Дов. инт. (полуширина)': 'w_ci_half', 'Д (%)': 'w_ci_pct', 'Ср. вр. пребывания': 'u',
        'СКО вр. пребывания': 'sd_u', 'Дов. инт. пребывания (полуширина)': 'u_ci_half',
        'КВ ожидания': 'cv_w', 'КВ пребывания': 'cv_u', 'Доля нулевых ожиданий': 'p0_wait'
    }
    write_csv(table / f'Форма_2_{label}.csv', [
        {label_ru: ({'T': 'Т', 'A': 'А', 'P': 'П', 'D': 'Д'}[r[key]] if key == 'flow' else r[key])
         for label_ru, key in form2.items()} for r in summary])
    if any(r['group'] == 'transition' for r in summary):
        stability = []
        required = manifest['stability']['consecutive_sizes']
        for case in sorted({r['id'] for r in summary if r['group'] == 'transition'}):
            series = [r for r in summary if r['id'] == case]
            # Require that all subsequent scheduled checkpoints retain stability.
            suffix = next((i for i in range(len(series)) if len(series)-i >= required and
                           all(r['stable_step'] for r in series[i:])), None)
            if suffix is not None:
                stability.append(dict(id=case, N_transition_upper=series[suffix]['N'],
                                      N_recommended=series[suffix+required-1]['N']))
            else:
                stability.append(dict(id=case, N_transition_upper=None, N_recommended=None))
        write_csv(table / f'stability_{label}.csv', stability)
    if any(r['group'] == 'buffer' for r in summary):
        buffers = []
        for unbounded in (r for r in summary if r['group'] == 'buffer' and r['E'] == -1):
            peak = unbounded['max_queue']
            finite = {r['E']: r for r in summary if r['group'] == 'buffer' and r['rho'] == unbounded['rho'] and r['E'] >= 0}
            confirmed = peak in finite and finite[peak]['lost'] == 0 and (peak == 0 or
                        (peak-1 in finite and finite[peak-1]['lost'] > 0))
            buffers.append(dict(rho=unbounded['rho'], N=unbounded['N'], E_candidate=peak,
                                E_check_lower=peak-1 if peak else None, confirmed=confirmed))
        if buffers:
            write_csv(table / f'buffer_{label}.csv', buffers)
    reference = {r['id']: r for r in csv.DictReader((table/'analytical_reference.csv').open(encoding='utf-8-sig'))}
    differences = []
    for result in summary:
        for metric, ref in reference.get(result['id'], {}).items():
            if metric == 'U':
                metric = 'utilization'  # Support existing analytical CSVs prepared before this spelling.
            if metric == 'id' or not ref or result[metric] is None:
                continue
            value = float(ref)
            error = abs(result[metric]-value)
            differences.append(dict(id=result['id'], metric=metric, reference=value, GPSS=result[metric],
                                    absolute_error=error, relative_error_pct=100*error/abs(value) if value else None))
    if differences:
        write_csv(table / f'comparison_{label}.csv', differences)
    print(f'Validated {len(rows)} GPSS reports. Tables: {table}')


if __name__ == '__main__':
    main()
