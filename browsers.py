"""Browser launch shared by every mode: one Chromium process per role, Arabic UI, no calls home."""
import os

# A2-003: keep Chromium from calling home while it tests a local fixture.
CHROMIUM_ARGS = ['--disable-background-networking', '--disable-component-update', '--disable-sync',
                 '--disable-default-apps', '--disable-domain-reliability', '--disable-client-side-phishing-detection',
                 '--no-first-run', '--no-default-browser-check', '--lang=ar', '--disable-translate',
                 '--disable-features=OptimizationHints,MediaRouter,Translate,AutofillServerCommunication,'
                 'CertificateTransparencyComponentUpdater']
STEP_TIMEOUT_MS = 3500
BROWSER_ENV = {'LANGUAGE': 'ar'}  # Chrome on Linux takes its UI language from LANGUAGE: Arabic UI, no translate prompt


def headed(role):
    """Settings «إظهار نافذة الفاحص» (or RAQEEB_HEADED=1): show the examiner's browser; the reviewer stays hidden."""
    from settings import effective
    return role == 'examiner' and effective()['show_examiner_window']


def launch(pw, role='examiner'):
    return pw.chromium.launch(executable_path=os.environ.get('RAQEEB_CHROMIUM') or None, args=CHROMIUM_ARGS,
                              headless=not headed(role), env={**os.environ, **BROWSER_ENV})
