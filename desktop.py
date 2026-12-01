"""Raqeeb desktop launcher: starts its own server and opens Raqeeb's own app (raqeeb_app.py, Qt WebEngine: dashboard +
live view of the examiner, never the user's browser). Without PySide6 it falls back to a Chromium app window with its
own profile. Closing the app stops the server this launcher started. Settings: ~/.config/raqeeb/env (chmod 600).
"""
import secrets, ctypes, json, os, shutil, signal, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'raqeeb'
DATA = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'raqeeb'
ALLOWED = {'RAQEEB_PORT', 'RAQEEB_CHROMIUM', 'RAQEEB_REPORTS', 'RAQEEB_HMAC_KEY', 'RAQEEB_SIGN_KEY'}  # engine/provider/keys: Settings


def load_env(path):
    """KEY=VALUE lines; only known keys; refused unless readable by the owner alone (it may hold an API key)."""
    if not path.exists():
        return {}
    if path.stat().st_mode & 0o077:
        raise SystemExit(f'{path} is readable by others. Run: chmod 600 {path}')
    out = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = (x.strip() for x in line.split('=', 1))
            if key in ALLOWED:
                out[key] = value.strip('"\'')
    return out


def serving(url):
    try:
        with urlopen(url, timeout=.5) as r:
            return b'RAQEEB' in r.read(4096)
    except OSError:
        return False


def app_browser(env):
    if env.get('RAQEEB_APP_BROWSER'):
        return env['RAQEEB_APP_BROWSER']
    for name in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'):  # no 'for testing' bar
        found = shutil.which(name)
        if found:
            return found
    if env.get('RAQEEB_CHROMIUM'):
        return env['RAQEEB_CHROMIUM']
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        return pw.chromium.executable_path


def _die_with_parent():  # Linux: the kernel stops the server if the app dies in any way (even SIGKILL)
    ctypes.CDLL('libc.so.6', use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


def start_server(env, port):
    url = f'http://127.0.0.1:{port}/'
    if serving(url):  # a second launch reuses the running lab instead of starting another
        return None, url
    server = subprocess.Popen([sys.executable, str(ROOT / 'run.py'), '--port', str(port)], cwd=ROOT, env=env,
                              preexec_fn=_die_with_parent if sys.platform.startswith('linux') else None)
    for _ in range(100):
        if serving(url) or server.poll() is not None:
            break
        time.sleep(.1)
    if not serving(url):
        server.terminate()
        raise SystemExit('Raqeeb server did not start (is port %d in use?)' % port)
    return server, url


def stop(server):
    if server is not None and server.poll() is None:
        server.terminate()
        server.wait(timeout=10)


def chromium_window(env, url):
    profile = DATA / 'app-profile'
    prefs = profile / 'Default' / 'Preferences'
    if not prefs.exists():  # a fresh app profile: Arabic, no translate bar, no first-run pages
        prefs.parent.mkdir(parents=True, exist_ok=True)
        prefs.write_text(json.dumps({'translate': {'enabled': False}, 'intl': {'accept_languages': 'ar,en'},
                                     'browser': {'has_seen_welcome_page': True}}))
    return subprocess.Popen([app_browser(env), f'--app={url}', f'--user-data-dir={profile}', '--class=Raqeeb',
                             '--name=Raqeeb', '--no-first-run', '--no-default-browser-check', '--disable-sync',
                             '--window-size=1200,880', '--lang=ar', '--disable-translate',
                             '--disable-features=Translate'], env={**env, 'LANGUAGE': 'ar'})


def qt_available():
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
        return True
    except ImportError:
        return False


def app_token(data_dir, port, url):
    """The secret shared by Raqeeb's server and its windows (a window may hand its browser session to an audit).
    A second launch reuses the running server (start_server), so it must reuse that server's token too (A2-002):
    the token lives in a 600 file beside the reports and is replaced whenever a new server starts."""
    path = Path(data_dir) / f'app-token-{port}'
    if serving(url) and path.is_file():
        return path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    tmp = path.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as fh:
        fh.write(token)
    os.replace(tmp, path)
    return token


def main():
    import settings
    settings.migrate_env_file(CONFIG / 'env')  # 0.5 kept keys there; they now live in the keyring
    env = {**os.environ, **load_env(CONFIG / 'env')}
    env.setdefault('RAQEEB_REPORTS', str(DATA / 'reports'))
    port = int(env.get('RAQEEB_PORT', '8765'))
    env['RAQEEB_APP_TOKEN'] = os.environ['RAQEEB_APP_TOKEN'] = app_token(DATA, port, f'http://127.0.0.1:{port}/')
    server, url = start_server(env, port)

    def on_signal(signum, frame):  # logout / kill: stop the server, then leave
        stop(server)
        sys.exit(0)
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    try:
        if not env.get('RAQEEB_APP_BROWSER') and qt_available():
            import raqeeb_app
            return raqeeb_app.run(url, DATA, lambda: stop(server))
        chromium_window(env, url).wait()
    finally:
        stop(server)


if __name__ == '__main__':
    sys.exit(main() or 0)
