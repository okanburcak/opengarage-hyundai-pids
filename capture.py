#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Guided stationary i30 capture for Ubuntu and a paired ELM327 serial adapter."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / 'tools'
DEFAULT_PORT = '/dev/rfcomm0'
STAGES = {
    'ignition': 'Switch ignition ON. Leave the engine OFF.',
    'cold': 'Start the cold engine now. Leave it idling with A/C off.',
    'warm': 'Wait for normal operating temperature (about 85–95 °C coolant). Leave it idling.',
    'extended': 'Warm idle • extended validation',
}


def prepare(port):
    if port != DEFAULT_PORT or (os.access(port, os.R_OK | os.W_OK) and not os.getenv('OBD_MAC')):
        if not os.access(port, os.R_OK | os.W_OK):
            raise RuntimeError(f'Cannot access {port}. Check the connection and serial permissions.')
        return
    env = os.environ.copy()
    if not Path(port).exists() and not env.get('OBD_MAC'):
        result = subprocess.run(['bluetoothctl', 'devices', 'Paired'], capture_output=True,
                                text=True, timeout=10, check=True)
        devices = re.findall(r'^Device ((?:[A-Fa-f0-9]{2}:){5}[A-Fa-f0-9]{2}) (.+)$',
                             result.stdout, re.M)
        if not devices:
            raise RuntimeError('Pair the Bluetooth SPP reader in Ubuntu Settings first.')
        for i, (address, name) in enumerate(devices, 1):
            print(f'  {i}. {name} ({address})')
        choice = input('Choose your paired OBD reader by number (Enter cancels): ').strip()
        if choice not in {str(i) for i in range(1, len(devices)+1)}:
            raise RuntimeError('No reader selected.')
        env['OBD_MAC'] = devices[int(choice)-1][0]
    subprocess.run(['bash', str(TOOLS/'run-one-take.sh'), '--prepare-only'], check=True, env=env)


def record(stage, port, folder):
    extended = stage == 'extended'
    folder.mkdir(parents=True)
    if extended:
        args = ['validate-hyundai-pids.py', '--extended', '--warm-idle',
                '--label', 'warm-idle', '--cycles', '30']
    else:
        args = ['capture-hyundai-one-take.py', '--stage', stage]
    command = [sys.executable, str(TOOLS/args[0]), *args[1:], '--port', port, '--output-dir', str(folder)]
    print('Recording. Stay parked until the stage finishes.', flush=True)
    log = folder/'console.txt'
    with log.open('w') as output, subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as child:
        for line in child.stdout:
            output.write(line)
            if line.startswith(('Engine: ', 'Progress: ')):
                print(line.rstrip(), flush=True)
    if child.returncode:
        last = log.read_text().strip().splitlines()
        raise RuntimeError((last[-1] if last else 'Recorder stopped') + f'\nLog: {log}')
    files = list(folder.rglob('hyundai-*.json'))
    if len(files) != 1:
        raise RuntimeError(f'Expected one raw recording in {folder}')
    doc = json.loads(files[0].read_text())
    replies = {e['command'] for e in doc['exchanges']
               if e.get('analysis', {}).get('status') == 'positive_response'}
    blocks = sorted(replies.intersection({'2101', '2102', '2103', '2104', '21A0'}))
    if doc.get('error') or not doc.get('ended_at') or not blocks:
        raise RuntimeError(f'No complete Hyundai recording. Partial data kept in {folder}')
    print('Received blocks:', ', '.join(blocks))
    return files[0]


def package(session):
    # Only include this session's completed raw reports, never old logs or local paths.
    archive = session.with_suffix('.zip')
    temporary = session/'bundle.tmp'
    with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for stage in STAGES:
            source = session/(stage + '.json')
            if source.exists():
                z.write(source, source.name)
    temporary.replace(archive)
    print(f'Saved {archive}', flush=True)


def select_session(base):
    base.mkdir(parents=True, exist_ok=True)
    latest = max((p for p in base.glob('i30-*') if p.is_dir()), default=None)
    if latest and any((latest/(s+'.json')).exists() for s in STAGES):
        todo = [s for s in STAGES if not (latest/(s+'.json')).exists()]
        if todo:
            print(f'Unfinished session {latest.name}. Next stage: {todo[0]}')
            if input('Enter to resume, N for a new session: ').strip().lower() != 'n':
                return latest
    session = base/datetime.now().strftime('i30-%Y%m%d-%H%M%S-%f')
    session.mkdir()
    return session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default=DEFAULT_PORT)
    parser.add_argument('--output-dir', type=Path, default=Path.home()/'OpenGarage')
    args = parser.parse_args()
    os.umask(0o077)
    if not shutil.which('fuser'):
        raise RuntimeError('Missing fuser. Install Ubuntu package psmisc.')
    print('OpenGarage • Hyundai i30 FD • read-only session')
    print('Park outdoors in P with the parking brake applied. Close other OBD apps.')
    print('Stay with the car. Do not drive. Ctrl+C stops the capture. Nothing is uploaded.')
    session = select_session(args.output_dir.expanduser().resolve())
    print('Session:', session)
    for index, (stage, prompt) in enumerate(STAGES.items(), 1):
        saved = session/(stage + '.json')
        if saved.exists():
            continue
        if stage != 'extended':
            print(f'\n[{index}/3] {prompt}')
            if input('Enter when ready, Q to pause: ').strip().lower() == 'q':
                return
        else:
            print('\nStarting the extended warm-idle checks automatically.')
        while True:
            try:
                prepare(args.port)
                folder = session/stage/datetime.now().strftime('%H%M%S-%f')
                raw = record(stage, args.port, folder)
                break
            except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
                print(f'Capture stopped. {exc}')
                if input('Enter to retry this stage, Q to pause: ').strip().lower() == 'q':
                    return
        temp = saved.with_suffix('.tmp')
        shutil.copyfile(raw, temp)
        temp.replace(saved)
        package(session)
    print('\nDone. You can switch off the engine. The ZIP contains private diagnostic data.')
    print('Share only after review:', session.with_suffix('.zip'))


if __name__ == '__main__':
    venv = ROOT/'.venv/bin/python'
    if venv.is_file() and Path(sys.prefix) != venv.parent.parent:
        os.execv(str(venv), [str(venv), str(Path(__file__).resolve()), *sys.argv[1:]])
    try:
        import serial
    except ImportError:
        sys.exit('Install the repository requirements (pyserial 3.5) or use the bundled launcher.')
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit('\nStopped. Completed stages are saved. Run again to resume.')
    except (OSError, RuntimeError) as exc:
        sys.exit(str(exc))
