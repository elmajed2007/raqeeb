"""Raqeeb's own Qt WebEngine window (offscreen): it opens the lab itself, with Raqeeb's name, and no other page.
Skipped unless PySide6-WebEngine is installed."""
import testenv  # noqa: F401  (isolated settings/keyring; must come first)
import json, os, socket, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
try:
    import PySide6.QtWebEngineWidgets  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@unittest.skipUnless(HAVE_QT, 'PySide6-WebEngine not installed (requirements-app.txt)')
class OwnWindow(unittest.TestCase):
    def test_app_window_shows_the_lab_and_stops_its_server(self):
        home, port, dbg = Path(tempfile.mkdtemp()), free_port(), free_port()
        env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / 'c'), XDG_DATA_HOME=str(home / 'd'),
                   RAQEEB_PORT=str(port), QT_QPA_PLATFORM='offscreen', QTWEBENGINE_REMOTE_DEBUGGING=str(dbg))
        env.pop('RAQEEB_APP_BROWSER', None)
        if hasattr(os, 'geteuid') and os.geteuid() == 0:
            env['QTWEBENGINE_DISABLE_SANDBOX'] = '1'  # Chromium's sandbox refuses root (CI only)
        app = subprocess.Popen([sys.executable, str(HERE / 'desktop.py')], env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            pages = []
            for _ in range(150):
                try:
                    pages = [t for t in json.load(urlopen(f'http://127.0.0.1:{dbg}/json', timeout=.5)) if t['type'] == 'page']
                    if pages and 'رقيب' in pages[0]['title']:  # the title is the URL until the page loads
                        break
                except OSError:
                    pass
                time.sleep(.1)
            self.assertEqual([p['url'] for p in pages], [f'http://127.0.0.1:{port}/'])
            self.assertIn('رقيب', pages[0]['title'])
            self.assertTrue((home / 'd' / 'raqeeb' / 'qt-profile').exists())  # its own profile, not a browser's
        finally:
            app.terminate()
            app.wait(timeout=15)
        time.sleep(.5)
        with self.assertRaises(OSError):
            urlopen(f'http://127.0.0.1:{port}/', timeout=1)


if __name__ == '__main__':
    unittest.main()
