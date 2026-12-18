import os
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from job_agent.services import browser


class BrowserLaunch(TestCase):
    def test_install_current_environment(self):
        with patch.object(browser.sys,'stdin') as stdin, patch('builtins.input',return_value='s'), patch.object(browser.subprocess,'run') as run:
            stdin.isatty.return_value=True
            run.return_value.returncode=0
            browser.install()
            run.assert_called_once_with([browser.sys.executable,'-m','playwright','install','chromium'])

    def test_no_unattended_download(self):
        with patch.object(browser.sys,'stdin') as stdin, patch.object(browser.subprocess,'run') as run:
            stdin.isatty.return_value=False
            with self.assertRaisesRegex(ValueError,'install chromium'):
                browser.install()
            run.assert_not_called()

    @skipUnless(os.getenv('TEST_CHROMIUM'),'Browser environment required')
    def test_real_inspection_browser(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            instance=browser.launch(pw,headless=True)
            self.assertEqual(instance.new_page().title(),'')
            instance.close()

    def test_missing_and_unrelated(self):
        import sys
        api=Mock(Error=RuntimeError)
        pw=Mock()
        pw.chromium.executable_path=str(Path(__file__))
        missing=RuntimeError("Executable doesn't exist at chromium")
        with patch.dict(sys.modules,{'playwright.sync_api':api}), patch.object(browser,'install') as install:
            pw.chromium.launch.side_effect=[missing,'ok']
            self.assertEqual(browser.launch(pw,headless=False),'ok')
            install.assert_called_once()
            pw.chromium.launch.side_effect=RuntimeError('Permission denied')
            with self.assertRaisesRegex(ValueError,'Permission denied'):
                browser.launch(pw,headless=True)
            pw.chromium.launch.assert_called_with(headless=True,executable_path=str(Path(__file__)))
            install.assert_called_once()
