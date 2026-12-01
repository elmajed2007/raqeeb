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
            room = [p for p in pages if p['url'] == f'http://127.0.0.1:{port}/']
            self.assertEqual(len(room), 1)  # the room, the reports tab, and the browser tab still empty: nothing else
            others = sorted(p['url'] for p in pages if p not in room)
            self.assertTrue(set(others) <= {'about:blank', f'http://127.0.0.1:{port}/dashboard'}, others)
            self.assertIn('رقيب', room[0]['title'])
            self.assertTrue((home / 'd' / 'raqeeb' / 'qt-profile').exists())  # its own profile, not a browser's
        finally:
            app.terminate()
            app.wait(timeout=15)
        time.sleep(.5)
        with self.assertRaises(OSError):
            urlopen(f'http://127.0.0.1:{port}/', timeout=1)


BROWSER_PROBE = r"""
import json, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEngineProfile
from PySide6.QtWidgets import QApplication
sys.path.insert(0, sys.argv[1])
import raqeeb_app

class Site(BaseHTTPRequestHandler):  # /login sets a session cookie, as a real app would after signing in
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200)
        if self.path == '/login':
            self.send_header('Set-Cookie', 'sid=ok; Path=/; HttpOnly')
        self.send_header('Content-Type', 'text/html'); self.end_headers(); self.wfile.write(b'<title>t</title>ok')
site = HTTPServer(('127.0.0.1', 0), Site); threading.Thread(target=site.serve_forever, daemon=True).start()
app = QApplication([])
profile = QWebEngineProfile('probe', app)
got = []
b = raqeeb_app.Browser(profile, 'http://127.0.0.1:1', lambda url, jar: got.append((url, jar)) or 'started')
loaded = []
b.view.loadFinished.connect(loaded.append)
b.view.load(QUrl(f'http://127.0.0.1:{site.server_port}/login'))
def check():
    if loaded and any(c['name'] == 'sid' for c in b.cookies.values()):
        b.start_audit(); print(json.dumps({'got': got, 'note': b.note.text()})); app.quit()
QTimer.singleShot(0, lambda: None); t = QTimer(); t.timeout.connect(check); t.start(100)
QTimer.singleShot(15000, app.quit)
app.exec()
"""


@unittest.skipUnless(HAVE_QT, 'PySide6-WebEngine not installed (requirements-app.txt)')
class BrowserTab(unittest.TestCase):
    def test_audit_button_hands_over_the_open_link_and_its_session(self):
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
        if hasattr(os, 'geteuid') and os.geteuid() == 0:
            env['QTWEBENGINE_DISABLE_SANDBOX'] = '1'
        out = subprocess.run([sys.executable, '-c', BROWSER_PROBE, str(HERE)], env=env, capture_output=True, text=True, timeout=60)
        line = [x for x in out.stdout.splitlines() if x.startswith('{')]
        self.assertTrue(line, out.stderr[-800:])
        (url, jar), = json.loads(line[0])['got']
        self.assertTrue(url.endswith('/login'))
        self.assertEqual([(c['name'], c['value'], c['httpOnly']) for c in jar], [('sid', 'ok', True)])


if __name__ == '__main__':
    unittest.main()
