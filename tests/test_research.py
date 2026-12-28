# SPDX-License-Identifier: MIT
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]

def load(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'tools'/f'{name}.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class ResearchTests(unittest.TestCase):
    def test_iso_tp_validation(self):
        b=load('probe-hyundai')
        reply='7E8 10 0F 61 01 FF 80 00 00\r7E8 21 23 00 01 40 71 91 F0\r7E8 22 16 04 00 00 00 00 00\r>'
        self.assertEqual(b.interpret('2101',reply,'7E8')['payload_length'],15)
        self.assertEqual(b.interpret('2101',reply.replace('7E8 22','7E8 23'),'7E8')['status'],'invalid_framing')
        self.assertEqual(b.interpret('2101',reply.split('7E8 22')[0]+'\r>','7E8')['status'],'invalid_framing')
        self.assertEqual(b.interpret('2101',reply,'7E9')['status'],'no_matching_ecu_payload')
        self.assertEqual(b.interpret('010C','7E8 04 41 05 03 20\r>','7E8')['status'],'response_does_not_match_request')
        self.assertEqual(b.interpret('010C','7E8 03 41 0C 03\r>','7E8')['status'],'unexpected_standard_payload_length')
        self.assertEqual(b.interpret('010E','7E8 03 41 0E 7C\r>','7E8')['standard']['value'],-2)

    def test_missing_bytes_and_wrong_prefix(self):
        decoder=load('decode-hyundai')
        self.assertTrue(all(v['status']=='missing_bytes' for v in decoder.decode('2104',b'\x61\x04')))
        with self.assertRaises(ValueError):decoder.decode('2104',b'\x61\x03'+bytes(45))
        data=bytes.fromhex('61 04')+bytes([0]*5+[128]+[0]*7+[127])
        values={v['name']:v for v in decoder.decode('2104',data)}
        self.assertEqual(values['short_term_fuel_trim_bank_1']['value'],0)
        self.assertEqual(values['long_term_fuel_trim_bank_1']['value'],-.78125)

    def test_published_evidence_and_held_out_trims(self):
        decoder=load('decode-hyundai')
        paths=list((ROOT/'evidence/captures').glob('*.json'))
        self.assertEqual(len(paths),7)
        records=[record for path in paths for record in decoder.analyze(path)]
        ltft=[r for r in records if r['name']=='long_term_fuel_trim_bank_1' and 'delta'in r]
        self.assertEqual(len(ltft),35)
        self.assertTrue(all(r['delta']==0 for r in ltft))
        held=[r for r in records if r['name']=='short_term_fuel_trim_bank_1' and 'independent-trim-validation'in r['capture_label'] and 'distance_outside_reference_bracket'in r]
        self.assertEqual(len(held),20)
        self.assertTrue(all(r['distance_outside_reference_bracket']==0 for r in held))
        manifest=json.loads((ROOT/'data/pid-definitions.json').read_text())
        self.assertEqual(manifest['mappings'],decoder.FIELDS)

    def test_simulated_one_take(self):
        result=subprocess.run([sys.executable,str(ROOT/'tests/simulate_one_take.py')],capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('PASS:',result.stdout)

    def test_busy_port_refusal(self):
        import os,pty
        master,slave=pty.openpty()
        try:
            result=subprocess.run([sys.executable,str(ROOT/'tools/capture-hyundai-one-take.py'),'--port',os.ttyname(slave)],capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('adapter is busy',result.stderr)
        finally:
            os.close(slave);os.close(master)

if __name__=='__main__':unittest.main()
