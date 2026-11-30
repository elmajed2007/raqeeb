"""Raqeeb settings. Engine, provider and model are user settings (settings.json, 600), edited from the app's settings
screen, never constants in code. API keys live in the OS keyring (GNOME Keyring / Secret Service via `keyring`); only
when no keyring is available do they fall back to secrets.json (600). A key is never returned by the API, written to a
report or logged: status shows only whether one is saved and its last four characters.

Environment variables still override (CI, scripted runs): RAQEEB_ENGINE, RAQEEB_BU_LLM=provider:model,
RAQEEB_HEADED, and the provider's key variable.
"""
import json, os, re, threading
from pathlib import Path

PROVIDERS = {'anthropic': 'ANTHROPIC_API_KEY', 'openai': 'OPENAI_API_KEY', 'google': 'GOOGLE_API_KEY'}
ENGINES = ('playwright', 'browser-use')
DEFAULTS = {'engine': 'playwright', 'examiner': {'provider': 'anthropic', 'model': ''},
            'review': {'openai_model': '', 'claude_model': ''}, 'show_examiner_window': False}
MODEL_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}')
SERVICE = 'raqeeb'
_LOCK = threading.Lock()


class ConfigError(RuntimeError):
    """A run cannot start with the current settings; the message is shown to the user as is."""


def config_dir():
    base = os.environ.get('RAQEEB_CONFIG_DIR') or Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'raqeeb'
    return Path(base)


def _private_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- non-secret settings
def load():
    stored = _read(config_dir() / 'settings.json')
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in stored.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k].update({kk: vv for kk, vv in v.items() if kk in out[k]})
        elif k in out:
            out[k] = v
    return out


def validate(s):
    if s.get('engine') not in ENGINES:
        raise ValueError('محرك غير معروف')
    ex = s.get('examiner', {})
    if ex.get('provider') not in PROVIDERS:
        raise ValueError('مزوّد غير معروف')
    for model in (ex.get('model', ''), s['review'].get('openai_model', ''), s['review'].get('claude_model', '')):
        if not isinstance(model, str) or (model and not MODEL_RE.fullmatch(model)):
            raise ValueError('اسم نموذج غير صالح')
    if s['engine'] == 'browser-use' and ex.get('model', '').startswith('bu-'):
        raise ValueError('نماذج bu-* تمر عبر خدمة browser-use المدفوعة؛ اختر نموذجًا من مزوّدك')
    if not isinstance(s.get('show_examiner_window'), bool):
        raise ValueError('قيمة غير صالحة لإظهار نافذة الفاحص')


def save(update):
    with _LOCK:
        s = load()
        for k, v in update.items():
            if k in ('examiner', 'review') and isinstance(v, dict):
                s[k].update({kk: (vv.strip() if isinstance(vv, str) else vv) for kk, vv in v.items() if kk in s[k]})
            elif k in ('engine', 'show_examiner_window'):
                s[k] = v
        validate(s)
        _private_write(config_dir() / 'settings.json', s)
        return s


# ---------------------------------------------------------------- secrets
class KeyStore:
    def __init__(self):
        self.backend, self._kr = 'file', None
        if os.environ.get('RAQEEB_KEYRING', '1') != '0':
            try:
                import keyring
                from keyring.backends import fail
                kr = keyring.get_keyring()
                if not isinstance(kr, fail.Keyring) and getattr(kr, 'priority', 0) > 0:
                    keyring.get_password(SERVICE, '__probe__')  # unlocked and reachable?
                    self.backend, self._kr = 'keyring', keyring
            except Exception:  # no keyring package, no D-Bus session, or locked: fall back to the private file
                self.backend, self._kr = 'file', None

    @property
    def _file(self):
        return config_dir() / 'secrets.json'

    def get(self, provider):
        env = os.environ.get(PROVIDERS[provider], '').strip()
        if env:
            return env
        if self._kr:
            return self._kr.get_password(SERVICE, provider)
        return _read(self._file).get(provider)

    def set(self, provider, key):
        key = (key or '').strip()
        if provider not in PROVIDERS or not re.fullmatch(r'[\x21-\x7e]{20,400}', key):
            raise ValueError('مفتاح غير صالح')
        with _LOCK:
            if self._kr:
                self._kr.set_password(SERVICE, provider, key)
            else:
                data = _read(self._file)
                data[provider] = key
                _private_write(self._file, data)

    def delete(self, provider):
        with _LOCK:
            if self._kr:
                try:
                    self._kr.delete_password(SERVICE, provider)
                except Exception:
                    pass
            else:
                data = _read(self._file)
                if data.pop(provider, None) is not None:
                    _private_write(self._file, data)

    def status(self):
        out = {}
        for p, var in PROVIDERS.items():
            if os.environ.get(var, '').strip():
                out[p] = {'saved': True, 'source': 'env', 'last4': os.environ[var].strip()[-4:]}
                continue
            k = self.get(p)
            out[p] = {'saved': bool(k), 'source': self.backend if k else None, 'last4': k[-4:] if k else None}
        return out


