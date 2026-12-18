"""Start the Chromium build matched to the active Playwright environment."""
from pathlib import Path
import subprocess
import sys

INSTALL = 'uv run --with playwright python -m playwright install chromium'


def install():
    if not sys.stdin.isatty():
        raise ValueError(f'Chromium mancante. Esegui {INSTALL}')
    answer = input('Chromium mancante per questa versione di Playwright. Scaricarlo ora? [s/N] ')
    if answer.strip().lower() not in ('s','si','sì','y','yes'):
        raise ValueError(f'Installazione annullata. Per installare esegui {INSTALL}')
    result = subprocess.run([sys.executable,'-m','playwright','install','chromium'])
    if result.returncode:
        raise ValueError(f'Installazione Chromium fallita. Riprova con {INSTALL}')


def launch(pw, *, headless):
    from playwright.sync_api import Error
    chromium = pw.chromium
    for attempt in range(2):
        options = dict(headless=headless)
        # Reuse the matching full browser even when the headless shell is absent.
        if headless and Path(chromium.executable_path).is_file():
            options['executable_path'] = chromium.executable_path
        try:
            return chromium.launch(**options)
        except Error as exc:
            if "Executable doesn't exist" not in str(exc):
                raise ValueError(f'Avvio Chromium fallito. {str(exc).splitlines()[0]}') from None
            if attempt:
                raise ValueError(f'Chromium ancora assente. Esegui {INSTALL}') from None
            install()
