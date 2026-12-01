"""Audit modes (ADR-004): one interface, one registry.

A mode turns a request into a run plan (`prepare`), runs BASEER and BURHAN (`run`), and owns its report schema
(`validate`) and judge (`judge`). run.py knows only this registry: adding a mode means adding a class here.
"""
from dataclasses import dataclass, field
from pathlib import Path


class Forbidden(ValueError):
    """A request refused for who sent it (403), not for what it contains (400)."""


@dataclass
class Request:
    name: str            # the mode name in the URL: normal, fault, url, platform
    body: dict           # parsed JSON body ({} when none)
    app_header: str | None
    app_token: str
    origin: str          # Raqeeb's own origin


@dataclass
class Context:
    run: str
    folder: Path
    emit: object
    ledger: list
    frame: object
    origin: str
    secrets: list = field(default_factory=list)  # values to redact from any error text


class Fixture:
    type, names = 'fixture', ('normal', 'fault')

    def prepare(self, req):
        return {'scenario': req.name}, None  # the built-in scenario takes no input

    def run(self, ctx, args):
        from engine import examiner_label, execute
        cases = execute(ctx.origin, args['scenario'], ctx.folder, ctx.emit, ctx.ledger, ctx.frame)
        ctx.emit('reviewer', 'مطابقة الملاحظات مع المرجع الحتمي وبصمات الأدلة')
        return cases, {'type': 'fixture', 'environment': 'محاكاة محلية مع بيانات اصطناعية', 'examiner': examiner_label(),
                       'reviewer': 'إعادة تنفيذ مستقلة في متصفح B + مرجع حتمي، ليست نموذج ذكاء اصطناعي'}

    @staticmethod
    def validate(cases):
        from fixture import validate
        validate(cases)

    @staticmethod
    def judge(cases, folder):
        from fixture import judge
        return judge(cases, folder)


class Site:
    type, names = 'site', ('url',)

    def prepare(self, req):
        from site_audit import plan, public_url, validate_url
        if set(req.body) - {'url', 'cookies'}:
            raise ValueError('صيغة غير صالحة')
        url = validate_url(req.body.get('url'), req.origin)
        cookies = req.body.get('cookies')
        if cookies is not None:  # only Raqeeb's own window, with its launch token, may hand over a session
            if not req.app_token or req.app_header != req.app_token:
                raise Forbidden('نافذة رقيب هذه لا تطابق خادم رقيب العامل؛ أغلق كل نوافذ رقيب وافتحه من جديد'
                                if req.app_header else 'جلسة الدخول تُمرَّر من مستعرض رقيب فقط')
            if not isinstance(cookies, list):
                raise ValueError('صيغة غير صالحة')
        return {'url': url, 'cookies': cookies}, {'plan': plan(), 'target': public_url(url)}

    def run(self, ctx, args):
        from settings import effective
        from site_audit import execute_site, public_url
        if effective()['engine'] == 'browser-use':
            ctx.emit('examiner', 'تنبيه: محرك الذكاء الاصطناعي المختار لا يُستخدم في تدقيق الروابط في هذا الإصدار؛ الفحوص حتمية')
        ctx.secrets.extend(str(c.get('value', '')) for c in args['cookies'] or [] if isinstance(c, dict))
        cases = execute_site(args['url'], args['cookies'], ctx.folder, ctx.emit, ctx.ledger, ctx.frame)
        args['cookies'] = None  # cookies live only in this call
        ctx.emit('reviewer', 'مطابقة نتيجتي الفحص في المتصفحين مع القواعد وبصمة الدليل')
        return cases, {'type': 'site', 'target': public_url(args['url']),
                       'environment': 'تدقيق قراءة فقط لرابط حقيقي: فتح وفحص دون نقر أو إدخال أو إرسال',
                       'examiner': 'Playwright / Chromium (متصفح A) · فحوص حتمية',
                       'reviewer': 'إعادة الفحص مستقلًّا في متصفح B + قواعد حتمية، ليست نموذج ذكاء اصطناعي'}

    @staticmethod
    def validate(cases):
        from site_audit import validate
        validate(cases)

    @staticmethod
    def judge(cases, folder):
        from site_audit import judge
        return judge(cases, folder)


