"""Raqeeb desktop window on Qt WebEngine, two tabs:

- «غرفة العمليات»: the dashboard, locked to the local Raqeeb origin (its own profile, qt-profile).
- «المستعرض»: Raqeeb's own browser for the platform under audit (a separate profile, browse-profile, so web pages
  never share storage with the dashboard). «دقّق هذه الصفحة» hands the open link and that site's cookies to the local
  server, with the launch token, and the room follows the run. Cookies go to that one run only and are never stored.

It never opens the user's browser; evidence opens in a Raqeeb window; the signed report is saved to ~/Downloads.
"""
import json, os, sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QLineEdit, QMainWindow, QPushButton, QTabWidget, QToolBar, QVBoxLayout, QWidget, QLabel

ROOT = Path(__file__).resolve().parent


class LocalOnlyPage(QWebEnginePage):
    def __init__(self, profile, origin, parent=None):
        super().__init__(profile, parent)
        self.origin = origin

    def acceptNavigationRequest(self, url, kind, is_main_frame):
        return url.toString().startswith(self.origin + '/')  # nothing outside the lab, ever

    def createWindow(self, kind):  # target=_blank (evidence images) -> a Raqeeb window, not a browser
        win = Window(self.profile(), self.origin, title='دليل — رقيب')
        win.resize(1120, 760)
        win.show()
        Window.extra.append(win)
        return win.view.page()


class Window(QMainWindow):
    extra = []

    def __init__(self, profile, origin, url=None, title='رقيب — غرفة العمليات'):
        super().__init__()
        self.setWindowTitle(title)
        self.view = QWebEngineView(self)
        self.view.setPage(LocalOnlyPage(profile, origin, self.view))
        self.setCentralWidget(self.view)
        reload = QAction(self)
        reload.setShortcut(QKeySequence.Refresh)
        reload.triggered.connect(self.view.reload)
        self.addAction(reload)
        if url:
            self.view.load(QUrl(url))


