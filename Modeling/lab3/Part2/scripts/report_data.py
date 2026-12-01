"""Populate the report tables and the recommended CSV forms from verified results."""

import json
import re

from experiment import ROOT, prior, read_list
from collect_network import mean_ci
from prepare import write_csv

RES = ROOT/'results'
DIST = {'1':'Эксп.', '2':'Эрланга-2', '3':'H₂'}
INPUT = {'1':'П', '2':'Д'}


def num(v,places=2):
    return f'{float(v):,.{places}f}'.replace(',','\u00a0').replace('.',',')


def table(caption, heads, rows):
    return '\n'.join([f'<!-- table: {caption} -->', '| '+' | '.join(heads)+' |',
                      '| '+' | '.join('---' for _ in heads)+' |',
                      *('| '+' | '.join(row)+' |' for row in rows)])


def node_rows(s,key,caption):
    return table(caption,('Закон / узел','U','Lq, заявок','N, заявок','X, с⁻¹','W, с','T, с'),
        ((DIST[s[id]['service']]+' / '+('Сеть' if not i else f'У{i}'),
          *(num(s[id][metric+(str(i) if i else '')],places)
            for metric,places in (('U',3),('Q',3),('N',3),('X',6),('W',2),('T',2))))
         for id in key for i in range(5)))


def open_cell(s,rate,svc,arrival):
    v = round(rate*1000)
    if svc==arrival==1:
        return s[f'o_l{v:02}']
    return s[f'{"poi" if arrival==1 else "det"}_{("exp","erl","hyp")[svc-1]}{v:02}']


