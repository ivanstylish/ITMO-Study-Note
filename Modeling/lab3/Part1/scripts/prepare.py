"""Prepare GPSS World source and analytical references. No simulation is run here."""

import argparse
import csv
import hashlib
import json
import math
import random
import statistics as stats
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def gpss_number(value):
    return format(Decimal(str(value)), 'f') if isinstance(value, float) else str(value)


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def hyper(mean, cv, prob=None):
    if cv <= 1:
        raise ValueError('An H2 fit requires CV > 1')
    if prob is None:
        prob = (1 - math.sqrt((cv ** 2 - 1) / (cv ** 2 + 1))) / 2
    delta = (cv ** 2 - 1) / 2
    means = mean * (1 + math.sqrt(delta * (1 - prob) / prob)), mean * (1 - math.sqrt(delta * prob / (1 - prob)))
    if means[1] <= 0:
        raise ValueError('Both H2 means must be positive')
    return dict(kind='h2', p=prob, mean1=means[0], mean2=means[1])


def ks_distance(values, cdf):
    return max(max(i / len(values) - cdf(x), cdf(x) - (i - 1) / len(values))
               for i, x in enumerate(sorted(values), 1))


def preview_tests(values):
    rng = random.Random(31128)
    output = {}
    for kind in ('h2_balanced', 'exponential'):
        def fit(sample):
            mean = stats.mean(sample)
            cv = stats.stdev(sample) / mean
            if kind == 'h2_balanced' and cv > 1:
                h2 = hyper(mean, cv)
                return h2['p'], h2['mean1'], h2['mean2']
            return 1, mean, mean

        def distance(sample, params):
            p, m1, m2 = params
            return ks_distance(sample, lambda x: 1 - p * math.exp(-x / m1) - (1 - p) * math.exp(-x / m2))

        params = fit(values)
        observed = distance(values, params)
        exceed = 0
        for _ in range(1999):
            p, m1, m2 = params
            sample = [rng.expovariate(1 / (m1 if rng.random() < p else m2)) for _ in values]
            exceed += distance(sample, fit(sample)) >= observed
        output[kind] = dict(D=observed, bootstrap_p=(exceed + 1) / 2000)
    return output


def read_data(settings):
    source = ROOT / settings['source']
    original = source.read_bytes()
    ignored = []
    if settings['kind'] == 'uir1':
        previous = json.loads(original)
        values = previous['original']
        goodness = previous['ks_two_sample']
    else:
        lines = original.decode('utf-8-sig').splitlines()
        values = []
        last = max(i for i, line in enumerate(lines, 1) if line.strip())
        for i, line in enumerate(lines, 1):
            line = line.strip()
            if not line or (i == last and line == settings.get('ignored_footer')):
                ignored.append(dict(line=i, text=line))
                continue
            try:
                values.append(float(line.replace(',', '.')))
            except ValueError as error:
                raise ValueError(f'{source.name}, line {i}: expected a number') from error
        goodness = None
    if len(values) < 2 or any(not math.isfinite(x) or x <= 0 for x in values):
        raise ValueError('Expected at least two finite, positive intervals')
    mean = stats.mean(values)
    cv = stats.stdev(values) / mean
    fit = settings['fit']
    if fit['kind'] == 'h2_balanced':
        fit = hyper(mean, cv)
        if goodness is None:
            goodness = preview_tests(values)
    if fit['kind'] == 'h2':
        p, m1, m2 = (fit[k] for k in ('p', 'mean1', 'mean2'))
        if not (0 < p < 1 and m1 > 0 and m2 > 0):
            raise ValueError('Invalid H2 component parameters')
        if not math.isclose(p * m1 + (1 - p) * m2, mean, rel_tol=1e-7):
            raise ValueError('The fitted mean must equal the trace mean')
    return values, dict(source=settings['source'], sha256=hashlib.sha256(original).hexdigest(),
                        unit=settings['unit'], ignored=ignored, n=len(values), minimum=min(values),
                        maximum=max(values), mean=mean, variance=stats.variance(values),
                        sd=stats.stdev(values), cv=cv, fit=fit, goodness_of_fit=goodness)


