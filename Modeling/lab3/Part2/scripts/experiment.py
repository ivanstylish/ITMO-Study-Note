"""Prepare GPSS World model objects and compute independent queueing formulas."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT.parent/'Part1/scripts'))
from run_gpss import model_object

B = (10, 12, 15.5, 25)
K = (1, 1, 2, 2)
P = ((0, 1, 0, 0, 0), (.2, 0, .5, .1, .2), (0, 1, 0, 0, 0),
     (0, 1, 0, 0, 0), (0, 1, 0, 0, 0))
VISITS = (1/P[1][0], *(p/P[1][0] for p in P[1][2:]))
assert all(math.isclose(sum(row), 1) for row in P)
assert all(math.isclose(sum((1, *VISITS)[i]*P[i][j] for i in range(5)), (1, *VISITS)[j])
           for j in range(5))
DEMAND = tuple(v*b for v,b in zip(VISITS,B))
CAPACITY = min(k/d for k,d in zip(K,DEMAND))

TEMPLATE = (ROOT/'models/network.template.txt').read_text(encoding='ascii')
HEADER = (ROOT.parent/'smo GGKE.gps').read_bytes().split(b'{\\rtf', 1)[0]
STAGES = ('pilot', 'closed', 'closed_followup', 'open', 'open_extended')
M_MATCH = (2, 4, 6)
OPEN_GRID = (.016, .017, .018, .019)
OPEN_VARIATION = (.018, .019)


def exact_closed(m, k=K, b=B):
    demands = [v*bi for v,bi in zip(VISITS,b)]
    scale = max(demands)
    weights = []
    for di,ki in zip(demands,k):
        terms = [1.]
        for n in range(1,m+1):
            terms.append(terms[-1] * di / (scale*min(n,ki)))
        weights.append(terms)
    g, n1, n2, n3, n4, busy = [0.]*(m+1), 0., 0., 0., 0., [0.]*4
    for total in (m-1, m):
        for i in range(total+1):
            for j in range(total-i+1):
                for ell in range(total-i-j+1):
                    last = total-i-j-ell
                    population = (i,j,ell,last)
                    weight = math.prod(w[n] for w,n in zip(weights,population))
                    g[total] += weight
                    if total == m:
                        n1 += i*weight
                        n2 += j*weight
                        n3 += ell*weight
                        n4 += last*weight
                        for ix,(n,ki) in enumerate(zip(population,k)):
                            busy[ix] += min(n,ki)*weight
    x = g[m-1]/g[m]/scale
    averages = tuple(n/g[m] for n in (n1,n2,n3,n4))
    util = tuple(a/g[m]/ki for a,ki in zip(busy,k))
    return {'X':x,'T':m/x,'W':m/x-sum(demands),'U':util,'N':averages}


def exact_open(rate):
    if not 0 < rate < CAPACITY:
        raise ValueError('The baseline open network requires lambda strictly below capacity.')
    d = []
    for v,k,b in zip(VISITS,K,B):
        a = rate*v*b
        rho = a/k
        term = a**k/math.factorial(k)/(1-rho)
        delay = term/(sum(a**n/math.factorial(n) for n in range(k)) + term)
        w = delay*b/(k-a)
        d.append((rho,w,w+b))
    return {'X':rate,'W':sum(v*row[1] for v,row in zip(VISITS,d)),
            'T':sum(v*row[2] for v,row in zip(VISITS,d)), 'U':[row[0] for row in d]}


def row(id, group, m=0, rate=0., service=1, arrival=1, k1=1, b1=10):
    if not m and not 0 < rate < CAPACITY:
        raise ValueError(f'{id}: unstable or missing input rate')
    return dict(id=id, group=group, M=m, rate=rate, service=service, arrival=arrival, K1=k1, b1=b1)


def read_list(path):
    with path.open(encoding='utf-8-sig',newline='') as src:
        return list(csv.DictReader(src))


def prior(path):
    return {r['id']:r for r in read_list(path)}


def planned(stage, base):
    if stage == 'pilot':
        return [row('p_m01','pilot',m=1), row('p_m08','pilot',m=8),
                row('p_hi','pilot',rate=.019),row('p_det','pilot',rate=.018,service=3,arrival=2)]
    if stage == 'closed':
        return [row(f'c_m{m:02}','closed',m=m) for m in range(1,17)]

    analysis = json.loads((base/'critical.json').read_bytes())
    m_star = analysis['M_star']
    if stage == 'closed_followup':
        cases = [row('b_fast','bottleneck',m=m_star,b1=5), row('b_two','bottleneck',m=m_star,k1=2)]
        for m in sorted({1,2,3,4,6,m_star,m_star+3}):
            for service,name in [(2,'erl'),(3,'hyp')]:
                cases.append(row(f'c_{name}{m:02}','closed_service',m=m,service=service))
        return cases

    if stage == 'open_extended':
        runs = json.loads((base/'runs/open.json').read_bytes())['runs']
        chosen = [r for r in runs if r['rep'] == 1 and r['rate'] >= .0185]
        return [{k:v for k,v in r.items() if k in ('id','group','M','rate','service','arrival','K1','b1','match')}
                for r in chosen]
    summary = prior(base/'summary.csv')
    cases = [row(f'o_l{round(rate*1000):02}', 'open_load', rate=rate) for rate in OPEN_GRID]
    for m in M_MATCH:
        for service,stem,key in ((1,'c_m','exp'),(2,'c_erl','erl'),(3,'c_hyp','hyp')):
            closed_id = f'{stem}{m:02}'
            rate = float(summary[closed_id]['X'])
            assert rate < CAPACITY
            case = row(f'o_{key}{m:02}', 'matched',rate=rate,service=service)
            cases.append({**case, 'match':closed_id})
    for rate in OPEN_VARIATION:
        for service,name in [(1,'exp'),(2,'erl'),(3,'hyp')]:
            for arrival,prefix in [(1,'poi'),(2,'det')]:
                if service == arrival == 1:
                    continue  # The Poisson/exponential result is already in the load study.
                cases.append(row(f'{prefix}_{name}{round(rate*1000):02}', 'open_variation',
                                 rate=rate,service=service,arrival=arrival))
    return cases


def source(case, seeds):
    substitutions = {
        'M':case['M'], 'LAMBDA':f'{case["rate"]:.14g}',
        'GAP':f'{1/case["rate"]:.14g}' if case['rate'] else '0',
        'ARRIVAL':case['arrival'], 'SERVICE':case['service'], 'K1':case['K1'], 'B1':case['b1'],
        'WARM':case['warm'], 'DURATION':case['duration'], 'WIDTH':case['bin'],
        'ENTRY':'NewJobs   GENERATE 0,,,Population' if case['M'] else 'NewJobs   GENERATE (GetGap())',
        'EXIT':'CycleNext TRANSFER ,Cycle' if case['M'] else 'CycleNext TERMINATE 0',
        'SEEDS':'RMULT '+','.join(str(s) for s in seeds),
    }
    data = TEMPLATE
    for name,value in substitutions.items():
        data = data.replace(f'@@{name}@@', str(value))
    return data.replace('\n','\r\n').encode('ascii')


def prepare(stage, base, cases):
    runs = []
    for case in cases:
        pilot = stage == 'pilot'
        case.update(warm=50000 if pilot else 160000, duration=150000 if pilot else 2400000,
                    bin=(60 if case['rate'] >= .0185 else 30) if case['rate'] else 15)
        if stage == 'open_extended':
            rate = case['rate']
            if rate > .0195:
                case.update(warm=2000000,duration=40000000,bin=240)
            elif rate > .019:
                case.update(warm=1000000,duration=25000000,bin=170)
            elif rate == .019:
                case.update(warm=500000,duration=18000000,bin=90)
            else:
                case.update(warm=400000,duration=10000000,bin=65)
        for rep in range(1, (1 if pilot else 4)+1):
            suffix = '_long' if stage == 'open_extended' else ''
            name = f'{case["id"]}{suffix}_r{rep:02}'
            seed_values = [10103+19007*(rep-1)+12011*j for j in range(7)]
            content = source(case,seed_values) + b'START 1,NP\r\nRESET\r\nSTART 1\r\n'
            path = base/'runs'/name/f'{name}.txt'
            existing = base/'reports'/name/'n1.txt'
            if existing.exists() and path.read_bytes() != content:
                raise ValueError(f'{name}: stale GPSS report for the changed input')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            runs.append(dict(case,run=name, rep=rep, seeds=seed_values, sizes=[1],
                             model_sha256=hashlib.sha256(content).hexdigest()))
    (base/'runs'/f'{stage}.json').write_text(json.dumps({'runs':runs},indent=2),encoding='utf-8')
    print(f'{stage}: {len(cases)} cases, {len(runs)} GPSS model files')


def save_demo_models(base):
    m = json.loads((base/'critical.json').read_bytes())['M_star']
    for name,run in [('closed_network',f'c_m{m:02}_r01'),('open_network','o_l18_r01')]:
        commands = b'START 1,NP\r\nRESET\r\nSTART 1\r\n'
        data = (base/'runs'/run/f'{run}.txt').read_bytes()
        assert data.endswith(commands), run
        (ROOT/'models'/f'{name}.gps').write_bytes(model_object(HEADER,data.removesuffix(commands)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=(*STAGES,'models'))
    parser.add_argument('--out', type=Path, default=ROOT/'results')
    p = parser.parse_args()
    if p.stage == 'models':
        save_demo_models(p.out)
    else:
        prepare(p.stage,p.out,planned(p.stage,p.out))


if __name__ == '__main__':
    main()
