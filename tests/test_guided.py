# SPDX-License-Identifier: MIT
import json
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_research import load, ROOT


class GuidedTests(unittest.TestCase):
    def test_serial_port_can_reopen(self):
        v = load('validate-hyundai-pids')
        master, slave = pty.openpty()
        path = os.ttyname(slave)
        os.close(slave)
        try:
            for _ in range(2):
                with v.exclusive_port(path) as port:
                    self.assertTrue(port.is_open)
        finally:
            os.close(master)

    def test_stage_guards(self):
        v = load('validate-hyundai-pids')
        values = {'010C': 0, '0105': 20, '010D': 0}

        class Probe:
            def exchange(self, pid, **kwargs):
                return {'analysis': {'standard': {'value': values[pid]}}}

        with patch('builtins.print'):
            v.check_stationary(Probe())
            v.check_engine(Probe(), 'ignition')
            for stage in ('cold', 'warm'):
                with self.assertRaises(RuntimeError):
                    v.check_engine(Probe(), stage)
            values['010C'] = 720
            with self.assertRaises(RuntimeError):
                v.check_engine(Probe(), 'ignition')
            for speed in (None, 1):
                values['010D'] = speed
                with self.assertRaises(RuntimeError):
                    v.check_stationary(Probe())

    def test_pause_resume_and_zip_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            cmd = [sys.executable, str(ROOT/'capture.py'), '--output-dir', directory]
            result = subprocess.run(cmd, input='q\n', text=True, capture_output=True, check=True)
            self.assertIn('ignition ON', result.stdout)
            session = next(Path(directory).glob('i30-*'))
            (session/'ignition.json').write_text('{}')
            (session/'other.json').write_text('private')
            result = subprocess.run(cmd, input='\nq\n', text=True, capture_output=True, check=True)
            self.assertIn('Start the cold engine', result.stdout)
            import runpy
            module = runpy.run_path(str(ROOT/'capture.py'))
            with patch('builtins.print'):
                module['package'](session)
                with zipfile.ZipFile(session.with_suffix('.zip')) as archive:
                    self.assertEqual(archive.namelist(), ['ignition.json'])
                for stage in ('cold', 'warm', 'extended'):
                    (session/(stage+'.json')).write_text(json.dumps(dict(stage=stage)))
                module['package'](session)
            with zipfile.ZipFile(session.with_suffix('.zip')) as archive:
                self.assertEqual(archive.namelist(), ['ignition.json', 'cold.json', 'warm.json', 'extended.json'])
                self.assertIsNone(archive.testzip())
