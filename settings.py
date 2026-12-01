"""Raqeeb settings. Engine, provider and model are user settings (settings.json, 600), edited from the app's settings
screen, never constants in code. API keys live in the OS keyring (GNOME Keyring / Secret Service via `keyring`); only
when no keyring is available do they fall back to secrets.json (600). A key is never returned by the API, written to a
report or logged: status shows only whether one is saved and its last four characters.

Environment variables still override (CI, scripted runs): RAQEEB_ENGINE, RAQEEB_BU_LLM=provider:model,
RAQEEB_HEADED, and the provider's key variable.

Models (0.11): any number of AI models, each {id, name, kind, model, base_url?}. kind is anthropic, openai, google or
openai-compatible (any service that speaks the OpenAI chat API: OpenRouter, DeepSeek, Qwen, Mistral, Groq, Azure, or a
model on this computer through Ollama / LM Studio). Roles say which model leads BASEER and which models review a
report. Each model's key is stored under "model:<id>"; a model of a built-in kind without its own key uses its
provider's key. The older single examiner/review fields remain an alias kept in step with the registry.
"""
import json, os, re, threading
from pathlib import Path

PROVIDERS = {'anthropic': 'ANTHROPIC_API_KEY', 'openai': 'OPENAI_API_KEY', 'google': 'GOOGLE_API_KEY'}
ENGINES = ('playwright', 'browser-use')
DEFAULTS = {'engine': 'playwright', 'examiner': {'provider': 'anthropic', 'model': ''},
            'review': {'openai_model': '', 'claude_model': ''}, 'show_examiner_window': False,
            'models': [], 'roles': {'examiner': '', 'review': []}}
MODEL_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}')
KINDS = ('anthropic', 'openai', 'google', 'openai-compatible')
MODEL_ID_RE = re.compile(r'[a-z0-9][a-z0-9-]{0,39}')
MAX_MODELS, MAX_REVIEWERS = 20, 5
PROVIDER_KEY_RE, MODEL_KEY_RE = re.compile(r'[\x21-\x7e]{20,400}'), re.compile(r'[\x21-\x7e]{8,400}')
LEGACY_REVIEW = {'openai_model': ('review-openai', 'openai', 'مراجعة · OpenAI'),
                 'claude_model': ('review-claude', 'anthropic', 'مراجعة · Claude')}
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
def _legacy_models(s):
    """Settings saved before 0.11 have no registry: derive it from the single examiner and review fields."""
    models, roles = [], {'examiner': '', 'review': []}
    ex = s['examiner']
    if ex.get('model'):
        models.append({'id': 'examiner', 'name': 'بصير · ' + ex['provider'], 'kind': ex['provider'], 'model': ex['model']})
        roles['examiner'] = 'examiner'
    for field, (mid, kind, name) in LEGACY_REVIEW.items():
        if s['review'].get(field):
            models.append({'id': mid, 'name': name, 'kind': kind, 'model': s['review'][field]})
            roles['review'].append(mid)
    return models, roles


def load():
    stored = _read(config_dir() / 'settings.json')
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in stored.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k].update({kk: vv for kk, vv in v.items() if kk in out[k]})
        elif k in out:
            out[k] = v
    if 'models' not in stored:
        out['models'], out['roles'] = _legacy_models(out)
    return out


def find_model(s, mid):
    return next((m for m in s['models'] if m['id'] == mid), None)


def _upsert(s, entry):
    s['models'] = [m for m in s['models'] if m['id'] != entry['id']] + [entry]


def _sync_legacy(s, update):
    """The single examiner/review fields (API before 0.11, env, scripts) edit the matching registry entries."""
    if 'examiner' in update:
        ex = s['examiner']
        if ex.get('model'):
            _upsert(s, {'id': 'examiner', 'name': 'بصير · ' + ex['provider'], 'kind': ex['provider'], 'model': ex['model']})
            s['roles']['examiner'] = 'examiner'  # an explicit examiner model (API, scripts) takes the role
        else:
            s['models'] = [m for m in s['models'] if m['id'] != 'examiner']
            if s['roles']['examiner'] == 'examiner':
                s['roles']['examiner'] = ''
    if 'review' in update:  # the two legacy reviewers change; reviewers chosen from the registry stay
        legacy = {mid for mid, _, _ in LEGACY_REVIEW.values()}
        ids = [r for r in s['roles']['review'] if r not in legacy]
        for field, (mid, kind, name) in LEGACY_REVIEW.items():
            if s['review'].get(field):
                _upsert(s, {'id': mid, 'name': name, 'kind': kind, 'model': s['review'][field]})
                ids.append(mid)
            else:
                s['models'] = [m for m in s['models'] if m['id'] != mid]
        s['roles']['review'] = ids[:MAX_REVIEWERS]


