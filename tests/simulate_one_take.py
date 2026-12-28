# SPDX-License-Identifier: MIT
"""Full one-take run against a simulated PTY adapter, with no Bluetooth access."""
import importlib.util, os, pty, threading, time, errno, tempfile, shutil, json, contextlib, io
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('one_take',ROOT/'tools/capture-hyundai-one-take.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
master,slave=pty.openpty();path=os.ttyname(slave);os.close(slave)
original_serial=m.b.serial.Serial
original_owners=m.v.port_owners
m.v.port_owners=lambda _:original_owners(path)
m.b.serial.Serial=lambda _,*a,**kw:original_serial(path,*a,**kw)
fixtures={}
for f in (ROOT/'evidence/captures').glob('*.json'):
 for e in json.loads(f.read_text())['exchanges']:
  if e.get('analysis',{}).get('status')=='positive_response':fixtures[e['command']]=bytes.fromhex(e['analysis']['payload_hex'])
fixtures.update({'010D':bytes.fromhex('410D00'),'0900':bytes.fromhex('490014400000'),
                 '0904':b'\x49\x04\x01'+b'TEST-CAL-ID'.ljust(16,b'\x00'),
                 '0906':bytes.fromhex('49060112345678'),
                 '090A':b'\x49\x0A\x01'+b'ECM-SIMULATOR'.ljust(20,b'\x00'),
                 '03':bytes.fromhex('430000'),'07':bytes.fromhex('470000'),'0A':bytes.fromhex('4A0000')})
stop=threading.Event();commands=[]
def server():
 buf=b'';ecu='7E8'
 while not stop.is_set():
  try:buf+=os.read(master,4096)
  except OSError as e:
   if e.errno==errno.EIO:time.sleep(.005);continue
   return
  while b'\r'in buf:
   line,buf=buf.split(b'\r',1);c=line.decode().strip();commands.append(c)
   if c.startswith('ATCRA'):ecu=c[5:]
   if c=='ATZ':r='ELM327 v2.3'
   elif c=='ATDPN':r='A6'
   elif c.startswith('AT'):r='OK'
   elif c not in fixtures:r='NO DATA'
   else:
    p=fixtures[c];frames=[]
    if len(p)<=7:frames=[bytes([len(p)])+p]
    else:
     frames=[bytes([0x10|(len(p)>>8),len(p)&255])+p[:6]]
     frames += [bytes([0x20|((i+1)%16)])+p[j:j+7] for i,j in enumerate(range(6,len(p),7))]
    r='\r'.join(ecu+' '+f.hex(' ') for f in frames)
   os.write(master,(c+'\r'+r+'\r>').encode())
threading.Thread(target=server,daemon=True).start()
with tempfile.TemporaryDirectory() as directory:
 m.ROOT=Path(directory)/'tools'
 m.ROOT.mkdir()
 import sys
 sys.argv=['capture', '--output-dir', str(Path(directory)/'captures')]
 shutil.copy(ROOT/'tools/decode-hyundai.py',m.ROOT/'decode-hyundai.py')
 with contextlib.redirect_stdout(io.StringIO()):m.main()
 report_path=next((Path(directory)/'captures').glob('*/*.json'))
 reports=[p for p in report_path.parent.glob('*.json') if p.name!='decoded.json']
 d=json.loads(reports[0].read_text())
 assert d['error'] is None and d['completed_rounds']==15
 assert len(d['identification'])==2
 assert d['identification'][0]['fields']['calibration_ids']['values']==['TEST-CAL-ID']
 assert (report_path.parent/'decoded.json').exists() and (report_path.parent/'decoded-summary.txt').exists()
 assert commands.count('2101')==15 and commands.count('21A0')==15
stop.set();os.close(master)
print('PASS: full simulated one-take capture, both ECU identities, 15 rounds, automatic offline decoding')
