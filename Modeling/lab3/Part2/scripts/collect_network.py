"""Read real GPSS Standard Reports and validate the network measurement window."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import re
import statistics as stat

from experiment import ROOT, K, VISITS, CAPACITY, exact_closed, exact_open, STAGES
from collect import T95
from prepare import write_csv
from run_gpss import report_text

NODES = ('ONE','TWO','THREE','FOUR')
TABLES = ('WNETWORK','TNETWORK', *(kind+node for node in NODES for kind in ('W','T')), 'STWO')
BIN = re.compile(r'^([_+\-\d.]+)\s*-\s*([_+\-\d.]+)\s+(\d+)\s+([\d.]+)%?$')


def read_report(path, case):
    raw = path.read_bytes()
    gpr = path.with_suffix('.gpr')
    if gpr.exists() and report_text(gpr.read_bytes()) != raw.decode('utf-8').replace('\r\n','\n'):
        raise ValueError(f'{path}: text differs from the GPSS report object')
    lines = [ln.strip().upper() for ln in raw.decode('utf-8-sig').splitlines() if ln.strip()]
    if not lines[0].startswith(f'GPSS WORLD SIMULATION REPORT - {case["run"].upper()}.'):
        raise ValueError(f'{path}: wrong run.')

    def after(prefix):
        return next(i+1 for i,s in enumerate(lines) if s.split()[:len(prefix)] == list(prefix))

    start, end, blocks, _, pools = lines[after(('START','TIME','END','TIME'))].split()[:5]
    start,end = float(start),float(end)
    delta = end-start
    assert (start,delta,int(pools)) == (case['warm'],case['duration'],4), path
    assert 0 < int(blocks) <= 150, path

    def section(header,next_header):
        return {tokens[0]: tokens[1:] for ln in lines[after(header):after(next_header)-1]
                if (tokens := ln.split())}

    names = section(('NAME','VALUE'),('LABEL','LOC','BLOCK','TYPE'))
    report_params = {'POPULATION':case['M'], 'MEANGAP':1/case['rate'] if case['rate'] else 0,
                     'SERVICEMODE':case['service'], 'ARRIVALMODE':case['arrival'],
                     'MEANONE':case['b1'], 'MEANTWO':12, 'MEANTHREE':15.5, 'MEANFOUR':25,
                     'WARMTIME':case['warm'], 'SAMPLETIME':case['duration']}
    for name,value in report_params.items():
        assert math.isclose(float(names[name][0]),value,abs_tol=.000501,rel_tol=0), (path,name)

    block = section(('LABEL','LOC','BLOCK','TYPE'),('QUEUE','MAX','CONT.'))
    queue = section(('QUEUE','MAX','CONT.'),('STORAGE','CAP.'))
    pool = section(('STORAGE','CAP.'),('TABLE','MEAN'))
    sv = {p[0]:round(float(p[2])) for ln in lines[after(('SAVEVALUE','RETRY','VALUE')):]
          if len(p:=ln.split()) == 3}
    cycles = sv['JOBSOUT']-sv['WARMOUT']
    arrivals = sv['JOBSIN']-sv['WARMIN']
    init,final = sv['INITN'],sv['FINALN']
    assert cycles > 0 and cycles == int(block['CYCLEEND'][2]), path
    assert final == int(queue['WHOLE'][1]), path
    if case['M']:
        assert init == final == sv['JOBSIN'] == case['M'] and arrivals == 0, path
    else:
        assert init+arrivals == cycles+final, path

    start_tables = after(('TABLE','MEAN'))
    measures = {}
    for name in TABLES:
        i = next(i for i in range(start_tables,len(lines)) if lines[i].split()[0] == name)
        _,mean,sd,*_ = lines[i].split()
        hist = Counter()
        for ln in lines[i+1:]:
            if not (match := BIN.fullmatch(ln)):
                break
            low,high,n,_ = match.groups()
            hist[(float(low) if low != '_' else -math.inf,
                  float(high) if high != '_' else math.inf)] += int(n)
        assert hist, (path,name)
        measures[name] = dict(mean=float(mean), sd=float(sd), n=sum(hist.values()), hist=hist)

    assert measures['WNETWORK']['n'] == measures['TNETWORK']['n'], path
    assert 0 <= cycles-measures['WNETWORK']['n'] <= init, (path,cycles,init,measures['WNETWORK']['n'])
    result = {key:value for key,value in case.items() if key not in ('seeds','sizes','model_sha256')}
    result.setdefault('match', '')
    result.update(start=start, stop=end, blocks=int(blocks), in_count=arrivals, out_count=cycles,
                  N_start=init, N_end=final, X=cycles/delta, N=float(queue['WHOLE'][4]),
                  max_N=int(queue['WHOLE'][0]), report_sha256=hashlib.sha256(raw).hexdigest())
    stock = 0
    routed = [int(block[x][2]) for x in ('TOZERO','TOTWO','TOTHREE','NODEFOUR')]
    assert routed[0] == cycles and int(block['DONEONE'][2]) == sum(routed), path
    for i,node in enumerate(NODES,1):
        st,ln = pool['POOL'+node],queue['LINE'+node]
        cap,rem = map(int,st[:2])
        util = float(st[7])
        lq = float(ln[4])
        done = int(block['DONE'+node][2])
        assert cap == (case['K1'], *K[1:])[i-1] and 0 <= util <= 1, path
        assert 0 <= done-measures['W'+node]['n'] <= init and measures['W'+node]['n']==measures['T'+node]['n'], path
        assert measures['W'+node]['mean'] < measures['T'+node]['mean'], path
        assert int(st[9]) <= int(ln[1]), path
        stock += cap-rem+int(st[9])
        result.update({f'U{i}':util, f'Q{i}':lq, f'N{i}':lq+float(st[6]), f'X{i}':done/delta,
                       f'V{i}':done/cycles, f'W{i}':measures['W'+node]['mean'],
                       f'T{i}':measures['T'+node]['mean'], f'routes{i-1}':routed[i-1]})
    assert stock == final and abs(sum(result[f'N{i}'] for i in range(1,5))-result['N']) <= .005, (path,stock,final)
    assert measures['STWO']['n'] == measures['WTWO']['n'], path
    assert abs(measures['TTWO']['mean']-measures['WTWO']['mean']-measures['STWO']['mean']) <= .002, path
    for name,key in [('WNETWORK','W'),('TNETWORK','T'),('STWO','S2')]:
        result[key] = measures[name]['mean']
    assert result['W'] < result['T'] and (not case['M'] or result['N']==case['M']), path
    result['little_pct'] = (result['X']*result['T']/result['N']-1)*100
    result['Q'] = sum(result[f'Q{i}'] for i in range(1,5))
    result['U'] = sum(k*result[f'U{i}'] for i,k in enumerate((case['K1'], *K[1:]),1))/sum((case['K1'], *K[1:]))
    result['routed'] = sum(routed)
    return result,measures


def mean_ci(values):
    value = stat.mean(values)
    return value, T95[len(values)-2]*stat.stdev(values)/math.sqrt(len(values)) if len(values)>1 else 0.


def summarize(rows):
    case_results, tables, bins = [], [], []
    groups = defaultdict(list)
    for row in rows:
        groups[row[0]['id']].append(row)
    stats_keys = ('X','W','T','N','Q','U','S2','little_pct',*(metric+str(i)
                 for i in range(1,5) for metric in ('Q','N','U','X','V','W','T')))
    for case,samples in groups.items():
        first = samples[0][0]
        result = {k:first.get(k,'') for k in ('id','group','M','rate','service','arrival','K1','b1','warm','duration','match')}
        result['reps'] = len(samples)
        result['cycles'] = sum(run['out_count'] for run,_ in samples)
        result['inputs'] = sum(run['in_count'] for run,_ in samples)
        for key in stats_keys:
            result[key],result[f'{key}_ci'] = mean_ci([run[key] for run,_ in samples])
        result['rho1_nominal'] = (first['rate'] or result['X'])*VISITS[0]*first['b1']/first['K1']
        capacity = min(first['K1']/(VISITS[0]*first['b1']), *(ki/(vi*bi) for ki,vi,bi in zip(K[1:],VISITS[1:],(12,15.5,25))))
        result['capacity'] = capacity
        theory = None
        if first['service'] == 1:
            if first['M']:
                theory = exact_closed(first['M'],(first['K1'], *K[1:]),(first['b1'],12,15.5,25))
            elif first['arrival'] == 1:
                theory = exact_open(first['rate'])
        for key in ('X','W','T'):
            result['exact_'+key] = theory[key] if theory else ''
        result['T_error_pct'] = 100*(result['T']/theory['T']-1) if theory else ''
        for name in TABLES:
            populations = [m[name] for _,m in samples]
            n = sum(m['n'] for m in populations)
            avg = sum(m['n']*m['mean'] for m in populations)/n
            sd = math.sqrt(sum((m['n']-1)*m['sd']**2+m['n']*(m['mean']-avg)**2 for m in populations)/(n-1))
            hist = sum((m['hist'] for m in populations),Counter())
            p0 = hist[-math.inf,0.]/n
            tables.append(dict(id=case,table=name,n=n,mean=avg,sd=sd,cv=sd/avg if avg else 0,p0=p0))
            bins.extend(dict(id=case,table=name,lower=low,upper=high,count=number)
                        for (low,high),number in sorted(hist.items()))
            if name == 'STWO':
                result['CV_service2'] = sd/avg
            if name in ('WNETWORK','TNETWORK','WTWO','TTWO','WONE','TONE'):
                result[f'CV_{name}'] = sd/avg if avg else 0
        case_results.append(result)
    return case_results,tables,bins


def critical(summary):
    rows = sorted((s for s in summary if s['group']=='closed'),key=lambda s:s['M'])
    tol = .02
    lookahead = 3
    candidates = []
    for i,active in enumerate(rows[:-lookahead]):
        changes = [abs(right['X']/left['X']-1) for left,right in zip(rows[i:i+lookahead],rows[i+1:i+lookahead+1])]
        band = [abs(item['X']/CAPACITY-1) for item in rows[i:]]
        if max(changes) <= tol and max(band) <= tol:
            candidates.append((active['M'],changes))
    if not candidates:
        raise ValueError('The experimental population range has not yet confirmed a 2% plateau.')
    return dict(M_star=candidates[0][0],tolerance=tol,lookahead=lookahead,
                changes=candidates[0][1],upper=CAPACITY,confirmed_through=rows[-1]['M'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',default=ROOT/'results',type=type(ROOT))
    p.add_argument('--stages',nargs='+',choices=STAGES,default=STAGES[1:])
    args = p.parse_args()
    by_case = {}
    inspected = 0
    for stage in args.stages:
        manifest = json.loads((args.out/'runs'/f'{stage}.json').read_bytes())
        stage_rows = defaultdict(list)
        for case in manifest['runs']:
            raw = args.out/'runs'/case['run']/(case['run']+'.txt')
            assert hashlib.sha256(raw.read_bytes()).hexdigest()==case['model_sha256'], raw
            data = args.out/'reports'/case['run']/'n1.txt'
            stage_rows[case['id']].append(read_report(data,case))
            inspected += 1
        by_case.update(stage_rows)
    rows = [item for samples in by_case.values() for item in samples]
    summaries, moments, histograms = summarize(rows)
    for name,values in [('replications', [x for x,_ in rows]),('summary',summaries),
                        ('moments',moments),('histogram_bins',histograms)]:
        write_csv(args.out/f'{name}.csv',values)
    if 'closed' in args.stages:
        (args.out/'critical.json').write_text(json.dumps(critical(summaries),indent=2), encoding='utf-8')
    print(f'{inspected} real GPSS reports checked; {len(rows)} used for {len(summaries)} parameter sets')


if __name__ == '__main__':
    main()