def _mirror_legacy(s):
    """Keep the legacy fields a true view of the registry: a removed or unassigned model leaves no stale name behind
    (otherwise a run could still reach a model the user deleted)."""
    lead = find_model(s, s['roles']['examiner'])
    if lead and lead['kind'] in PROVIDERS:
        s['examiner'] = {'provider': lead['kind'], 'model': lead['model']}
    else:
        s['examiner']['model'] = ''
    for field, (mid, _, _) in LEGACY_REVIEW.items():
        m = find_model(s, mid)
        s['review'][field] = m['model'] if m and mid in s['roles']['review'] else ''


def check_base_url(url):
    """https anywhere; plain http only to this computer (a local model). No query, fragment or credentials."""
    label = r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?'
    m = re.fullmatch(rf'(?:https://{label}(?:\.{label})*|http://(?:localhost|127\.0\.0\.1|\[::1\]))(?::(\d{{1,5}}))?'
                     r'(/[A-Za-z0-9._~/-]*)?', url) if isinstance(url, str) and len(url) <= 200 else None
    if not m or (m.group(1) and not 0 < int(m.group(1)) <= 65535):
        raise ValueError('عنوان الخدمة يجب أن يبدأ بـ https://، أو http://localhost لنموذج على جهازك')
    return url.rstrip('/')


def _check_models(s):
    models = s.get('models')
    if not isinstance(models, list) or len(models) > MAX_MODELS:
        raise ValueError(f'قائمة النماذج غير صالحة (حتى {MAX_MODELS})')
    seen, names = set(), set()
    for m in models:
        if not isinstance(m, dict) or set(m) - {'id', 'name', 'kind', 'model', 'base_url'}:
            raise ValueError('نموذج بحقول غير معروفة')
        if not isinstance(m.get('id'), str) or not MODEL_ID_RE.fullmatch(m['id']) or m['id'] in seen:
            raise ValueError('معرّف نموذج غير صالح أو مكرر')
        seen.add(m['id'])
        if not isinstance(m.get('name'), str) or not 0 < len(m['name'].strip()) <= 60:
            raise ValueError('اسم النموذج المعروض مطلوب (حتى 60 حرفًا)')
        if m['name'].strip().casefold() in names:
            raise ValueError(f'الاسم «{m["name"].strip()}» مستعمل لنموذج آخر')
        names.add(m['name'].strip().casefold())
        if m.get('kind') not in KINDS:
            raise ValueError('نوع مزوّد غير معروف')
        if not isinstance(m.get('model'), str) or not MODEL_RE.fullmatch(m['model']):
            raise ValueError('اسم نموذج غير صالح')
        if (m['kind'] == 'openai-compatible') != ('base_url' in m):
            raise ValueError('عنوان الخدمة مطلوب للمزوّد المتوافق مع OpenAI فقط')
        if 'base_url' in m:
            m['base_url'] = check_base_url(m['base_url'])
    roles = s.get('roles')
    if not isinstance(roles, dict) or set(roles) != {'examiner', 'review'}:
        raise ValueError('أدوار غير صالحة')
    if roles['examiner'] and roles['examiner'] not in seen:
        raise ValueError('نموذج بصير غير موجود في القائمة')
    rv = roles['review']
    if not isinstance(rv, list) or len(rv) > MAX_REVIEWERS or len(set(rv)) != len(rv) or any(r not in seen for r in rv):
        raise ValueError(f'نماذج المراجعة يجب أن تكون من القائمة (حتى {MAX_REVIEWERS})')


def validate(s):
    if s.get('engine') not in ENGINES:
        raise ValueError('محرك غير معروف')
    ex = s.get('examiner', {})
    if ex.get('provider') not in PROVIDERS:
        raise ValueError('مزوّد غير معروف')
    for model in (ex.get('model', ''), s['review'].get('openai_model', ''), s['review'].get('claude_model', '')):
        if not isinstance(model, str) or (model and not MODEL_RE.fullmatch(model)):
            raise ValueError('اسم نموذج غير صالح')
    _check_models(s)
    lead = find_model(s, s['roles']['examiner'])
    if s['engine'] == 'browser-use' and (ex.get('model', '') if not lead else lead['model']).startswith('bu-'):
        raise ValueError('نماذج bu-* تمر عبر خدمة browser-use المدفوعة؛ اختر نموذجًا من مزوّدك')
    if not isinstance(s.get('show_examiner_window'), bool):
        raise ValueError('قيمة غير صالحة لإظهار نافذة الفاحص')


