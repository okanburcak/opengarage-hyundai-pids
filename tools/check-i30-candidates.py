#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Replay exploratory i30 FD relationships offline. See docs/findings.md and NOTICE.md."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
# Response ECU, full payload length, positive response and observed layout signature.
LAYOUTS = {
    '21A0': ('7E9', 46, '61 A0 7F 70 44 DE'),
    '2102': ('7E8', 60, '61 02 0F FF E7 F0'),
    '2103': ('7E8', 49, '61 03 EA 2A FF E1'),
    '0114': ('7E8', 4, '41 14'),
    '0115': ('7E8', 4, '41 15'),
}
O2_OFFSETS = {'0114': 12, '0115': 22}


def data(row):
    """Use the capture parser's result only for a single complete, matching reply."""
    ecu, size, prefix = LAYOUTS[row['command']]
    a = row.get('analysis') or {}
    raw = a.get('payload_hex')
    if (row.get('complete_prompt') is not True or row.get('target_ecu') != ecu
            or a.get('ecu') != ecu or a.get('status') != 'positive_response'
            or a.get('framing_issues') != [] or a.get('payload_length') != size
            or not isinstance(raw, str) or a.get('payloads_hex') != [raw]):
        return None
    try:
        payload = bytes.fromhex(raw)
    except ValueError:
        return None
    if len(payload) != size or not payload.startswith(bytes.fromhex(prefix)):
        return None
    return payload[2:]


def word(b, i):
    return int.from_bytes(b[i:i + 2], 'little')


def oxygen(rows, i, b):
    """Compare only immediate, same-cycle reference triples within half a second per side."""
    if not 0 < i < len(rows) - 1:
        return None
    left, mid, right = rows[i-1:i+2]
    pid = left.get('command')
    if pid not in O2_OFFSETS or right.get('command') != pid:
        return None
    cycle = mid.get('cycle')
    if cycle is None or left.get('cycle') != cycle or right.get('cycle') != cycle:
        return None
    times = [r.get('elapsed_seconds') for r in (left, mid, right)]
    if not all(isinstance(t, (float, int)) and math.isfinite(t) for t in times):
        return None
    t0, t1, t2 = times
    if not (0 <= t1-t0 <= .5 and 0 <= t2-t1 <= .5):
        return None
    a, c = data(left), data(right)
    if a is None or c is None:
        return None
    # Integer microvolts preserve exact interval boundaries at 5 mV reference resolution.
    before, after = a[0] * 5000, c[0] * 5000
    candidate = b[O2_OFFSETS[pid]] * 5210 - 200000
    low, high = sorted((before, after))
    return dict(reference=pid, before_uV=before, candidate_uV=candidate, after_uV=after,
                outside_uV=max(0, low-candidate, candidate-high),
                preceding_ms=round(1000*(t1-t0), 3), following_ms=round(1000*(t2-t1), 3))


def analyze(rows):
    records = []
    rejected = Counter()
    for i, row in enumerate(rows):
        cmd = row.get('command')
        if cmd not in LAYOUTS or cmd in O2_OFFSETS:
            continue
        b = data(row)
        if b is None:
            rejected[cmd] += 1
            continue
        r = dict(exchange=i, command=cmd)
        if cmd == '21A0':
            a, second, slip = word(b, 4)/4, word(b, 8)/4, word(b, 13)/4-512
            r.update(rpm_a=a, rpm_b=second, slip_candidate_rpm=slip,
                     residual_rpm=a-second-slip, atf_candidate_degC=b[33]-40)
        elif cmd == '2102':
            r.update(raw_12=word(b, 12), map_candidate_kPa=word(b, 14)/256)
        elif cmd == '2103':
            r.update(sum_27_29=word(b, 27) + word(b, 29))
            bracket = oxygen(rows, i, b)
            if bracket:
                r['oxygen'] = bracket
        records.append(r)
    return records, rejected


def summarize(records):
    results = {}
    tcm = [r for r in records if r['command'] == '21A0']
    if tcm:
        errors = [abs(r['residual_rpm']) for r in tcm]
        temps = [r['atf_candidate_degC'] for r in tcm]
        results['21A0'] = dict(samples=len(tcm), exact=errors.count(0),
                               max_error_rpm=max(errors), atf_range_degC=[min(temps), max(temps)])
    sums = [r['sum_27_29'] for r in records if r['command'] == '2103']
    if sums:
        results['2103'] = dict(samples=len(sums), complementary=sums.count(65535))
        for pid in O2_OFFSETS:
            gaps = [r['oxygen']['outside_uV'] for r in records
                    if r.get('oxygen', {}).get('reference') == pid]
            results['2103'][pid] = dict(brackets=len(gaps), inside=gaps.count(0),
                                        max_outside_uV=max(gaps, default=None))
    points = [(r['raw_12'], r['map_candidate_kPa']) for r in records if r['command'] == '2102']
    if points:
        x, y = zip(*points)
        varies = len(set(x)) > 1 and len(set(y)) > 1
        results['2102'] = dict(samples=len(points),
                               pearson_r=round(statistics.correlation(x, y), 6) if varies else None)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='*', help='Capture JSONs (default: published evidence)')
    parser.add_argument('--details', action='store_true', help='Include individual exchange results')
    args = parser.parse_args()
    files = args.files or sorted((ROOT/'evidence/captures').glob('*.json'))
    report = dict(status='Exploratory relationships only. Signal identities unverified.', captures=[])
    all_records = []
    for path in dict.fromkeys(p.resolve() for p in files):
        rows = json.loads(path.read_text())['exchanges']
        records, rejected = analyze(rows)
        item = dict(file=path.name, summary=summarize(records), rejected_blocks=rejected)
        if args.details:
            item['records'] = records
        report['captures'].append(item)
        all_records.extend(records)
    report['summary'] = summarize(all_records)
    print(json.dumps(report, indent=2, allow_nan=False))
    if not all_records:
        parser.error('No matching blocks found. Check input files and layouts.')


if __name__ == '__main__':
    main()
