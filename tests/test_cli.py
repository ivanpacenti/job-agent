import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import shutil

class LocalCLI(unittest.TestCase):
    def test_local_commands(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            shutil.copytree('config',root/'config')
            def call(*args):
                result=subprocess.run([sys.executable,'-m','job_agent',*args],
                    env=dict(os.environ,JOB_AGENT_HOME=d),text=True,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr+result.stdout)
                return result.stdout
            call('init')
            call('add','https://www.linkedin.com/jobs/view/125/')
            self.assertIn('0 valutazioni',call('dashboard'))
            self.assertIn('6.0.0',call('--version'))
