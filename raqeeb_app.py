"""Raqeeb desktop window on Qt WebEngine: the dashboard and the live view of the examiner's browser in one app, with
its own engine and profile (~/.local/share/raqeeb/qt-profile). It never opens the user's browser: it navigates only
inside the local Raqeeb origin; evidence opens in a Raqeeb window; the signed report is saved to ~/Downloads.
"""
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMainWindow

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

    win = Window(profile, origin, url)
    win.resize(1280, 940)
    win.show()
    app.aboutToQuit.connect(on_exit)
    tick = QTimer(app)  # lets Python run its SIGTERM/SIGINT handlers while Qt's event loop is running
    tick.timeout.connect(lambda: None)
    tick.start(250)
    return app.exec()
