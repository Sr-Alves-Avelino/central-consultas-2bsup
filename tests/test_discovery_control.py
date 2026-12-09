import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from discovery_control import discovery_control
from d1_import import ROOT

class DiscoveryControlTests(unittest.TestCase):
    def test_cli_collectors_exit_without_credentials_when_paused(self):
        for args in (['tools/refresh_federal.py','--apply','--missing-only'],['tools/initial_load.py','--apply']):
            result=subprocess.run([sys.executable,*args],cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            status=json.loads(result.stdout)
            self.assertEqual(status['status'],'paused_by_user')
            self.assertEqual(status['remoteWrites'],0)

    def test_missing_control_is_open_and_malformed_control_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'pause.json'
            self.assertFalse(discovery_control(path)['paused'])
            path.write_text('{"paused":"false"}')
            with self.assertRaises(ValueError):discovery_control(path)

if __name__=='__main__':unittest.main()
