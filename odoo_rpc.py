"""BURHAN's independent read channel (0.10, ADR-004): read what the platform stored, not what its pages show.

BASEER reads the user interface; BURHAN, with this channel, reads the records through Odoo's XML-RPC API. The two
cannot share a selector or rendering mistake, so when they agree the agreement is evidence, and when the page and the
stored data differ the report says which is which.

Read-only by construction: the only calls are `authenticate`, `search_count` and `search_read`, and each goes
through the PolicyGate (action `rpc`), which refuses any other method. The password is sent to the platform and
nowhere else; the ledger shows "••••".
"""
import re, xmlrpc.client

from settings import ConfigError

TIMEOUT_S = 15
OPS = {'count': 'search_count', 'value': 'search_read', 'sum': 'search_read'}
DOMAIN_OPS = {'=', '!=', 'ilike', 'like', 'in', 'not in', '>', '<', '>=', '<='}


class _Timeout:
    def make_connection(self, host):
        conn = super().make_connection(host)
        conn.timeout = TIMEOUT_S
        return conn


class _Http(_Timeout, xmlrpc.client.Transport):
    pass


class _Https(_Timeout, xmlrpc.client.SafeTransport):
    pass


def _proxy(origin, path):
    transport = _Https() if origin.startswith('https://') else _Http()
    return xmlrpc.client.ServerProxy(origin + path, transport=transport, allow_none=True)


def check_spec(spec, where):
    """A read in a platform file: {"op": "count"|"value"|"sum", "model", "domain": [[field, op, value], ...], "field"?}."""
    if not isinstance(spec, dict) or spec.get('op') not in OPS or set(spec) - {'op', 'model', 'domain', 'field'}:
        raise ValueError(f'{where}: قراءة RPC غير صالحة')
    if not re.fullmatch(r'[a-z][a-z0-9_.]{0,63}', str(spec.get('model', ''))):
        raise ValueError(f'{where}: model غير صالح')
    if (spec['op'] == 'count') == ('field' in spec):
        raise ValueError(f'{where}: field مطلوب مع value و sum فقط')
    if 'field' in spec and not re.fullmatch(r'[a-z][a-z0-9_.]{0,63}', str(spec['field'])):
        raise ValueError(f'{where}: field غير صالح')
    dom = spec.get('domain', [])
    if not isinstance(dom, list) or any(not isinstance(t, list) or len(t) != 3 or not isinstance(t[0], str)
                                        or t[1] not in DOMAIN_OPS for t in dom):
        raise ValueError(f'{where}: domain يقبل شروطًا ثلاثية [حقل، عملية، قيمة] فقط')


def _sub(x, run):
    if isinstance(x, str):
        return x.replace('{run}', run)
    if isinstance(x, list):
        return [_sub(v, run) for v in x]
    return x


def fmt(v):
    """Odoo values as the page would show them: 360.0 -> '360', a many2one [id, name] -> name, False -> None."""
    if v is None or v is False:
        return None
    if isinstance(v, list) and len(v) == 2 and isinstance(v[1], str):
        return v[1]
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(round(v, 6))
    return str(v)


class Channel:
    name = 'odoo-rpc'

    def __init__(self, origin, db, user, password, gate):
        self.origin, self.db, self.user, self.gate = origin, db, user, gate
        self._password, self.uid = password, None

    def login(self):
        def act(_step):
            try:
                uid = _proxy(self.origin, '/xmlrpc/2/common').authenticate(self.db, self.user, self._password, {})
            except (OSError, xmlrpc.client.Error) as e:
                raise ConfigError(f'تعذّر وصول برهان إلى واجهة RPC في {self.origin}: {type(e).__name__}') from None
            if not uid:
                raise ConfigError(f'رفضت المنصة دخول برهان عبر RPC بالحساب «{self.user}» على قاعدة «{self.db}»')
            self.uid = uid
        self.gate.run('reviewer', 'signin', {'action': 'login', 'user': self.user, 'password': '••••'}, act)

    def read(self, case_id, spec, run):
        method, model = OPS[spec['op']], spec['model']
        domain = _sub(spec.get('domain', []), run)
        out = {}

        def act(_step):
            obj = _proxy(self.origin, '/xmlrpc/2/object')
            if method == 'search_count':
                out['v'] = str(obj.execute_kw(self.db, self.uid, self._password, model, method, [domain]))
                return
            rows = obj.execute_kw(self.db, self.uid, self._password, model, method, [domain],
                                  {'fields': [spec['field']], 'order': 'id asc'})
            values = [r.get(spec['field']) for r in rows]
            if spec['op'] == 'value':
                out['v'] = fmt(values[0]) if values else None
            else:
                nums = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
                out['v'] = fmt(float(sum(nums))) if len(nums) == len(values) else None
        try:
            self.gate.run('reviewer', case_id, {'action': 'rpc', 'model': model, 'method': method}, act)
        except PermissionError:
            raise
        except Exception:
            return None  # an unreadable value is a missing reading -> review, never a pass
        return out.get('v')

    def close(self):
        self._password = None
