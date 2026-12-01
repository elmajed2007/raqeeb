"""Raqeeb desktop window on Qt WebEngine, three tabs:

- «غرفة العمليات»: the control room, locked to the local Raqeeb origin (its own profile, qt-profile).
- «التقارير» (0.12): every audit on this computer, and each run's report (print saves a PDF to ~/Downloads).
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
from PySide6.QtWidgets import QSizePolicy, QApplication, QLineEdit, QMainWindow, QPushButton, QTabWidget, QToolBar, QVBoxLayout, QWidget, QLabel

ROOT = Path(__file__).resolve().parent


DOWNLOADS = None  # set in run(): ~/Downloads


class LocalOnlyPage(QWebEnginePage):
    def __init__(self, profile, origin, parent=None):
        super().__init__(profile, parent)
        self.origin = origin
        self.printRequested.connect(self.save_pdf)
        self.printRequestedByFrame.connect(lambda _frame: self.save_pdf())

    def save_pdf(self):  # «طباعة أو حفظ PDF» on a report page -> ~/Downloads/raqeeb-report-<run>.pdf
        query = self.url().query()
        rid = query.split('id=', 1)[1][:8] if 'id=' in query else 'page'
        target = Path(DOWNLOADS or Path.home() / 'Downloads') / f'raqeeb-report-{rid}.pdf'
        target.parent.mkdir(parents=True, exist_ok=True)
        self.printToPdf(str(target))
        self.runJavaScript("document.dispatchEvent(new CustomEvent('raqeeb-pdf', {detail: %s}))" % json.dumps(str(target)))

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


class BrowsePage(QWebEnginePage):
    def createWindow(self, kind):  # A5-001: target=_blank and window.open open here, in the same tab
        return self


STYLE = '''
QMainWindow,QTabWidget{background:#07111f}
QTabBar{background:#07111f}
QTabWidget::pane{border:0;background:#07111f}
QTabBar::tab{background:#0b1a2c;color:#8aa4bb;padding:8px 18px;border:1px solid #1d3a55;border-bottom:0;
  border-top-left-radius:8px;border-top-right-radius:8px;font-weight:600;margin-left:4px}
QTabBar::tab:selected{background:#10243a;color:#e6f1fa;border-color:#22d3ee}
QToolBar{background:#0b1a2c;border:0;border-bottom:1px solid #1d3a55;padding:6px;spacing:6px}
QToolButton{color:#e6f1fa;background:#10243a;border:1px solid #1d3a55;border-radius:8px;padding:4px 10px;font-size:15px}
QToolButton:hover{border-color:#22d3ee}
QLineEdit{background:#07111f;color:#e6f1fa;border:1px solid #1d3a55;border-radius:8px;padding:6px 10px;
  font-family:"JetBrains Mono",monospace;selection-background-color:#06424f}
QLineEdit:focus{border-color:#22d3ee}
QPushButton#audit{background:#22d3ee;color:#032029;font-weight:700;padding:7px 16px;border-radius:8px;border:0}
QPushButton#audit:hover{background:#5ee6f7}
QLabel#note{background:#0b1a2c;color:#8aa4bb;padding:4px 12px;border-bottom:1px solid #1d3a55}
'''


class Browser(QWidget):
    """Raqeeb's own browser tab. Any site may open here; it cannot reach the dashboard's storage or API token."""

    def __init__(self, profile, origin, on_audit, parent=None):
        super().__init__(parent)
        self.origin, self.on_audit, self.cookies = origin, on_audit, {}
        self.view = QWebEngineView(self)
        self.view.setPage(BrowsePage(profile, self.view))
        bar = QToolBar(self)
        for text, slot in (('→', self.view.back), ('←', self.view.forward), ('⟳', self.view.reload)):
            bar.addAction(text, slot)
        self.address = QLineEdit(self)
        self.address.setLayoutDirection(Qt.LeftToRight)
        self.address.setPlaceholderText('https://… أو http://localhost:8069/web')
        self.address.returnPressed.connect(self.go)
        bar.addWidget(self.address)
        self.audit = QPushButton('دقّق هذه الصفحة', self)
        self.audit.setObjectName('audit')
        self.audit.clicked.connect(self.start_audit)
        bar.addWidget(self.audit)
        self.note = QLabel(NOTE, self)  # A2-003: say what is kept before anyone presses the button
        self.note.setObjectName('note')
        self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(bar)
        layout.addWidget(self.note)
        layout.addWidget(self.view, 1)  # the page takes the room; the note stays one line high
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
        self.note.setText(self.on_audit(url, jar or None))  # no session -> nothing to hand over, no token needed


NOTE = ('التدقيق قراءة فقط. تُستخدم جلسة دخولك لهذا التدقيق فقط ولا تُحفظ؛ '
        'وتُحفظ لقطة الصفحة دليلًا مع التقرير في مجلد تقارير رقيب.')


def start_run(origin, url, cookies):
    """POST /api/run?mode=url as Raqeeb's own window: same-origin header plus the launch token. Returns (id, error)."""
    body = {'url': url, **({'cookies': cookies} if cookies else {})}
    req = Request(origin + '/api/run?mode=url', method='POST', data=json.dumps(body).encode(),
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

    global DOWNLOADS
    downloads = DOWNLOADS = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home() / 'Downloads')

    def save(item):  # reports go to ~/Downloads under a name that says what they are, never a browser dialog
        if not item.url().toString().startswith(origin + '/'):
            item.cancel()
            return
        path = item.url().path()
        run_id = path.split('/')[3][:8] if path.count('/') >= 4 else 'run'
        name = {'report.json': f'raqeeb-report-{run_id}.json', 'error.json': f'raqeeb-stopped-{run_id}.json',
                'audit.md': f'raqeeb-audit-{run_id}.md', 'runs.csv': 'raqeeb-runs.csv'}.get(path.rsplit('/', 1)[-1])
        item.setDownloadDirectory(str(downloads))
        if name:
            item.setDownloadFileName(name)
        item.accept()
    profile.downloadRequested.connect(save)

    browse = QWebEngineProfile('raqeeb-browse', app)  # the audited sites' own storage, apart from the dashboard
    browse.setPersistentStoragePath(str(Path(data_dir) / 'browse-profile'))
    browse.setCachePath(str(Path(data_dir) / 'browse-cache'))
    browse.setHttpAcceptLanguage('ar,en')

    def save_browse(item):  # A5-001: files the audited site offers go to ~/Downloads under their own name
        item.setDownloadDirectory(str(downloads))
        item.accept()
    browse.downloadRequested.connect(save_browse)

    win = Window(profile, origin, url)
    room = win.takeCentralWidget()
    tabs = QTabWidget(win)
    win.setStyleSheet(STYLE)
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
    reports = Window(profile, origin, origin + '/dashboard')
    reports_view = reports.takeCentralWidget()
    tabs.addTab(reports_view, 'التقارير')
    win.reports_window = reports  # keeps the page's owner alive
    tabs.currentChanged.connect(lambda i: reports_view.reload() if tabs.widget(i) is reports_view else None)
    win.setCentralWidget(tabs)
    win.tabs, win.browser = tabs, browser
    win.resize(1440, 940)
    win.show()
    app.aboutToQuit.connect(on_exit)
    tick = QTimer(app)  # lets Python run its SIGTERM/SIGINT handlers while Qt's event loop is running
    tick.timeout.connect(lambda: None)
    tick.start(250)
    return app.exec()
