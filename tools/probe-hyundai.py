#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Fixed, read-only Hyundai FD probes. Close pyOBD before running.
All Hyundai fields remain undecoded until their layout is verified on this ECU.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
import time

try:
    import serial
except ImportError:
    sys.exit('Install requirements.txt into your Python environment (pyserial is required).')

SOURCE = 'https://github.com/OBDb/Hyundai-i30/blob/f7dcde298093d641390a8294ac5c5b9aaa82b4fa/signalsets/v3/default.json'
REFERENCES = {
    '0101': ('Monitor status', 4, None),
    '0103': ('Fuel system status bytes', 2, None),
    '0104': ('Engine load', 1, '%'),
    '0105': ('Coolant temperature', 1, 'degC'),
    '0106': ('Short-term fuel trim bank 1', 1, '%'),
    '0107': ('Long-term fuel trim bank 1', 1, '%'),
    '010B': ('Manifold absolute pressure', 1, 'kPa'),
    '010C': ('Engine speed', 2, 'rpm'),
    '010D': ('Vehicle speed', 1, 'km/h'),
    '010E': ('Ignition timing advance', 1, 'degrees'),
    '010F': ('Intake air temperature', 1, 'degC'),
    '0111': ('Throttle position', 1, '%'),
    '0114': ('Upstream O2 voltage', 2, 'V'),
    '0115': ('Downstream O2 voltage', 2, 'V'),
}
ENGINE_BLOCKS = ('2101', '2102', '2104')
MISFIRE_MIDS = ('06A2', '06A3', '06A4', '06A5')
ALLOWED = frozenset(REFERENCES) | {'0100', '2101', '2102', '2104', '210D', '21A0', '06A0'} | set(MISFIRE_MIDS)


def reassemble(text, ecu):
    """Reassemble classic CAN ISO-TP for one ECU; never pad missing data."""
    complete, issues = [], []
    pending = None
    size = 0
    sequence = 1
    for line in text.upper().replace('>', '').splitlines():
        match = re.fullmatch(r'\s*([0-9A-F]{3})\s+((?:[0-9A-F]{2}\s*)+)\s*', line)
        if not match or match.group(1) != ecu:
            continue
        frame = bytes.fromhex(match.group(2))
        if not frame or len(frame) > 8:
            issues.append('Invalid classic CAN frame size')
            continue
        kind = frame[0] >> 4
        if kind == 0:
            length = frame[0] & 15
            if pending is not None:
                issues.append('Incomplete multi-frame reply interrupted by single frame')
                pending = None
            if not 1 <= length <= 7 or len(frame) - 1 < length:
                issues.append('Truncated or invalid single frame')
            else:
                complete.append(frame[1:1 + length])
        elif kind == 1:
            if pending is not None:
                issues.append('Incomplete multi-frame reply interrupted by first frame')
            if len(frame) < 3:
                issues.append('Truncated first frame')
                pending = None
                continue
            size = ((frame[0] & 15) << 8) | frame[1]
            if size <= 7:
                issues.append('Invalid multi-frame length')
                pending = None
                continue
            pending = bytearray(frame[2:])
            sequence = 1
        elif kind == 2:
            if pending is None:
                issues.append('Consecutive frame without first frame')
                continue
            if (frame[0] & 15) != sequence:
                issues.append('Consecutive-frame sequence mismatch')
                pending = None
                continue
            pending.extend(frame[1:])
            sequence = (sequence + 1) % 16
            if len(pending) >= size:
                complete.append(bytes(pending[:size]))
                pending = None
        elif kind != 3:
            issues.append('Unexpected ISO-TP frame type')
    if pending is not None:
        issues.append('Incomplete multi-frame reply')
    return complete, issues


def interpret(command, text, ecu):
    payloads, issues = reassemble(text, ecu)
    result = {'ecu': ecu, 'payloads_hex': [p.hex(' ').upper() for p in payloads],
              'framing_issues': issues}
    request = bytes.fromhex(command)
    prefix = bytes([request[0] + 0x40]) + request[1:]
    positive = [p for p in payloads if p.startswith(prefix)]
    negative = [p for p in payloads if len(p) >= 3 and p[:2] == bytes([0x7F, request[0]])]
    if issues:
        result['status'] = 'invalid_framing'
    elif len(positive) == 1:
        result['status'] = 'positive_response'
        payload = positive[0]
        result['payload_length'] = len(payload)
        result['payload_hex'] = payload.hex(' ').upper()
        if command in REFERENCES:
            name, width, unit = REFERENCES[command]
            data = payload[2:]
            if len(data) != width:
                result['status'] = 'unexpected_standard_payload_length'
                return result
            a = data[0]
            if command in ('0101', '0103'):
                result['standard'] = {'name': name, 'raw_data_hex': data.hex(' ').upper()}
                if command == '0101':
                    result['standard'].update(mil_on=bool(a & 0x80), dtc_count=a & 0x7F)
            else:
                value = {
                    '0104': lambda: a * 100 / 255,
                    '0105': lambda: a - 40,
                    '0106': lambda: (a - 128) * 100 / 128,
                    '0107': lambda: (a - 128) * 100 / 128,
                    '010B': lambda: a,
                    '010C': lambda: int.from_bytes(data, 'big') / 4,
                    '010D': lambda: a,
                    '010E': lambda: a / 2 - 64,
                    '010F': lambda: a - 40,
                    '0111': lambda: a * 100 / 255,
                    '0114': lambda: a / 200,
                    '0115': lambda: a / 200,
                }[command]()
                result['standard'] = {'name': name, 'value': round(value, 5), 'unit': unit}
                if command in ('0114', '0115'):
                    result['standard']['trim_byte_hex'] = f'{data[1]:02X}'
        elif command in ('0100', '06A0') and len(payload) == 6:
            result['support_bitmap_hex'] = payload[2:].hex().upper()
        else:
            result['note'] = 'Raw only; no manufacturer layout or Mode 06 count inferred.'
    elif len(positive) > 1:
        result['status'] = 'ambiguous_multiple_positive_responses'
    elif negative:
        result['status'] = 'negative_response'
        result['negative_response_codes_hex'] = [f'{p[2]:02X}' for p in negative]
    elif payloads:
        result['status'] = 'response_does_not_match_request'
    else:
        result['status'] = 'no_matching_ecu_payload'
    return result


