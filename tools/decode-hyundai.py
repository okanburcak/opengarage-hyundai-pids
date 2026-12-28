#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline candidate decoding of captured Hyundai replies. Never opens an adapter.
Offsets count from the FIRST data byte AFTER the 61 xx response prefix.
Every mapping is provisional; capture concurrency has not been independently verified.
"""
import argparse
import glob
import json
from pathlib import Path
import statistics

FIELDS = {
    '2102': [
        {'name': 'coolant_temperature', 'offset': 31, 'width': 1, 'byte_order': 'big', 'multiply': .75, 'add': -48, 'unit': 'degC', 'reference': '0105', 'confidence': 'strong empirical candidate'},
        {'name': 'intake_air_temperature', 'offset': 33, 'width': 1, 'byte_order': 'big', 'multiply': .75, 'add': -48, 'unit': 'degC', 'reference': '010F', 'confidence': 'strong empirical candidate'},
        {'name': 'throttle_position', 'offset': 23, 'width': 1, 'byte_order': 'big', 'multiply': 100 / 255, 'add': 0, 'unit': '%', 'reference': '0111', 'confidence': 'empirical candidate; limited throttle range'},
        {'name': 'manifold_absolute_pressure', 'offset': 14, 'width': 2, 'byte_order': 'little', 'multiply': 1 / 256, 'add': 0, 'unit': 'kPa', 'reference': '010B', 'confidence': 'provisional; byte width and fractional resolution ambiguous', 'alternative': 'data[15] kPa also closely matches the available integer reference'},
    ],
    '2104': [
        {'name': 'long_term_fuel_trim_bank_1', 'offset': 13, 'width': 1, 'byte_order': 'big', 'multiply': 100 / 128, 'add': -100, 'unit': '%', 'reference': '0107', 'confidence': 'strong empirical candidate; exact agreement in captured comparisons'},
        {'name': 'short_term_fuel_trim_bank_1', 'offset': 5, 'width': 1, 'byte_order': 'big', 'multiply': 100 / 128, 'add': -100, 'unit': '%', 'reference': '0106', 'confidence': 'provisional; dynamic trim and sequential timing produce disagreement'},
    ],
    '21A0': [
        {'name': 'engine_speed_from_transmission', 'offset': 4, 'width': 2, 'byte_order': 'little', 'multiply': .25, 'add': 0, 'unit': 'rpm', 'reference': '010C', 'confidence': 'empirical candidate; sequential readings and two similar RPM channels remain ambiguous', 'alternative': 'little-endian data[8:10]/4 also tracks engine RPM; channel identity is unresolved'},
    ],
}


def decode(command, payload):
    expected = bytes([int(command[:2], 16) + 0x40]) + bytes.fromhex(command[2:])
    if not payload.startswith(expected):
        raise ValueError('Response prefix does not match request')
    data = payload[len(expected):]
    values = []
    for field in FIELDS.get(command, []):
        start, width = field['offset'], field['width']
        if start + width > len(data):
            values.append({'name': field['name'], 'status': 'missing_bytes'})
            continue
        raw_bytes = data[start:start + width]
        raw = int.from_bytes(raw_bytes, field['byte_order'])
        values.append({**field, 'status': 'candidate_only', 'raw_bytes_hex': raw_bytes.hex(' ').upper(),
                       'raw_integer': raw, 'value': round(raw * field['multiply'] + field['add'], 6)})
    return values


def analyze(path):
    report = json.loads(path.read_text())
    records = []
    for exchange in report.get('exchanges', []):
        command = exchange.get('command')
        if command not in FIELDS:
            continue
        analysis = exchange.get('analysis', {})
        if analysis.get('status') != 'positive_response':
            continue
        payload = bytes.fromhex(analysis['payload_hex'])
        for value in decode(command, payload):
            if value['status'] != 'candidate_only':
                continue
            refs = [x for x in report['exchanges'] if x['command'] == value['reference']
                    and x.get('cycle') == exchange.get('cycle')
                    and x.get('analysis', {}).get('standard', {}).get('value') is not None
                    and x['elapsed_seconds'] <= exchange['elapsed_seconds']]
            if refs:
                reference = max(refs, key=lambda x: x['elapsed_seconds'])
                standard = reference['analysis']['standard']
                value.update(reference_value=standard['value'],
                             delta=round(value['value'] - standard['value'], 6),
                             seconds_after_reference=round(exchange['elapsed_seconds'] - reference['elapsed_seconds'], 3))
            following = [x for x in report['exchanges'] if x['command'] == value['reference']
                         and x.get('cycle') == exchange.get('cycle')
                         and x.get('analysis', {}).get('standard', {}).get('value') is not None
                         and x['elapsed_seconds'] >= exchange['elapsed_seconds']]
            if refs and following:
                after = min(following, key=lambda x: x['elapsed_seconds'])
                end_value = after['analysis']['standard']['value']
                low, high = sorted((standard['value'], end_value))
                value.update(reference_after_value=end_value,
                             reference_bracket_span=round(high - low, 6),
                             seconds_before_following_reference=round(after['elapsed_seconds'] - exchange['elapsed_seconds'], 3),
                             distance_outside_reference_bracket=round(max(low - value['value'], value['value'] - high, 0), 6))
            records.append({'source': str(path.resolve()), 'capture_label': report.get('label'),
                            'cycle': exchange.get('cycle'), 'command': command,
                            'response_payload_hex': analysis['payload_hex'], **value})
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', nargs='*', help='Probe JSON reports or quoted glob patterns')
    parser.add_argument('--output', type=Path, help='Optional JSON analysis output')
    args = parser.parse_args()
    paths = []
    patterns = args.reports or [str(Path(__file__).resolve().parent.parent / 'evidence/captures/*.json'),
                               str(Path(__file__).resolve().parent.parent / 'captures/*/hyundai-*.json')]
    for pattern in patterns:
        paths.extend(Path(p) for p in glob.glob(pattern))
    paths = sorted(set(paths))
    if not paths:
        parser.error('No reports found')
    records = [record for path in paths for record in analyze(path)]
    print('OFFLINE ANALYSIS — PROVISIONAL mappings, not factory-verified definitions.')
    print('Offline only. Legacy captures have unconfirmed exclusivity; validation captures record ownership checks.\n')
    summaries = []
    for name in sorted(set(record['name'] for record in records)):
        matches = [record for record in records if record['name'] == name and 'delta' in record]
        if matches:
            summary = {'name': name, 'sample_count': len(matches),
                       'mean_absolute_difference': round(statistics.mean(abs(x['delta']) for x in matches), 6),
                       'max_absolute_difference': max(abs(x['delta']) for x in matches),
                       'unit': matches[0]['unit']}
            summaries.append(summary)
            print(f"{name}: {len(matches)} comparisons; max difference {summary['max_absolute_difference']:g} {summary['unit']}")
    for path in paths:
        local = [r for r in records if r['source'] == str(path.resolve())]
        if not local:
            continue
        print('\n' + path.name)
        for r in local:
            reference = f"; standard={r['reference_value']:g}, separation={r['seconds_after_reference']:g}s" if 'reference_value' in r else ''
            print(f"  cycle {r['cycle']} {r['command']} {r['name']}: {r['value']:g} {r['unit']}{reference}")
    if args.output:
        document = {'status': 'empirical hypotheses; not validated vehicle support',
                    'offset_origin': 'first byte after 61 xx', 'mappings': FIELDS,
                    'limitations': ['No new vehicle requests are made.',
                                    'Legacy captures have unconfirmed concurrent-client interference; newer validation captures use fuser and TIOCEXCL ownership checks.',
                                    'Standard and Hyundai measurements are sequential, not simultaneous.',
                                    'Matching existing samples is hypothesis evidence, not independent factory documentation.',
                                    'Pressure byte width/resolution remains ambiguous.',
                                    'Byte 32 of 2102, ATF temperature, gears and other fields are intentionally unlabeled.',
                                    '2104 fuel-trim mappings are empirical; two RPM-like channels in 21A0 remain ambiguous.'],
                    'summaries': summaries, 'comparisons': records}
        args.output.write_text(json.dumps(document, indent=2))
        print('\nSaved: ' + str(args.output.resolve()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