class Browser(QWidget):
    """Raqeeb's own browser tab. Any site may open here; it cannot reach the dashboard's storage or API token."""

    def __init__(self, profile, origin, on_audit, parent=None):
        super().__init__(parent)
        self.origin, self.on_audit, self.cookies = origin, on_audit, {}
        self.view = QWebEngineView(self)
        self.view.setPage(QWebEnginePage(profile, self.view))
        bar = QToolBar(self)
        for text, slot in (('→', self.view.back), ('←', self.view.forward), ('⟳', self.view.reload)):
            bar.addAction(text, slot)
        self.address = QLineEdit(self)
        self.address.setLayoutDirection(Qt.LeftToRight)
        self.address.setPlaceholderText('https://… أو http://localhost:8069/web')
        self.address.returnPressed.connect(self.go)
        bar.addWidget(self.address)
        self.audit = QPushButton('دقّق هذه الصفحة', self)
        self.audit.setStyleSheet('QPushButton{background:#22d3ee;color:#032029;font-weight:600;padding:6px 14px;border-radius:8px}')
        self.audit.clicked.connect(self.start_audit)
        bar.addWidget(self.audit)
        self.note = QLabel('', self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(bar)
        layout.addWidget(self.note)
        layout.addWidget(self.view)
        self.view.urlChanged.connect(lambda u: self.address.setText(u.toString()))
        store = profile.cookieStore()  # track the session so it can be handed to an audit run
        store.cookieAdded.connect(self._add)
        store.cookieRemoved.connect(lambda c: self.cookies.pop(self._key(c), None))
        store.loadAllCookies()

    @staticmethod
    def _key(c):
        return (bytes(c.name()).decode('latin-1'), c.domain(), c.path())

    def _add(self, c):
        self.cookies[self._key(c)] = {
            'name': bytes(c.name()).decode('latin-1'), 'value': bytes(c.value()).decode('latin-1'),
            'domain': c.domain(), 'path': c.path() or '/', 'secure': c.isSecure(), 'httpOnly': c.isHttpOnly(),
            **({'expires': c.expirationDate().toSecsSinceEpoch()} if not c.isSessionCookie() else {})}

    def go(self):
        text = self.address.text().strip()
        if text and '://' not in text:
            text = 'http://' + text if text.startswith(('localhost', '127.')) else 'https://' + text
        self.view.load(QUrl(text))

    def start_audit(self):
        url = self.view.url().toString()
        if not url.startswith(('http://', 'https://')):
            self.note.setText('افتح صفحة المنصة أولًا ثم اضغط «دقّق هذه الصفحة».')
            return
        host = urlsplit(url).hostname or ''
        jar = [c for c in self.cookies.values() if host == c['domain'].lstrip('.') or host.endswith('.' + c['domain'].lstrip('.'))]
        self.note.setText(self.on_audit(url, jar))


def start_run(origin, url, cookies):
    """POST /api/run?mode=url as Raqeeb's own window: same-origin header plus the launch token. Returns (id, error)."""
    req = Request(origin + '/api/run?mode=url', method='POST', data=json.dumps({'url': url, 'cookies': cookies}).encode(),
                  headers={'Content-Type': 'application/json', 'Origin': origin,
                           'X-Raqeeb-App': os.environ.get('RAQEEB_APP_TOKEN', '')})
    try:
        with urlopen(req, timeout=10) as r:
            return json.loads(r.read())['id'], None
    except Exception as e:  # HTTPError carries the server's Arabic message
        try:
            return None, json.loads(e.read())['error']
        except Exception:
            return None, 'تعذّر بدء التدقيق'


def run(url, data_dir, on_exit):
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName('raqeeb')
    app.setApplicationDisplayName('رقيب')
    app.setDesktopFileName('raqeeb')  # matches raqeeb.desktop, so the dock shows Raqeeb's icon
    app.setLayoutDirection(Qt.RightToLeft)
    app.setWindowIcon(QIcon(str(ROOT / 'raq' / 'icon.svg')))
    origin = url.rstrip('/')

    profile = QWebEngineProfile('raqeeb', app)
    profile.setPersistentStoragePath(str(Path(data_dir) / 'qt-profile'))
    profile.setCachePath(str(Path(data_dir) / 'qt-cache'))
    profile.setHttpAcceptLanguage('ar,en')
    settings = profile.settings()
    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
    settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)

    downloads = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home() / 'Downloads')

    def save(item):  # «تنزيل التقرير» -> ~/Downloads/raqeeb-report-<run>.json, never a browser dialog
        if not item.url().toString().startswith(origin + '/'):
            item.cancel()
            return
        run_id = item.url().path().split('/')[3][:8] if item.url().path().count('/') >= 4 else 'run'
        item.setDownloadDirectory(str(downloads))
        item.setDownloadFileName(f'raqeeb-report-{run_id}.json')
        item.accept()
    profile.downloadRequested.connect(save)

    browse = QWebEngineProfile('raqeeb-browse', app)  # the audited sites' own storage, apart from the dashboard
    browse.setPersistentStoragePath(str(Path(data_dir) / 'browse-profile'))
    browse.setCachePath(str(Path(data_dir) / 'browse-cache'))
    browse.setHttpAcceptLanguage('ar,en')

    win = Window(profile, origin, url)
    room = win.takeCentralWidget()
    tabs = QTabWidget(win)
    tabs.addTab(room, 'غرفة العمليات')

    def on_audit(target, cookies):
        rid, error = start_run(origin, target, cookies)
        if error:
            return error
        tabs.setCurrentIndex(0)
        win.view.page().runJavaScript(f'window.raqeebFollow({json.dumps(rid)}, {json.dumps(target)})')
        return 'بدأ التدقيق؛ تابعه في «غرفة العمليات».'

    browser = Browser(browse, origin, on_audit, tabs)
    tabs.addTab(browser, 'المستعرض')
    win.setCentralWidget(tabs)
    win.tabs, win.browser = tabs, browser
    win.resize(1440, 940)
    win.show()
    app.aboutToQuit.connect(on_exit)
    tick = QTimer(app)  # lets Python run its SIGTERM/SIGINT handlers while Qt's event loop is running
    tick.timeout.connect(lambda: None)
    tick.start(250)
    return app.exec()