def bitmap_supports(hex_bitmap, pid, base=0):
    offset = pid - base
    return 1 <= offset <= 32 and bool(int(hex_bitmap, 16) & (1 << (32 - offset)))


class Probe:
    def __init__(self, port, directory, label):
        self.port = port
        self.started = time.monotonic()
        self.target = None
        self.samples = []
        self.directory = directory
        stamp = datetime.now().astimezone().strftime('%Y%m%d-%H%M%S-%f')
        self.base = directory / f'hyundai-{label}-{stamp}'
        self.log = self.base.with_suffix('.txt').open('x', encoding='utf-8')
        self.document = {'started_at': datetime.now().astimezone().isoformat(),
                         'label': label, 'port': port.port, 'definition_reference': SOURCE,
                         'manufacturer_values_decoded': False, 'exchanges': self.samples}
        self.save()

    def save(self):
        temporary = self.base.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(self.document, indent=2), encoding='utf-8')
        temporary.replace(self.base.with_suffix('.json'))

    def exchange(self, command, timeout=15, cycle=None, role=None):
        # A fixed allowlist excludes clears, writes, resets of vehicle ECUs,
        # security access, diagnostic-session changes, and arbitrary probes.
        configuration = {'ATZ', 'ATE1', 'ATL1', 'ATH1', 'ATSP0', 'ATDPN', 'ATCAF1', 'ATCFC1',
                         'ATSH7E0', 'ATSH7E1', 'ATSH7DF', 'ATCRA7E8', 'ATCRA7E9', 'ATAR'}
        if command not in ALLOWED and command not in configuration:
            raise RuntimeError('Command is outside the fixed read-only plan')
        entry = {'timestamp': datetime.now().astimezone().isoformat(),
                 'elapsed_seconds': round(time.monotonic() - self.started, 3),
                 'command': command, 'target_ecu': self.target, 'cycle': cycle, 'role': role}
        self.samples.append(entry)
        self.save()
        print(f'\n> {command}', flush=True)
        self.log.write(f"\n[{entry['timestamp']}] {role or ''} > {command}\n")
        self.log.flush()
        self.port.write((command + '\r').encode('ascii'))
        self.port.flush()
        response = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            byte = self.port.read(1)
            if byte:
                response.extend(byte)
                if byte == b'>':
                    break
                if len(response) >= 65536:
                    break
        text = response.decode('ascii', errors='backslashreplace')
        entry.update(raw_text=text, raw_bytes_hex=response.hex(), complete_prompt=response.endswith(b'>'))
        self.log.write(text.replace('\r', '\n') + '\n')
        self.log.flush()
        print(text.replace('\r', '\n').strip(), flush=True)
        if command in ALLOWED and self.target:
            entry['analysis'] = interpret(command, text, self.target)
            analysis = entry['analysis']
            standard = analysis.get('standard')
            if standard:
                print('REFERENCE:', standard, flush=True)
            else:
                print('RESULT:', analysis['status'], flush=True)
        self.save()
        if not entry['complete_prompt']:
            raise RuntimeError('Incomplete adapter reply; stopping to avoid mixing transactions. Partial reply saved.')
        return entry

    def configure(self, command):
        entry = self.exchange(command)
        lines = [s.strip().upper() for s in entry['raw_text'].replace('>', '').splitlines()]
        if 'OK' not in lines:
            raise RuntimeError(f'Adapter did not accept {command}')

    def address(self, request, response):
        self.configure('ATSH' + request)
        self.configure('ATCRA' + response)
        self.target = response

    def close(self, error=None):
        self.document['ended_at'] = datetime.now().astimezone().isoformat()
        self.document['error'] = error
        self.save()
        self.log.close()
        print(f'\nReports:\n{self.base.with_suffix(".txt")}\n{self.base.with_suffix(".json")}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='/dev/rfcomm0')
    parser.add_argument('--baud', type=int, default=38400)
    parser.add_argument('--label', default='petrol', help='Label the actual fuel/condition; does not switch fuel')
    parser.add_argument('--samples', type=int, default=3, choices=range(1, 6), metavar='1..5')
    parser.add_argument('--interval', type=float, default=1.0, help='Pause between sample cycles, seconds')
    parser.add_argument('--profile', choices=('all', 'engine', 'transmission', 'misfire'), default='all')
    parser.add_argument('--output-dir', type=Path, default=Path(__file__).resolve().parent / 'hyundai-probes')
    args = parser.parse_args()
    if not 0 <= args.interval <= 60:
        parser.error('--interval must be between 0 and 60')
    label = re.sub(r'[^a-zA-Z0-9_-]+', '-', args.label).strip('-')[:50] or 'capture'
    args.output_dir.mkdir(parents=True, exist_ok=True)
    print('Close pyOBD and other OBD apps. Keep the car stationary in P, parking brake applied.')
    print('For comparison, use a warm idling engine. This script cannot switch petrol/LPG.')
    print('Fixed read requests only; no code clearing or ECU setting changes. Hyundai fields remain raw.')
    probe = None
    error = None
    status = 1
    try:
        with serial.Serial(args.port, args.baud, timeout=.2, write_timeout=3, exclusive=True) as port:
            probe = Probe(port, args.output_dir, label)
            port.reset_input_buffer()
            probe.exchange('ATZ')
            for command in ('ATE1', 'ATL1', 'ATH1', 'ATSP0'):
                probe.configure(command)
            probe.exchange('0100', timeout=30, role='protocol discovery')
            dpn = probe.exchange('ATDPN')['raw_text']
            lines = [s.strip().upper() for s in dpn.replace('>', '').splitlines()]
            protocol = next((s for s in lines if re.fullmatch(r'A?[0-9A-C]', s)), '')
            probe.document['protocol'] = protocol
            if protocol not in {'6', 'A6', '8', 'A8'}:
                raise RuntimeError(f'Unsupported protocol {protocol or "unknown"}; no Hyundai requests sent.')
            for command in ('ATCAF1', 'ATCFC1'):
                probe.configure(command)
            probe.address('7E0', '7E8')
            support = probe.exchange('0100', role='engine supported PIDs')['analysis'].get('support_bitmap_hex')
            if not support:
                raise RuntimeError('No validated engine supported-PID bitmap. Stopping.')
            mode6 = None
            if args.profile in ('all', 'misfire'):
                mode6 = probe.exchange('06A0', role='Mode 06 supported monitors')['analysis'].get('support_bitmap_hex')
            def reference(command, cycle, role):
                if bitmap_supports(support, int(command[2:], 16)):
                    probe.exchange(command, cycle=cycle, role=role)
                else:
                    probe.document.setdefault('skipped_standard_pids', {})[command] = 'Not advertised in engine bitmap'
            for cycle in range(1, args.samples + 1):
                print(f'\n=== SAMPLE {cycle}/{args.samples}: {label} ===', flush=True)
                probe.address('7E0', '7E8')
                for command in REFERENCES:
                    reference(command, cycle, 'standard reference before Hyundai blocks')
                if args.profile in ('all', 'engine'):
                    for command in ENGINE_BLOCKS:
                        probe.exchange(command, cycle=cycle, role='experimental Hyundai engine block')
                if args.profile in ('all', 'misfire'):
                    probe.exchange('210D', cycle=cycle, role='experimental Hyundai misfire block')
                    for command in MISFIRE_MIDS:
                        if mode6 and bitmap_supports(mode6, int(command[2:], 16), base=0xA0):
                            probe.exchange(command, cycle=cycle, role='standard Mode 06 cylinder monitor, raw only')
                        else:
                            probe.document.setdefault('skipped_mode6', {})[command] = 'No confirmed support in 06A0 bitmap'
                for command in ('010C', '0105'):
                    reference(command, cycle, 'standard reference after engine blocks')
                if args.profile in ('all', 'transmission'):
                    probe.address('7E1', '7E9')
                    probe.exchange('21A0', cycle=cycle, role='experimental Hyundai transmission block')
                probe.save()
                if cycle < args.samples:
                    time.sleep(args.interval)
            # Restore general receive filtering/addressing for a subsequent client.
            probe.configure('ATAR')
            probe.configure('ATSH7DF')
            probe.target = None
            status = 0
    except KeyboardInterrupt:
        error = 'Cancelled by user'
        status = 130
    except (serial.SerialException, OSError, RuntimeError) as exc:
        error = str(exc)
    finally:
        if probe:
            probe.close(error)
    if error:
        print('\nStopped: ' + error, file=sys.stderr)
        if not probe:
            print('Check that /dev/rfcomm0 exists, you have permission, and pyOBD is closed.', file=sys.stderr)
    else:
        print('\nCapture complete. Send both report files. Unsupported blocks are retained as raw replies.')
    return status


if __name__ == '__main__':
    sys.exit(main())
