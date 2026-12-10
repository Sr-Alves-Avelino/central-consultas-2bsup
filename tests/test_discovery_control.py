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
        import io,runpy
        from contextlib import redirect_stdout
        from unittest.mock import patch
        for script,arguments in (('tools/refresh_federal.py',['--missing-only']),('tools/initial_load.py',[])):
            output=io.StringIO()
            with patch('discovery_control.discovery_control',return_value={'paused':True,'reason':'test'}), patch('d1_import.D1',side_effect=AssertionError('No database access while paused')), patch('sys.argv',[script,'--apply',*arguments]), redirect_stdout(output):
                runpy.run_path(str(ROOT/script),run_name='__main__')
            result=json.loads(output.getvalue())
            self.assertEqual(result['status'],'paused_by_user')
            self.assertEqual(result['remoteWrites'],0)

    def test_missing_control_is_open_and_malformed_control_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'pause.json'
            self.assertFalse(discovery_control(path)['paused'])
            path.write_text('{"paused":"false"}')
            with self.assertRaises(ValueError):discovery_control(path)

if __name__=='__main__':unittest.main()