def make_cases(config, a):
    cases = []
    k, e = (config['structure'][key] for key in ('servers', 'buffer'))
    n = config['comparison_size']
    ref_n = config['reference_size']

    def add(group, name, servers=k, buffer=e, flow='P', arrival=a, service='exp',
            rho=0.5, b=None, sizes=(n,), reps=None):
        b = rho * servers * arrival if b is None else b
        cases.append(dict(group=group, id=name, K=servers, E=buffer, flow=flow, a=arrival,
                          service=service, b=b, nu_b={'exp': 1, 'erl2': 2 ** -0.5, 'h2': 2, 'fixed': 0}[service],
                          rho=b / (servers * arrival), sizes=list(sizes),
                          reps=config['stability']['replications'] if reps is None else reps))

    add('smoke', 'smoke_loss', 1, 0, 'D', 1, 'fixed', b=2.4, sizes=(4,), reps=1)
    add('smoke', 'smoke_trace', flow='T', sizes=(10,), reps=1)
    add('smoke', 'smoke_fit', flow='A', sizes=(10,), reps=1)
    add('uir2', 'uir2', 3, 3, 'P', 2, b=10, sizes=(ref_n,))

    sizes = config['transition_sizes']
    for rho in sorted(set(config['transition_loads'] + config['comparison_loads'] + config['buffer_loads'])):
        tag = round(100 * rho)
        for flow in ('T', 'A', 'P'):
            add('transition', f'tr_a_{flow.lower()}_{tag}', flow=flow, rho=rho, sizes=sizes)
        if rho in config['transition_loads']:
            fixed_b = 0.5 * k * a
            add('transition', f'tr_b_p_{tag}', arrival=fixed_b / (rho * k), b=fixed_b, sizes=sizes)

    for rho in config['comparison_loads']:
        tag = round(100 * rho)
        for flow in ('T', 'A', 'P'):
            add('flow', f'flow_{flow.lower()}_{tag}', flow=flow, rho=rho)
        for law in ('exp', 'erl2', 'h2'):
            add('service', f'svc_{law}_{tag}', service=law, rho=rho)
        for count in (1, 2, 3):
            add('servers', f'k_a_{count}_{tag}', servers=count, b=rho * a)
            add('servers', f'k_b_{count}_{tag}', servers=count, arrival=a / math.sqrt(count), rho=rho)

    for rho in config['buffer_loads']:
        tag = round(100 * rho)
        caps = set(config['buffer_sizes'] + config['buffer_checks'].get(str(tag), []))
        for cap in sorted(caps):
            add('buffer', f'buf_{tag}_{cap}', buffer=cap, rho=rho)
        add('buffer', f'buf_{tag}_inf', buffer=-1, rho=rho)

    for rho in (0.5, 0.75):
        for law in ('exp', 'erl2', 'h2'):
            add('theory', f'theory_{law}_{round(100*rho)}', 1, -1, service=law, rho=rho, sizes=(ref_n,))
    return cases


def theory_references(cases):
    lab2 = json.loads((ROOT / '../../lab2/Calculation_data/results.json').read_bytes())['system1']
    reference = [dict(id='uir2', utilization=sum(lab2['busy']) / 3, w=lab2['W'], u=lab2['T'],
                      p_loss=lab2['loss'], Lq=lab2['L'], throughput=lab2['X'],
                      U1=lab2['busy'][0], U2=lab2['busy'][1], U3=lab2['busy'][2])]
    for case in cases:
        if case['group'] == 'theory':
            rho, b, cv = (case[key] for key in ('rho', 'b', 'nu_b'))
            w = rho * b * (1 + cv * cv) / (2 * (1 - rho))
            reference.append(dict(id=case['id'], utilization=rho, w=w, u=w+b, p_loss=0,
                                  Lq=w / case['a'], throughput=1 / case['a'], U1=rho, U2='', U3=''))
    return reference