def save(update):
    with _LOCK:
        s = load()
        for k, v in update.items():
            if k in ('examiner', 'review') and isinstance(v, dict):
                s[k].update({kk: (vv.strip() if isinstance(vv, str) else vv) for kk, vv in v.items() if kk in s[k]})
            elif k in ('engine', 'show_examiner_window', 'models', 'roles'):
                s[k] = json.loads(json.dumps(v))
        if not isinstance(s['examiner'], dict) or s['examiner'].get('provider') not in PROVIDERS:
            raise ValueError('مزوّد غير معروف')
        _sync_legacy(s, update)
        validate(s)
        _mirror_legacy(s)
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
        if provider not in PROVIDERS or not PROVIDER_KEY_RE.fullmatch(key):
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

    # ---- per-model keys (0.11)
    def _raw(self, name):
        if self._kr:
            return self._kr.get_password(SERVICE, name)
        return _read(self._file).get(name)

    def model_key(self, m):
        """(key, source) for a registry model: env var of its provider kind, its own key, else its provider's key."""
        var = PROVIDERS.get(m['kind'])
        if var and os.environ.get(var, '').strip():
            return os.environ[var].strip(), 'env'
        own = self._raw('model:' + m['id'])
        if own:
            return own, self.backend
        if var:
            shared = self._raw(m['kind'])
            if shared:
                return shared, 'provider'
        return None, None

    def set_model_key(self, mid, key):
        key = (key or '').strip()
        if not MODEL_ID_RE.fullmatch(mid or '') or not MODEL_KEY_RE.fullmatch(key):
            raise ValueError('مفتاح غير صالح')
        with _LOCK:
            if self._kr:
                self._kr.set_password(SERVICE, 'model:' + mid, key)
            else:
                data = _read(self._file)
                data['model:' + mid] = key
                _private_write(self._file, data)

    def delete_model_key(self, mid):
        with _LOCK:
            if self._kr:
                try:
                    self._kr.delete_password(SERVICE, 'model:' + mid)
                except Exception:
                    pass
            else:
                data = _read(self._file)
                if data.pop('model:' + mid, None) is not None:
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
    store, s = KeyStore(), load()
    model_keys = {}
    for m in s['models']:
        k, src = store.model_key(m)
        model_keys[m['id']] = {'saved': bool(k), 'source': src, 'last4': k[-4:] if k else None}
    return {**s, 'keys': store.status(), 'model_keys': model_keys, 'key_backend': store.backend,
            'providers': list(PROVIDERS), 'kinds': list(KINDS)}


def apply(update):
    """Save from the settings screen: {'engine','examiner','review','show_examiner_window','keys':{provider: str|None}}."""
    keys = update.pop('keys', None) or {}
    model_keys = update.pop('model_keys', None) or {}
    if not isinstance(keys, dict) or any(p not in PROVIDERS for p in keys):
        raise ValueError('مزوّد غير معروف')
    if not isinstance(model_keys, dict) or any(not isinstance(v, (str, type(None))) for v in model_keys.values()):
        raise ValueError('مفاتيح النماذج غير صالحة')
    before = {m['id'] for m in load()['models']}
    target = update.get('models') if isinstance(update.get('models'), list) else None
    target = {m.get('id') for m in target if isinstance(m, dict)} if target is not None else before
    if set(model_keys) - target:
        raise ValueError('مفتاح لنموذج غير موجود في القائمة')
    for key in keys.values():  # every key is checked before anything is written: a refused save changes nothing
        if key is not None and key.strip() and not PROVIDER_KEY_RE.fullmatch(key.strip()):
            raise ValueError('مفتاح غير صالح')
    for key in model_keys.values():
        if key is not None and key.strip() and not MODEL_KEY_RE.fullmatch(key.strip()):
            raise ValueError('مفتاح غير صالح')
    old = {m['id']: m for m in load()['models']}
    saved = save(update)
    store = KeyStore()
    for provider, key in keys.items():
        if key is None:
            store.delete(provider)
        elif key.strip():
            store.set(provider, key)
    for mid, key in model_keys.items():
        if key is None:
            store.delete_model_key(mid)
        elif key.strip():
            store.set_model_key(mid, key)
    for gone in before - {m['id'] for m in saved['models']}:  # a removed model takes its key with it
        store.delete_model_key(gone)
    for m in saved['models']:  # a key never follows its model to another service
        o = old.get(m['id'])
        if o and (o['kind'], o.get('base_url')) != (m['kind'], m.get('base_url')) and m['id'] not in model_keys:
            store.delete_model_key(m['id'])
    return saved


# ---------------------------------------------------------------- what a run uses
def examiner_model():
    """The registry entry that leads BASEER (env RAQEEB_BU_LLM=provider:model overriding), or None."""
    env_llm = os.environ.get('RAQEEB_BU_LLM', '').strip()
    if env_llm and ':' in env_llm:
        provider, name = env_llm.split(':', 1)
        return {'id': provider, 'name': env_llm, 'kind': provider, 'model': name}
    s = load()
    return find_model(s, s['roles']['examiner'])  # settings from before 0.11 are already registry entries (load)


def review_models():
    s = load()
    return [m for m in (find_model(s, mid) for mid in s['roles']['review']) if m]


def effective():
    """Engine/provider/model for this run, env overriding settings. No key here."""
    s = load()
    engine = os.environ.get('RAQEEB_ENGINE', '').strip() or s['engine']
    lead = examiner_model()
    provider, model = (lead['kind'], lead['model']) if lead else (s['examiner']['provider'], '')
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
