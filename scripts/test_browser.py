"""Run all tests with real Chromium, including offline browser scenarios."""
import os
import subprocess
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    executable = Path(os.environ.get('TEST_CHROMIUM') or pw.chromium.executable_path)
if not executable.is_file():
    sys.exit('Install Chromium with uv run --with playwright python -m playwright install chromium')
os.environ['TEST_CHROMIUM'] = str(executable)
sys.exit(subprocess.call([sys.executable, '-m', 'unittest', 'discover', '-v', '-s', 'tests'],
                         cwd=Path(__file__).resolve().parents[1]))
