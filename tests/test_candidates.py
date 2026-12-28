# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / 'tools/check-i30-candidates.py'
CHECK = runpy.run_path(str(TOOL))


def rows(n):
    path = ROOT / 'evidence/captures' / f'capture-{n:02}.json'
    return json.loads(path.read_text())['exchanges']


def replace_payload(row, raw):
    return dict(row, analysis=dict(row['analysis'], payload_hex=raw, payloads_hex=[raw]))


class CandidateTests(unittest.TestCase):
    def test_published_replay(self):
        output = subprocess.check_output([sys.executable, str(TOOL), '--details'], text=True)
        report = json.loads(output)
        self.assertFalse(any(c['rejected_blocks'] for c in report['captures']))
        s = report['summary']
        self.assertEqual(s['21A0'], dict(samples=19, exact=19, max_error_rpm=0,
                                        atf_range_degC=[28, 82]))
        self.assertEqual(s['2103']['complementary'], 31)
        self.assertEqual(s['2103']['samples'], 31)
        self.assertEqual(s['2103']['0114'], dict(brackets=5, inside=4, max_outside_uV=710))
        self.assertEqual(s['2103']['0115'], dict(brackets=5, inside=2, max_outside_uV=3810))
        self.assertEqual(s['2102']['samples'], 90)
        self.assertAlmostEqual(s['2102']['pearson_r'], .99789, places=5)
        self.assertTrue(any(r.get('slip_candidate_rpm') == -28
                            for c in report['captures'] for r in c['records']))

    def test_unknown_or_broken_layouts(self):
        row = next(r for r in rows(5) if r['command'] == '21A0')
        a = row['analysis']
        raw = a['payload_hex']
        invalid = [
            dict(row, complete_prompt=False), dict(row, target_ecu='7E8'),
            dict(row, analysis=dict(a, ecu='7E8')),
            dict(row, analysis=dict(a, framing_issues=['missing frame'])),
            dict(row, analysis=dict(a, payloads_hex=[raw, raw])),
            dict(row, analysis=dict(a, status='invalid_framing')),
            replace_payload(row, 'ZZ'), replace_payload(row, raw[:-3]),
            replace_payload(row, raw + ' 00'), replace_payload(row, '61 02' + raw[5:]),
            replace_payload(row, raw.replace('7F 70', '7F 71')),
        ]
        records, rejected = CHECK['analyze'](invalid)
        self.assertEqual(records, [])
        self.assertEqual(rejected, {'21A0': len(invalid)})

    def test_a_changed_slip_value_is_reported(self):
        row = next(r for r in rows(5) if r['command'] == '21A0')
        p = bytearray.fromhex(row['analysis']['payload_hex'])
        p[2+13] ^= 1
        records, _ = CHECK['analyze']([replace_payload(row, p.hex())])
        result = CHECK['summarize'](records)['21A0']
        self.assertEqual(result['exact'], 0)
        self.assertEqual(result['max_error_rpm'], .25)

    def test_brackets_are_local_and_ordered(self):
        capture = rows(6)
        i = next(i for i, r in enumerate(capture)
                 if r['command'] == '2103' and capture[i-1]['command'] == '0114')
        left, block, right = capture[i-1:i+2]
        self.assertIn('oxygen', CHECK['analyze']([left, block, right])[0][0])
        for bad in [dict(right, cycle=None), dict(right, command='0115'),
                    dict(right, complete_prompt=False), dict(right, elapsed_seconds=None),
                    dict(right, elapsed_seconds=block['elapsed_seconds'] + .51),
                    dict(right, elapsed_seconds=block['elapsed_seconds'] - .01)]:
            records, _ = CHECK['analyze']([left, block, bad])
            self.assertNotIn('oxygen', records[0])
        self.assertNotIn('oxygen', CHECK['analyze']([left, block])[0][0])

    def test_constant_samples_have_no_correlation(self):
        row = next(r for r in rows(5) if r['command'] == '2102')
        records, _ = CHECK['analyze']([row, row])
        self.assertIsNone(CHECK['summarize'](records)['2102']['pearson_r'])
