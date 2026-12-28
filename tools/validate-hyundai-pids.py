#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only, stationary Hyundai PID validation capture. Close pyOBD first."""
import argparse
from contextlib import contextmanager
import fcntl
import importlib.util
from pathlib import Path
import os
import re
import subprocess
import termios

spec = importlib.util.spec_from_file_location('backend', Path(__file__).with_name('probe-hyundai.py'))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
b.ALLOWED = {'010D', '0100', '0105', '010F', '010B', '0111', '010C', '2102', '2103', '2104', '21A0', '0104', '0106', '0107', '010E', '0114', '0115'}
REFS = ('0105', '010F', '010B', '0111')


def port_owners(device):
    result = subprocess.run(['fuser', device], capture_output=True, text=True)
    if result.returncode not in (0, 1) or (result.returncode == 1 and result.stderr.strip()):
        raise RuntimeError('Cannot verify serial ownership: ' + result.stderr.strip())
    return {int(pid) for pid in result.stdout.split()}


@contextmanager
def exclusive_port(device):
    with b.serial.Serial(device, 38400, timeout=.2, write_timeout=3, exclusive=True) as port:
        fcntl.ioctl(port.fileno(), termios.TIOCEXCL)
        try:
            if port_owners(device) - {os.getpid()}:
                raise RuntimeError('Port ownership changed. Stopping before requests.')
            yield port
        finally:
            # A persistent tty can retain exclusivity across separate capture processes.
            fcntl.ioctl(port.fileno(), termios.TIOCNXCL)


def check_stationary(probe):
    entry = probe.exchange('010D', role='stationary check')
    if entry['analysis'].get('standard', {}).get('value') != 0:
        raise RuntimeError('Stationary vehicle not confirmed. Stop and park in P.')


def check_engine(probe, stage):
    def read(pid):
        return probe.exchange(pid, role='stage check')['analysis'].get('standard', {}).get('value')

    rpm, coolant = read('010C'), read('0105')
    print(f'Engine: {rpm} rpm, coolant {coolant} °C', flush=True)
    if rpm is None:
        raise RuntimeError('Cannot verify engine RPM. Check ignition and adapter.')
    if stage == 'ignition' and rpm != 0:
        raise RuntimeError('Ignition stage needs the engine OFF.')
    if stage != 'ignition' and rpm == 0:
        raise RuntimeError('Start the engine before this stage.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='/dev/rfcomm0')
    parser.add_argument('--warm-idle', action='store_true', help='Verify stationary running engine for guided capture')
    parser.add_argument('--label', default='petrol-idle', help='Actual condition; does not change the vehicle')
    parser.add_argument('--cycles', type=int, choices=range(1, 31), default=10)
    parser.add_argument('--focus-trims', action='store_true', help='Dedicated 2104 fuel-trim validation')
    parser.add_argument('--extended', action='store_true', help='Bracket 2102/2103/2104 against load, trims, timing and oxygen voltage')
    parser.add_argument('--plan', action='store_true', help='Print requests without opening the adapter')
    parser.add_argument('--output-dir', type=Path, default=Path(__file__).resolve().parent / 'pid-validation')
    args = parser.parse_args()
    references = ('0104', '0106', '0107', '010E', '0114', '0115') if args.extended else REFS + ('010C',)
    blocks = ('2102', '2103', '2104') if args.extended else ('2102',)
    if args.focus_trims:
        args.extended = True
        references = ('0106', '0107')
        blocks = ('2104',)
    if args.plan:
        if args.extended:
            print('Engine 7E0 -> 7E8:', references, 'bracketing each of', blocks)
            return
        print('Engine 7E0 -> 7E8: each of 0105,010F,010B,0111,010C before and after 2102.')
        print('Transmission 7E1 -> 7E9: 21A0 bracketed by engine 010C.')
        print('Fixed read requests only; no clears, writes, security access, or session changes.')
        return
    if port_owners(args.port):
        raise RuntimeError('Adapter is in use. Disconnect pyOBD and other OBD apps first.')
    args.output_dir.mkdir(parents=True, exist_ok=True)
    probe = None
    error = None
    label = re.sub(r'[^A-Za-z0-9_-]', '-', args.label)[:50]
    try:
        with exclusive_port(args.port) as port:
            probe = b.Probe(port, args.output_dir, 'validation-' + label)
            probe.document.update(capture_type='bracketed PID validation', condition=label,
                                  definition_reference='Empirical candidates; not factory-verified definitions',
                                  ownership_check='fuser before/after open plus TIOCEXCL; privileged clients may bypass exclusivity')
            port.reset_input_buffer()
            probe.exchange('ATZ')
            for command in ('ATE1', 'ATL1', 'ATH1', 'ATSP0'):
                probe.configure(command)
            probe.exchange('0100', timeout=30, role='protocol discovery')
            dpn = probe.exchange('ATDPN')['raw_text']
            if not any(re.fullmatch(r'A?[68]', s.strip().upper()) for s in dpn.replace('>', '').splitlines()):
                raise RuntimeError('Unsupported CAN protocol; stopping.')
            for command in ('ATCAF1', 'ATCFC1'):
                probe.configure(command)
            probe.address('7E0', '7E8')
            if args.warm_idle:
                check_stationary(probe)
                check_engine(probe, 'warm')
            support = probe.exchange('0100')['analysis'].get('support_bitmap_hex')
            if not support or not all(b.bitmap_supports(support, int(c[2:], 16)) for c in references):
                raise RuntimeError('Required standard reference PIDs are not advertised; stopping.')
            for cycle in range(1, args.cycles + 1):
                if args.warm_idle:
                    check_stationary(probe)
                    print(f'Progress: {cycle}/{args.cycles}', flush=True)
                # Give each bracket a unique cycle ID so the offline decoder cannot
                # accidentally compare a different reference group in this round.
                for index, reference in enumerate(references):
                    for block_index, block in enumerate(blocks):
                        group = cycle * 100 + index * 3 + block_index
                        probe.exchange(reference, cycle=group, role='reference_before')
                        probe.exchange(block, cycle=group, role='candidate_engine_block')
                        probe.exchange(reference, cycle=group, role='reference_after')
                if args.extended:
                    continue
                group = cycle * 100 + 99
                probe.exchange('010C', cycle=group, role='reference_before')
                probe.address('7E1', '7E9')
                probe.exchange('21A0', cycle=group, role='candidate_transmission_block')
                probe.address('7E0', '7E8')
                probe.exchange('010C', cycle=group, role='reference_after')
            probe.configure('ATAR')
            probe.configure('ATSH7DF')
    except BaseException as exc:
        error = str(exc) or type(exc).__name__
        raise
    finally:
        if probe:
            probe.close(error)


if __name__ == '__main__':
    main()
