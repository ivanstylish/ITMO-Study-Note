"""Check source generation, analysis and report validation without a GPSS runtime."""

import json
import math
import re
import tempfile
import unittest
from pathlib import Path

from collect import read_report, summarize
from prepare import ROOT, hyper, make_cases, model_source, read_data, theory_references


class PartOneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads((ROOT/'config.json').read_bytes())
        cls.values, cls.info = read_data(cls.config['datasets']['uir1'])
        cls.cases = make_cases(cls.config, cls.info['mean'])

    def test_input_order_and_moments(self):
        self.assertEqual(len(self.values), 300)
        self.assertAlmostEqual(self.info['mean'], 19.5907492492162)
        self.assertFalse(self.info['goodness_of_fit']['passes_0_05'])
        _, preview = read_data(self.config['datasets']['preview'])
        self.assertEqual((preview['n'], [r['line'] for r in preview['ignored']]), (71, [72, 73]))
        self.assertGreater(preview['goodness_of_fit']['h2_balanced']['bootstrap_p'], 0.05)
        params = hyper(10, 2)
        p, m1, m2 = (params[k] for k in ('p', 'mean1', 'mean2'))
        self.assertAlmostEqual(p*m1 + (1-p)*m2, 10)
        self.assertAlmostEqual((2*(p*m1*m1+(1-p)*m2*m2)-100)/100, 4)

    def test_model_source_and_experiment_design(self):
        template = (ROOT/'models/smo_GGKE.template.txt').read_text()
        for case in self.cases:
            self.assertTrue(math.isclose(case['b'], case['rho']*case['K']*case['a']))
            self.assertGreater(case['b'], 0)
            source = model_source(template, case, self.values, self.info, self.config['seed_base'])
            self.assertNotIn('@@', source)
            self.assertLess(max(map(len, source.splitlines())), 250)
            counts = [int(n) for n in re.findall(r'^START (\d+)$', source, re.M)]
            self.assertEqual(sum(counts), case['sizes'][-1])
            if case['flow'] == 'T':
                actual = re.findall(r'^INITIAL MX\$TraceData\(\d+,1\),(.*)$', source, re.M)
                self.assertEqual(len(actual), len(self.values))
                self.assertTrue(all(math.isclose(float(a), b, rel_tol=1e-13) for a, b in zip(actual, self.values)))
        for group, expected in [('flow', 12), ('service', 12), ('servers', 24), ('theory', 6)]:
            self.assertEqual(sum(case['group'] == group for case in self.cases), expected)

    def test_independent_birth_death_reference(self):
        weights = [1.0]
        for n in range(1, 7):
            weights.append(weights[-1] * 0.5 / (min(n, 3)*0.1))
        probs = [w/sum(weights) for w in weights]
        lab2 = theory_references(self.cases)[0]
        self.assertAlmostEqual(probs[-1], lab2['p_loss'])
        self.assertAlmostEqual(sum(max(0, n-3)*p for n, p in enumerate(probs)), lab2['Lq'])
        self.assertAlmostEqual(sum(min(n, 3)*p for n, p in enumerate(probs))/3, lab2['utilization'])
        self.assertAlmostEqual(lab2['w'] + 10, lab2['u'])

    def test_report_and_count_rejection(self):
        # Format fixture only; this is not a simulation report produced by GPSS.
        fixture = '''GPSS World Simulation Report - smoke_loss_r01.1.1
START TIME END TIME BLOCKS FACILITIES STORAGES
0.000 5.000 32 3 1
NAME VALUE
RUNCODE 999.000
SERVERS 1.000
BUFFERCAP 0.000
MEANGAP 1.000
MEANSVC 2.400
FACILITY ENTRIES UTIL. AVE. TIME AVAIL. OWNER PEND INTER RETRY DELAY
DESKONE 2 0.680 1.7 1 7 0 0 0 0
QUEUE MAX CONT. ENTRY ENTRY(0) AVE.CONT. AVE.TIME AVE.(-0) RETRY
WAITING 0 0 0 0 0.000 0.000 0.000 0
STORAGE CAP. REM. MIN. MAX. ENTRIES AVL. AVE.C. UTIL. RETRY DELAY
SLOTS 1 0 0 1 2 1 0.680 0.680 0 0
TABLE MEAN STD.DEV. RANGE RETRY FREQUENCY CUM.%
WAITHIST 0.000 0.000
 0 - 0.000 1 100.00
STAYHIST 2.400 0.000
 1.920 - 2.400 1 100.00
SVCHIST 2.400 0.000
 1.920 - 2.400 1 100.00
SAVEVALUE RETRY VALUE
ARRIVALS 0 5.000
COMPLETED 0 1.000
LOSSES 0 3.000
ZEROWAIT 0 1.000
'''
        case = dict(self.cases[0], run='smoke_loss_r01', code=999)
        with tempfile.TemporaryDirectory(dir=ROOT) as path:
            target = Path(path)/'n4.txt'
            target.write_text(fixture, encoding='utf-8')
            row, bins = read_report(target, case, 4)
            self.assertEqual((row['arrivals'], row['remaining'], row['p_loss']), (5, 1, 0.75))
            self.assertEqual(len(bins), 3)
            self.assertEqual(summarize([row], self.config['stability'])[0]['p0_wait'], 1)
            target.write_text(fixture.replace('ARRIVALS 0 5.000', 'ARRIVALS 0 9.000'), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'accounting'):
                read_report(target, case, 4)
            # At the stop event, a woken waiter can hold a slot and still appear in QUEUE CONT.
            handoff = fixture.replace('BUFFERCAP 0.000', 'BUFFERCAP 1.000').replace(
                'WAITING 0 0 0 0', 'WAITING 1 1 1 0')
            target.write_text(handoff, encoding='utf-8')
            row, _ = read_report(target, dict(case, id='handoff_fixture', E=1), 4)
            self.assertEqual(row['remaining'], 1)


if __name__ == '__main__':
    unittest.main()
