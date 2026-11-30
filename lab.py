"""منصة الفواتير التجريبية — Raqeeb's own target for sign-in, data entry and analysis (0.9).

A tiny Arabic invoicing app with a login, served by run.py on the next port up. Two copies share one server:
/normal/... behaves correctly; /fault/... carries deliberate defects whose right answers are known in advance:
  - an invoice total ignores the quantity (total = unit price),
  - the list footer leaves out the last row,
  - a zero quantity is accepted.
Data lives in memory and resets when Raqeeb restarts. Demo account: demo / raqeeb-lab.
"""
import html, secrets, threading
from urllib.parse import parse_qs, quote

USER, PASSWORD = 'demo', 'raqeeb-lab'
STORE = {'normal': [], 'fault': []}
SESSIONS = {}
LOCK = threading.Lock()

PAGE = '''<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><title>{title} — منصة الفواتير التجريبية</title>
<style>body{{font-family:system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#1b2a3a}}
nav a{{margin-inline-end:14px}}table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #ccd;padding:6px;text-align:start}}
label{{display:block;margin:8px 0}}input{{padding:6px;font:inherit}}.alert{{color:#b00020}}.hint{{color:#667}}</style></head>
<body><header><strong>منصة الفواتير التجريبية</strong> <span class="hint">({mode_ar})</span>{nav}</header><main>{body}</main></body></html>'''


def _page(mode, title, body, nav=True):
    links = (f'<nav><a href="/{mode}/invoices">الفواتير</a><a href="/{mode}/invoices/new">فاتورة جديدة</a>'
             f'<a href="/{mode}/logout">خروج</a></nav>') if nav else ''
    mode_ar = 'سليمة' if mode == 'normal' else 'فيها أعطال مقصودة'
    return PAGE.format(title=html.escape(title), mode_ar=mode_ar, nav=links, body=body).encode()


def _num(text):
    try:
        return float(str(text).strip())
    except ValueError:
        return None


def _fmt(n):
    return str(int(n)) if float(n).is_integer() else f'{n:.2f}'


def app(env, start):
    path, method = env['PATH_INFO'], env['REQUEST_METHOD']
    parts = path.strip('/').split('/')
    mode = parts[0] if parts and parts[0] in STORE else None

    def send(body, status='200 OK', headers=()):
        start(status, [('Content-Type', 'text/html; charset=utf-8'), ('X-Content-Type-Options', 'nosniff'),
                       ('X-Frame-Options', 'DENY'), *headers])
        return [body]

    def redirect(to, headers=()):
        start('303 See Other', [('Location', to), *headers])
        return [b'']

    if not mode:
        return send(_page('normal', 'رقيب', '<h1>منصة الفواتير التجريبية</h1><p><a href="/normal/login">النسخة السليمة</a> · '
                                            '<a href="/fault/login">النسخة التي فيها أعطال</a></p>', nav=False))
    rest = '/'.join(parts[1:])
    cookie = {k.strip(): v for k, _, v in (c.partition('=') for c in env.get('HTTP_COOKIE', '').split(';')) if k.strip()}
    signed_in = SESSIONS.get(cookie.get('lab_sid')) == USER
    form = {}
    if method == 'POST':
        size = int(env.get('CONTENT_LENGTH') or 0)
        form = {k: v[0] for k, v in parse_qs(env['wsgi.input'].read(min(size, 10000)).decode()).items()}

    if rest == 'login':
        error = ''
        if method == 'POST':
            if form.get('login') == USER and form.get('password') == PASSWORD:
                sid = secrets.token_hex(16)
                SESSIONS[sid] = USER
                return redirect(f'/{mode}/invoices', [('Set-Cookie', f'lab_sid={sid}; Path=/; HttpOnly; SameSite=Lax')])
            error = '<p class="alert" role="alert">اسم المستخدم أو كلمة المرور غير صحيحة</p>'
        return send(_page(mode, 'الدخول', f'<h1>تسجيل الدخول</h1>{error}<form method="post">'
                          '<label>اسم المستخدم <input name="login" autocomplete="username"></label>'
                          '<label>كلمة المرور <input name="password" type="password" autocomplete="current-password"></label>'
                          '<button type="submit">دخول</button></form><p class="hint">حساب التجربة: demo / raqeeb-lab</p>', nav=False))
    if rest == 'logout':
        SESSIONS.pop(cookie.get('lab_sid'), None)
        return redirect(f'/{mode}/login')
    if not signed_in:
        return redirect(f'/{mode}/login')

    if rest == 'invoices/new':
        error = ''
        if method == 'POST':
            customer, qty, unit = form.get('customer', '').strip(), _num(form.get('qty', '')), _num(form.get('unit', ''))
            if not customer:
                error = 'اسم العميل مطلوب'
            elif qty is None or unit is None:
                error = 'الكمية وسعر الوحدة رقمان'
            elif qty <= 0 and mode == 'normal':  # fault: a zero quantity slips through
                error = 'الكمية يجب أن تكون أكبر من صفر'
            elif unit <= 0:
                error = 'سعر الوحدة يجب أن يكون أكبر من صفر'
            else:
                total = unit if mode == 'fault' else qty * unit  # fault: the total ignores the quantity
                with LOCK:
                    STORE[mode].append({'customer': customer, 'qty': qty, 'unit': unit, 'total': total})
                return redirect(f'/{mode}/invoices?customer=' + quote(customer))
        err = f'<p class="alert" role="alert">{html.escape(error)}</p>' if error else ''
        return send(_page(mode, 'فاتورة جديدة', f'<h1>فاتورة جديدة</h1>{err}<form method="post">'
                          '<label>العميل <input name="customer"></label><label>الكمية <input name="qty" inputmode="decimal"></label>'
                          '<label>سعر الوحدة <input name="unit" inputmode="decimal"></label><button type="submit">حفظ</button></form>'))
    if rest == 'invoices':
        q = parse_qs(env.get('QUERY_STRING', '')).get('customer', [''])[0]
        with LOCK:
            rows = [r for r in STORE[mode] if not q or r['customer'] == q]
        shown = rows[:-1] if mode == 'fault' and len(rows) > 1 else rows  # fault: the footer forgets the last row
        foot = sum(r['total'] for r in shown)
        body = ''.join(f'<tr data-row><td data-customer>{html.escape(r["customer"])}</td><td>{_fmt(r["qty"])}</td>'
                       f'<td>{_fmt(r["unit"])}</td><td data-total>{_fmt(r["total"])}</td></tr>' for r in rows)
        return send(_page(mode, 'الفواتير', '<h1>الفواتير</h1><table><thead><tr><th>العميل</th><th>الكمية</th><th>سعر الوحدة</th>'
                          f'<th>الإجمالي</th></tr></thead><tbody>{body}</tbody><tfoot><tr><th colspan="3">مجموع الفواتير</th>'
                          f'<th data-sum>{_fmt(foot)}</th></tr></tfoot></table>'))
    return send(_page(mode, 'غير موجود', '<h1>غير موجود</h1>'), '404 Not Found')
