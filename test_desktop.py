"""Desktop launcher and menu entry (no display needed): a stand-in 'browser' records the URL it was opened on."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import os, stat, subprocess, sys, tempfile, textwrap, unittest
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent


class Desktop(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / '.config'),
                        XDG_DATA_HOME=str(self.home / '.local/share'))

    def test_env_file_must_be_private(self):
        sys.path.insert(0, str(HERE))
        import desktop
        f = self.home / 'env'
        f.write_text('RAQEEB_PORT=9999\nEVIL=1\n# c\nRAQEEB_REPORTS="/tmp/r"\n')
        f.chmod(0o644)
        with self.assertRaises(SystemExit):
            desktop.load_env(f)
        f.chmod(0o600)
        self.assertEqual(desktop.load_env(f), {'RAQEEB_PORT': '9999', 'RAQEEB_REPORTS': '/tmp/r'})

    def test_launcher_opens_own_window_and_stops_its_server(self):
        log = self.home / 'opened.txt'
        fake = self.home / 'fake-browser'
        fake.write_text(textwrap.dedent(f'''\
            #!{sys.executable}
            import sys, urllib.request
            url = next(a for a in sys.argv if a.startswith('--app=')).split('=', 1)[1]
            prof = next(a for a in sys.argv if a.startswith('--user-data-dir=')).split('=', 1)[1]
            body = urllib.request.urlopen(url).read().decode()
            open({str(log)!r}, 'w').write(url + '\\n' + prof + '\\n' + str('RAQEEB' in body))
            '''))
        fake.chmod(0o755)
        env = dict(self.env, RAQEEB_APP_BROWSER=str(fake), RAQEEB_PORT='18877')
        r = subprocess.run([sys.executable, str(HERE / 'desktop.py')], env=env, timeout=60, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        url, profile, ok = log.read_text().splitlines()
        self.assertEqual(url, 'http://127.0.0.1:18877/')
        self.assertTrue(profile.endswith('raqeeb/app-profile') and profile.startswith(str(self.home)))
        self.assertEqual(ok, 'True')
        with self.assertRaises(OSError):  # the window closed, so the server the launcher started is gone
            urlopen('http://127.0.0.1:18877/', timeout=1)

    def test_install_writes_menu_entry_and_private_config(self):
        venv_py = HERE / '.venv' / 'bin' / 'python'
        if not venv_py.exists():
            self.skipTest('no .venv beside the project')
        r = subprocess.run(['bash', str(HERE / 'install-desktop.sh')], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = (self.home / '.local/share/applications/raqeeb.desktop').read_text()
        self.assertIn('Name[ar]=رقيب', entry)
        self.assertIn(f'Exec="{venv_py}" "{HERE / "desktop.py"}"', entry)
        conf = self.home / '.config/raqeeb/env'
        self.assertEqual(stat.S_IMODE(conf.stat().st_mode), 0o600)
        self.assertNotIn('API_KEY', conf.read_text())  # keys are Settings (keyring), never this file


if __name__ == '__main__':
    unittest.main()
