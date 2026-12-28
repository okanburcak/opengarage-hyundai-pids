#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""One bounded read-only capture of known i30 FD blocks and ECU identification."""
import importlib.util
import json
from pathlib import Path
import re
import time
import argparse
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('validation', ROOT/'validate-hyundai-pids.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
b = v.b
PLAN = json.loads((ROOT.parent/'data'/'i30-2009-commands.json').read_text())
STANDARD = [r['command'] for r in PLAN['requests'] if r['command'].startswith('01')]
BLOCKS = ('2101', '2102', '2103', '2104')
REFS = ('0104','0105','0106','0107','010B','010C','010E','010F','0111','0114','0115')
b.ALLOWED = set(STANDARD) | set(BLOCKS) | {'0100','0120','0140','21A0','0900','0904','0906','090A','03','07','0A','06A0','06A2','06A3','06A4','06A5'}


def identification(probe, request, response):
    probe.address(request, response)
    result = {'request_id':request,'response_id':response,'fields':{}}
    entry = probe.exchange('0900', role='Mode 09 support')
    a = entry['analysis']
    if a.get('status') != 'positive_response':
        result['status'] = a.get('status')
        return result
    payload = bytes.fromhex(a['payload_hex'])
    if len(payload) != 6:
        result['status']='unexpected support bitmap length'
        return result
    bitmap = payload[2:].hex()
    result['supported_pids']=[f'{pid:02X}' for pid in range(1,33) if b.bitmap_supports(bitmap,pid)]
    for command, name, width in (('0904','calibration_ids',16),('0906','cvns',4),('090A','ecu_names',20)):
        if not b.bitmap_supports(bitmap,int(command[2:],16)):
            result['fields'][name]={'status':'not advertised'}
            continue
        e=probe.exchange(command,role='standard ECU identification')
        field={'status':e['analysis']['status']}
        if field['status']=='positive_response':
            p=bytes.fromhex(e['analysis']['payload_hex'])
            field['payload_hex']=p.hex(' ').upper()
            if len(p)>=3 and p[2]>0 and len(p[3:])==p[2]*width:
                records=[p[i:i+width] for i in range(3,len(p),width)]
                if command=='0906':field['values']=[r.hex().upper() for r in records]
                elif all(all(c==0 or 32<=c<=126 for c in r) for r in records):
                    field['values']=[r.rstrip(b'\x00 ').decode('ascii') for r in records]
                else:field['format_note']='Non-ASCII data retained raw'
            else:field['format_note']='Unexpected record count/length; retained raw'
        result['fields'][name]=field
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='/dev/rfcomm0')
    parser.add_argument('--stage', choices=('ignition', 'cold', 'warm'))
    parser.add_argument('--rounds', type=int, choices=range(1,16), default=15)
    parser.add_argument('--output-dir', type=Path, default=ROOT.parent/'captures')
    args=parser.parse_args()
    device=args.port
    if v.port_owners(device): raise RuntimeError('Disconnect pyOBD: adapter is busy.')
    stamp=b.datetime.now().astimezone().strftime('%Y%m%d-%H%M%S-%f')
    folder=args.output_dir/stamp
    folder.mkdir(parents=True, exist_ok=True)
    probe=None
    error=None
    try:
        with v.exclusive_port(device) as port:
            probe=b.Probe(port,folder,'one-take')
            probe.document.update(command_plan=PLAN, capture_type='one comprehensive read-only capture',
                                  ownership_check='fuser before/after open plus TIOCEXCL',
                                  condition='Vehicle state observed through OBD; fuel and selected gear not independently known',
                                  identification=[], completed_rounds=0)
            port.reset_input_buffer()
            probe.exchange('ATZ')
            for c in ('ATE1','ATL1','ATH1','ATSP0'):probe.configure(c)
            probe.exchange('0100',timeout=30,role='protocol discovery')
            dpn=probe.exchange('ATDPN')['raw_text']
            if not any(re.fullmatch(r'A?[68]',s.strip().upper()) for s in dpn.replace('>','').splitlines()):
                raise RuntimeError('Unsupported CAN protocol')
            for c in ('ATCAF1','ATCFC1'):probe.configure(c)
            probe.address('7E0','7E8')
            speed=probe.exchange('010D',role='stationary check')['analysis'].get('standard',{}).get('value')
            if speed != 0:raise RuntimeError('Stationary vehicle not confirmed; stopping')
            if args.stage:
                probe.document['operator_stage'] = args.stage
                v.check_engine(probe, args.stage)
            for request,response in (('7E0','7E8'),('7E1','7E9')):
                probe.document['identification'].append(identification(probe,request,response))
                probe.save()
            probe.address('7E0','7E8')
            for c in STANDARD:
                probe.exchange(c,cycle=0,role='complete 2009 repository standard reference list')
            for c in ('03','07','0A'):
                probe.exchange(c,role='read stored/pending/permanent DTCs; no clearing')
            support=probe.exchange('06A0',role='supported Mode 06 monitors')['analysis'].get('support_bitmap_hex')
            for pid in (0xA2,0xA3,0xA4,0xA5):
                if support and b.bitmap_supports(support,pid,0xA0):probe.exchange(f'06{pid:02X}',role='raw supported cylinder monitor')
            deadline=time.monotonic()+90
            for cycle in range(1,args.rounds+1):
                if time.monotonic()>=deadline:break
                if args.stage:
                    v.check_stationary(probe)
                    print(f'Progress: {cycle}/{args.rounds}', flush=True)
                for c in REFS:probe.exchange(c,cycle=cycle,role='reference_before')
                for c in BLOCKS:probe.exchange(c,cycle=cycle,role='known Hyundai engine block')
                for c in reversed(REFS):probe.exchange(c,cycle=cycle,role='reference_after')
                probe.exchange('010C',cycle=cycle,role='transmission_reference_before')
                probe.address('7E1','7E9')
                probe.exchange('21A0',cycle=cycle,role='known Hyundai transmission block')
                probe.address('7E0','7E8')
                probe.exchange('010C',cycle=cycle,role='transmission_reference_after')
                probe.document['completed_rounds']=cycle
                probe.save()
            probe.configure('ATAR')
            probe.configure('ATSH7DF')
    except BaseException as exc:
        error=str(exc) or type(exc).__name__
        raise
    finally:
        if probe:
            probe.close(error)
            if not error:
                raw = probe.base.with_suffix('.json')
                summary = folder/'decoded-summary.txt'
                with summary.open('w') as stream:
                    subprocess.run([sys.executable, str(ROOT/'decode-hyundai.py'), str(raw),
                                    '--output', str(folder/'decoded.json')], stdout=stream, stderr=subprocess.STDOUT, check=True)
                print('Decoded summary:', summary)
                print(summary.read_text().split('\n\n', 2)[1])
                print('Send this entire folder:', folder)


if __name__=='__main__':main()