def model_source(template, case, values, analysis, seeds):
    flow_codes = {'T': 1, 'A': 2, 'P': 3, 'D': 4}
    service_codes = {'exp': 1, 'erl2': 2, 'h2': 3, 'fixed': 4}
    trace = values if case['flow'] == 'T' else [1]
    scale = case['a'] / analysis['mean']
    svc = hyper(case['b'], 2)
    params = dict(Servers=case['K'], BufferCap=case['E'], MeanGap=case['a'], MeanSvc=case['b'],
                  FlowMode=flow_codes[case['flow']],
                  SvcMode=service_codes[case['service']], TraceLength=len(trace), TraceScale=scale,
                  SvcProb=svc['p'], SvcMeanOne=svc['mean1'], SvcMeanTwo=svc['mean2'])

    def num(value):
        # GPSS World 5.2.2 rejects decimal literals with over 15 significant digits.
        return format(Decimal(f'{value:.14g}'), 'f') if isinstance(value, float) else str(value)
    parameters = [f'{name} EQU {num(value)}' for name, value in params.items()]
    parameters.extend((f'TraceData MATRIX ,{len(trace)},1', 'TraceCursor MATRIX ,1,1'))
    parameters.extend(f'INITIAL MX$TraceData({i},1),{num(x)}' for i, x in enumerate(trace, 1))
    parameters.extend(f'INITIAL X${key},0' for key in ('Arrivals', 'Completed', 'Losses', 'ZeroWait'))
    fit = analysis['fit']
    if fit['kind'] == 'h2':
        gap = (f'IF (Uniform(2,0,1) < {num(fit["p"])}) THEN RETURN Exponential(1,0,{num(fit["mean1"]*scale)});\n'
               f'        RETURN Exponential(1,0,{num(fit["mean2"]*scale)});')
    elif fit['kind'] == 'exponential':
        gap = 'RETURN Exponential(1,0,MeanGap);'
    elif fit['kind'] == 'gamma' and fit['shape'] > 0:
        shape = fit['shape']
        gap = f'RETURN Gamma(1,0,{num(case["a"]/shape)},{num(shape)});'
    else:
        raise ValueError('Set fit.kind to h2, h2_balanced, exponential or gamma with positive shape')
    increments = [end - start for start, end in zip([0] + case['sizes'], case['sizes'])]
    if min(increments) < 1:
        raise ValueError('START totals must be strictly increasing positive integers')
    commands = ['RMULT ' + ','.join(map(str, seeds))] + [f'START {step}' for step in increments]
    return (template.replace('@@PARAMETERS@@', '\n'.join(parameters)).replace('@@FIT@@', '        '+gap)
            .replace('@@SERVER_CAP@@', str(case['K'])).replace('@@HIST_STEP@@', num(max(case['a'], case['b']) / 5))
            .replace('@@COMMANDS@@', '\n'.join(commands)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'config.json')
    parser.add_argument('--dataset', default='uir1')
    parser.add_argument('--group', choices=('smoke', 'uir2', 'transition', 'flow', 'service', 'buffer', 'servers', 'theory', 'all'))
    parser.add_argument('--case', help='Restrict GPSS output to one case ID')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8'))
    out = args.out or ROOT / 'results' / args.dataset
    values, analysis = read_data(config['datasets'][args.dataset])
    if not 2 <= config['stability']['replications'] <= 31:
        parser.error('Choose between 2 and 31 replications for Student confidence intervals')
    if config['structure']['servers'] not in (1, 2, 3) or config['structure']['buffer'] < 0:
        parser.error('The main study supports 1–3 servers and a finite, nonnegative buffer')
    cases = make_cases(config, analysis['mean'])
    form1 = [dict(Вариант=c['id'], Группа=c['group'], K=c['K'], E=c['E'],
                  **{'Вид потока': {'P': 'П', 'T': 'Т', 'A': 'А', 'D': 'Д'}[c['flow']],
                     'a': c['a'], 'b': c['b'], 'КВ': c['nu_b'], 'ρ': c['rho'],
                     'Закон обслуживания': c['service'], 'План START (итого)': '/'.join(map(str, c['sizes'])),
                     'Повторы': c['reps']}) for c in cases]
    out.mkdir(parents=True, exist_ok=True)
    (out / 'numbers.txt').write_text(''.join(gpss_number(x)+'\n' for x in values), encoding='ascii', newline='\r\n')
    write_json(out / 'input_analysis.json', analysis)
    write_csv(out / 'tables' / 'form1.csv', form1)
    write_csv(out / 'tables' / 'analytical_reference.csv', theory_references(cases))
    if args.group or args.case:
        h2 = hyper(1, 2)
        m1, m2, prob = h2['mean1'], h2['mean2'], h2['p']
        assert math.isclose(prob*m1 + (1-prob)*m2, 1)
        assert math.isclose(2*(prob*m1*m1 + (1-prob)*m2*m2)-1, 4)
        template = (ROOT / 'models/smo_GGKE.template.txt').read_text(encoding='ascii')
        runs = []
        for case in cases:
            if args.group not in (None, 'all', case['group']) or args.case not in (None, case['id']):
                continue
            for r in range(case['reps']):
                seeds = [seed + r*config['seed_stride'] for seed in config['seed_base']]
                run = f'{case["id"]}_r{r+1:02}'
                path = out / 'runs' / run
                path.mkdir(parents=True, exist_ok=True)
                source = model_source(template, case, values, analysis, seeds)
                code = int(hashlib.sha256(source.encode('ascii')).hexdigest()[:7], 16)
                source = (f'RunCode EQU {code}\n' + source).replace('\n', '\r\n').encode('ascii')
                (path / f'{run}.txt').write_bytes(source)
                runs.append(dict(**case, run=run, seeds=seeds, code=code, model_sha256=hashlib.sha256(source).hexdigest()))
        if not runs:
            parser.error('No matching GPSS cases')
        name = args.case or args.group
        write_json(out / 'runs' / f'{name}.json', dict(dataset=args.dataset, source_sha256=analysis['sha256'],
                   stability=config['stability'], runs=runs))
        print(f'{len(runs)} GPSS World source files in {out / "runs"}')
    print(f'{args.dataset}: {len(values)} gaps, mean = {analysis["mean"]:.8f}; {len(cases)} planned cases')


if __name__ == '__main__':
    main()