def public_view():
    """Everything the settings screen may show: settings + key status, never a key."""
    store = KeyStore()
    return {**load(), 'keys': store.status(), 'key_backend': store.backend, 'providers': list(PROVIDERS)}


def apply(update):
    """Save from the settings screen: {'engine','examiner','review','show_examiner_window','keys':{provider: str|None}}."""
    keys = update.pop('keys', None) or {}
    if not isinstance(keys, dict) or any(p not in PROVIDERS for p in keys):
        raise ValueError('مزوّد غير معروف')
    saved = save(update)
    store = KeyStore()
    for provider, key in keys.items():
        if key is None:
            store.delete(provider)
        elif key.strip():
            store.set(provider, key)
    return saved


# ---------------------------------------------------------------- what a run uses
def effective():
    """Engine/provider/model for this run, env overriding settings. No key here."""
    s = load()
    engine = os.environ.get('RAQEEB_ENGINE', '').strip() or s['engine']
    provider, model = s['examiner']['provider'], s['examiner']['model']
    env_llm = os.environ.get('RAQEEB_BU_LLM', '').strip()
    if env_llm and ':' in env_llm:
        provider, model = env_llm.split(':', 1)
    headed = os.environ.get('RAQEEB_HEADED', '').strip()
    return {'engine': engine, 'provider': provider, 'model': model,
            'show_examiner_window': headed == '1' if headed else bool(s['show_examiner_window'])}


def migrate_env_file(path):
    """0.5 kept keys in ~/.config/raqeeb/env; move them into the key store and drop them from that file."""
    if not path.exists():
        return
    lines, moved, store = [], False, None
    for line in path.read_text(encoding='utf-8').splitlines():
        name, _, value = line.partition('=')
        provider = next((p for p, var in PROVIDERS.items() if var == name.strip()), None)
        if provider and value.strip():
            store = store or KeyStore()
            store.set(provider, value.strip().strip('"\''))
            moved = True
        else:
            lines.append(line)
    if moved:
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        os.chmod(path, 0o600)


# ---------------------------------------------------------------- platform sign-ins (0.9)
# One entry per platform origin. The username lives in sites.json (600); the password in the keyring (or the private
# secrets file), under "site:<origin>". Neither ever appears in a report, the ledger, the events or the API.
ORIGIN_RE = re.compile(r'https?://[A-Za-z0-9.-]+(:\d{1,5})?')


def _sites_file():
    return config_dir() / 'sites.json'


def _secret_name(origin):
    return 'site:' + origin


def sites():
    """Public view: origin, username, whether a password is saved. Never the password."""
    store = KeyStore()
    return [{'origin': o, 'username': v.get('username', ''), 'password_saved': bool(_site_password(store, o))}
            for o, v in sorted(_read(_sites_file()).items())]


def _site_password(store, origin):
    if store._kr:
        return store._kr.get_password(SERVICE, _secret_name(origin))
    return _read(store._file).get(_secret_name(origin))


def set_site(origin, username, password=None):
    origin = (origin or '').strip().rstrip('/')
    if not ORIGIN_RE.fullmatch(origin):
        raise ValueError('عنوان المنصة يجب أن يكون مثل https://erp.example.com أو http://localhost:8069')
    username = (username or '').strip()
    if not 0 < len(username) <= 200:
        raise ValueError('اسم المستخدم مطلوب')
    if password is not None and not 0 < len(password) <= 500:
        raise ValueError('كلمة المرور غير صالحة')
    store = KeyStore()
    with _LOCK:
        data = _read(_sites_file())
        data[origin] = {'username': username}
        _private_write(_sites_file(), data)
        if password is not None:
            if store._kr:
                store._kr.set_password(SERVICE, _secret_name(origin), password)
            else:
                sec = _read(store._file)
                sec[_secret_name(origin)] = password
                _private_write(store._file, sec)


def delete_site(origin):
    store = KeyStore()
    with _LOCK:
        data = _read(_sites_file())
        if data.pop(origin, None) is not None:
            _private_write(_sites_file(), data)
        if store._kr:
            try:
                store._kr.delete_password(SERVICE, _secret_name(origin))
            except Exception:
                pass
        else:
            sec = _read(store._file)
            if sec.pop(_secret_name(origin), None) is not None:
                _private_write(store._file, sec)


def site_login(origin):
    """(username, password) for a run, or ConfigError with what is missing."""
    entry = _read(_sites_file()).get(origin)
    password = _site_password(KeyStore(), origin) if entry else None
    if not entry or not password:
        raise ConfigError(f'لا توجد بيانات دخول محفوظة للمنصة {origin}؛ أضفها في «⚙ الإعدادات» ← «المنصات وبيانات الدخول»')
    return entry['username'], password