class Platform:
    type, names = 'platform', ('platform',)

    def prepare(self, req):
        from platform_audit import plan, platforms, writes
        from settings import ConfigError, site_login
        if set(req.body) - {'platform', 'confirm_write'}:
            raise ValueError('صيغة غير صالحة')
        found = platforms()
        if not isinstance(req.body.get('platform'), str) or req.body['platform'] not in found:
            raise ValueError('منصة غير معروفة')
        pid, p = req.body['platform'], found[req.body['platform']]
        confirmed = req.body.get('confirm_write') is True
        if writes(p) and not confirmed:  # ADR-003: production writes need an explicit yes, every run
            raise ValueError('هذا التشغيل يُدخل بيانات في المنصة؛ أكّد الكتابة أولًا')
        try:
            site_login(p['origin'])  # say it now, not after the browsers start
        except ConfigError as e:
            raise ValueError(str(e)) from None
        return {'pid': pid, 'platform': p, 'confirmed': confirmed}, {'plan': plan(p), 'target': p['origin']}

    def run(self, ctx, args):
        from platform_audit import execute_platform
        pid, p, confirmed = args['pid'], args['platform'], args['confirmed']
        ctx.emit('examiner', f"المنصة: {p['name']} · {p['origin']}")
        cases = execute_platform(pid, p, ctx.run[:6], ctx.folder, ctx.emit, ctx.ledger, ctx.frame, confirmed, ctx.secrets)
        ctx.emit('reviewer', 'مطابقة ما رآه بصير وبرهان مع القيم المرجعية وبصمات الأدلة')
        rpc = p.get('reviewer')
        reviewer = ('برهان يقرأ البيانات المخزّنة عبر واجهة Odoo XML-RPC للقراءة فقط، وما لا يُقرأ منها يقرؤه في متصفح B مستقل'
                    if rpc else 'متصفح B مستقل يقرأ الأثر فقط دون تكرار الإدخال')
        return cases, {'type': 'platform', 'platform': pid, 'target': p['origin'], 'platform_name': p['name'],
                       'writes_confirmed': bool(confirmed),
                       'environment': 'منصة حقيقية بحساب المستخدم' + (' · أكّد المستخدم الكتابة لهذا التشغيل' if confirmed else ' · قراءة فقط'),
                       'examiner': 'Playwright / Chromium (متصفح A) · دخول وإدخال بيانات بخطوات ملف المنصة',
                       'reviewer': reviewer + ' + قيم مرجعية، ليس نموذج ذكاء اصطناعي'}

    @staticmethod
    def validate(cases):
        from platform_audit import validate
        validate(cases)

    @staticmethod
    def judge(cases, folder):
        from platform_audit import judge
        return judge(cases, folder)


def load_verified(path, trusted_key=None):
    """Read a report, refuse it unless its signature verifies, then re-judge it from its own observations.
    Returns (report, re-judged review). The stored verdict is never trusted on its own."""
    import json
    from signing import REPORT_MAX, verify
    path = Path(path)
    if path.stat().st_size > REPORT_MAX:
        raise ValueError('report exceeds size cap')
    body = verify(json.loads(path.read_text(encoding='utf-8')), path.parent.parent, trusted_key)
    mode = for_report(body)
    mode.validate(body.get('cases'))
    return body, mode.judge(body['cases'], path.parent)


REGISTRY = {m.type: m for m in (Fixture(), Site(), Platform())}
BY_NAME = {n: m for m in REGISTRY.values() for n in m.names}


def for_report(body):
    """Reports up to 0.9 carry no type for the built-in fixture."""
    kind = body.get('type', 'fixture') if isinstance(body, dict) else None
    if kind not in REGISTRY:
        raise ValueError('unknown report type')
    return REGISTRY[kind]