def render_part2():
    s = prior(RES/'summary.csv')
    reps = {r['run']:r for r in read_list(RES/'replications.csv')}
    critical = json.loads((RES/'critical.json').read_bytes())
    m = critical['M_star']
    base = f'c_m{m:02}'
    dist_cases = [base, f'c_erl{m:02}', f'c_hyp{m:02}']
    range_keys = [f'o_l{x}' for x in (16,17,18,19)]
    matched = sorted((r for r in s.values() if r['group']=='matched'),
                     key=lambda r:(int(s[r['match']]['M']),r['service']))

    def fmt_row(id,keys):
        return [num(s[id][k],d) for k,d in keys]

    def pair(experiment,control,metric):
        d = {}
        for row in reps.values():
            if row['id'] in (experiment,control):
                d.setdefault(row['id'],{})[row['rep']] = float(row[metric])
        return mean_ci([v-d[control][i] for i,v in d[experiment].items()])

    def ci(experiment,control,metric):
        mean,half = pair(experiment,control,metric)
        return f'{num(mean)} ± {num(half)}'

    counts = read_list(RES/'distribution_fits.csv')
    labels = {'WNETWORK':'Сеть, W', 'TNETWORK':'Сеть, T', 'WTWO':'У2, W', 'TTWO':'У2, T'}
    tables = {
        'closed': table('Изменение параметров ЗСеМО при росте M (форма 1, фрагмент).',
                        ('M','X, с⁻¹','95 % ДИ ±, с⁻¹','W, с','T, с','U₁','Lq₁'),
                        ([str(n),*fmt_row(f'c_m{n:02}',(('X',6),('X_ci',6),('W',2),('T',2),('U1',3),('Q1',3)))]
                         for n in sorted({1,m-1,m,m+1,m+3,16}))),
        'bottleneck': table('Влияние двух изменений У1 при M = 7.',
                        ('Изменение У1','X, с⁻¹','W, с','T, с','U₁','U₂','Lq₁','Lq₂'),
                        ([label,*fmt_row(id,(('X',6),('W',2),('T',2),('U1',3),('U2',3),('Q1',3),('Q2',3)))]
                          for label,id in (('Исходный',base),('b₁ = 5 с','b_fast'),('K₁ = 2','b_two')))),
        'closed_service': table('Влияние закона обслуживания У2 в ЗСеМО при M = 7.',
                        ('Закон в У2','КВ в У2','X, с⁻¹','W, с','T, с','W₂, с','Lq₂'),
                        ([DIST[s[id]['service']],*fmt_row(id,(('CV_service2',3),('X',6),('W',2),('T',2),('W2',2),('Q2',3)))]
                          for id in dist_cases)),
        'open': table('Нагрузочная серия РСеМО с простейшим входом (форма 1, фрагмент).',
                        ('λ, с⁻¹','X, с⁻¹','U₁','W, с','T, с','95 % ДИ T ±, с','N'),
                        (fmt_row(id,(('rate',3),('X',6),('U1',3),('W',2),('T',2),('T_ci',2),('N',3))) for id in range_keys)),
        'variation': table('РСеМО. Два входных потока при трёх законах обслуживания У2.',
                        ('λ, с⁻¹','Поток','Закон в У2','T, с','W₂, с','Lq₂','U₁','КВ T'),
                        ([num(rate,3),INPUT[str(arrival)],DIST[str(svc)],
                          *fmt_row(open_cell(s,rate,svc,arrival)['id'],(('T',2),('W2',2),('Q2',3),('U1',3),('CV_TNETWORK',3)))]
                         for rate in (.018,.019) for arrival in (1,2) for svc in (1,2,3))),
        'match': table('Сопоставление при λ = X замкнутой сети и одном законе обслуживания У2.',
                        ('M','Закон','λ, с⁻¹','X РСеМО, с⁻¹','T ЗСеМО, с','T РСеМО, с','N РСеМО'),
                        ([s[r['match']]['M'],DIST[r['service']],num(r['rate'],7),num(r['X'],7),
                          num(s[r['match']]['T']),num(r['T']),num(r['N'],3)] for r in matched)),
        'fits': table('Сопоставление сгруппированных распределений с частотами GPSS.',
                        ('Сеть','Время','Среднее, с','СКО, с','КВ','p₀','Приближение','Δ F'),
                        ([{base:'ЗСеМО','o_l19':'РСеМО','c_erl01':'ЗСеМО, M = 1'}[r['id']],labels[r['table']],num(r['mean']),num(r['sd']),
                          num(r['cv'],3),num(r['p0'],3),r['model'].replace('Экспоненциальное','Эксп.'),
                          num(r['ecdf_error'],3)] for r in counts)),
        'form2': node_rows(s,dist_cases,'Форма 2. ЗСеМО при M = 7.'),
        'form3': node_rows(s,('o_l18','poi_erl18','poi_hyp18'),'Форма 3. РСеМО при λ = 0,018 с⁻¹, простейший вход.'),
    }
    values = {
        'MSTAR':str(m),
        'STEP_CHANGES':'%, '.join(num(v*100,2) for v in critical['changes'])+'%',
        'C6_GAP':num(100*(1-float(s['c_m06']['X'])/.02)),
        'BFAST_GAIN':num(100*(float(s['b_fast']['X'])/float(s[base]['X'])-1),1),
        'BTWO_GAIN':num(100*(float(s['b_two']['X'])/float(s[base]['X'])-1),1),
        'MAX_LITTLE':num(max(abs(float(r['little_pct'])) for r in reps.values())),
        'MAX_ROUTE':num(max(abs(sum(int(r[f'routes{i}']) for r in reps.values() if r['id']==base)/
                                sum(int(r['routed']) for r in reps.values() if r['id']==base)-p)*100
                            for i,p in enumerate((.2,.5,.1,.2)))),
        'MAX_MATCH':num(max(abs(float(r['X'])/float(r['rate'])-1)*100 for r in matched)),
        'MAX_THEORY_CLOSED_T':num(max(abs(float(r['T_error_pct'])) for r in s.values()
                                   if r['M']!='0' and r['T_error_pct'])),
        'MAX_THEORY_OPEN_T':num(max(abs(float(r['T_error_pct'])) for r in s.values()
                                 if r['group']=='open_load')),
        'PAIR_H2_OPEN':ci('poi_hyp19','o_l19','T'),
        'PAIR_DET_OPEN':ci('det_exp19','o_l19','T'),
        'PAIR_H2_CLOSED':ci(f'c_hyp{m:02}',base,'T'),
        'PAIR_ERL_OPEN':ci('poi_erl19','o_l19','T'),
        'SAMPLE_COUNT':str(len(reps)),
        'CASE_COUNT':str(len(s)),
        'M7_R01_N':num(reps[f'{base}_r01']['out_count'],0),
    }

    def subst(match):
        key = match[1]
        if key.startswith('table:'):
            return tables[key[6:]]
        if '.' in key:
            id, field, places = key.split('.')
            return num(s[id][field],int(places))
        return values[key]

    source = (ROOT/'report/part2_RU.md').read_text(encoding='utf-8')
    return re.sub(r'\{\{([^}]+)\}\}',subst,source)


def save_forms():
    s = prior(RES/'summary.csv')
    variants = []
    forms = {False:[],True:[]}
    for row in s.values():
        closed = row['M'] != '0'
        cond = dict(Вариант=row['id'],Сеть='ЗСеМО' if closed else 'РСеМО',M=row['M'],λ=row['rate'])
        variants.append(dict(cond, **{'K₁':row['K1'],'b₁, с':row['b1'],'У2':DIST[row['service']],
                                     'Вход':'—' if closed else INPUT[row['arrival']],
                                     'Разогрев, с':row['warm'],'Наблюдение, с':row['duration'],'Повторы':row['reps']}))
        for i in range(5):
            index = str(i) if i else ''
            fields = {'Загрузка':'U','Очередь, заявок':'Q','Число заявок':'N',
                      'Производительность, с⁻¹':'X','Ожидание, с':'W','Пребывание, с':'T'}
            forms[closed].append(dict(cond,Уровень=f'У{i}' if i else 'Сеть',
                                      **{name:row[key+index] for name,key in fields.items()}))
    for i,data in enumerate((variants,forms[True],forms[False]),1):
        write_csv(RES/f'Форма_{i}.csv',data)


if __name__=='__main__':
    save_forms()
