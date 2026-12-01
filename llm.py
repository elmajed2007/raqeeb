"""One way to talk to any AI model (0.11): the four provider kinds of the model registry (settings.py).

- `chat()` sends one system + user message and returns the text: the optional report review and «اختبار الاتصال».
- `pydantic_model()` builds the model that leads BASEER on browser-use.

Keys are passed explicitly, never through the environment. No redirects are followed. Plain http is allowed only to
this computer (a local model through Ollama or LM Studio): settings.check_base_url enforces it.
"""
import json, ssl
from urllib.request import HTTPHandler, HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

OPENAI = 'https://api.openai.com/v1/responses'
CLAUDE = 'https://api.anthropic.com/v1/messages'
GOOGLE_OPENAI = 'https://generativelanguage.googleapis.com/v1beta/openai'  # Gemini's OpenAI-compatible endpoint
LABELS = {'anthropic': 'Anthropic', 'openai': 'OpenAI', 'google': 'Google Gemini', 'openai-compatible': 'متوافق مع OpenAI'}
RESPONSE_CAP = 512_000


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def http(url, headers, payload, timeout=60):
    # plain http goes only to this computer (settings.check_base_url): never through a proxy, which would carry the
    # key off the machine unencrypted
    local = [ProxyHandler({})] if url.startswith('http://') else []
    opener = build_opener(*local, _NoRedirect(), HTTPHandler(), HTTPSHandler(context=ssl.create_default_context()))
    req = Request(url, data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                  headers={'Content-Type': 'application/json', **headers}, method='POST')
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read(RESPONSE_CAP + 1)
    if len(raw) > RESPONSE_CAP:
        raise ValueError('provider response exceeds cap')
    return json.loads(raw)


def _chat_completions(base, key, model, system, user, max_tokens, transport):
    out = transport(base + '/chat/completions', {'Authorization': 'Bearer ' + key} if key else {},
                    {'model': model, 'max_tokens': max_tokens, 'temperature': 0,
                     'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]})
    choices = out.get('choices')
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError('no reply in provider response')
    choice = choices[0]
    if choice.get('finish_reason') not in ('stop', 'end_turn', None):
        raise ValueError('incomplete provider response')
    text = (choice.get('message') or {}).get('content')
    if not isinstance(text, str) or not text.strip():
        raise ValueError('empty provider response')
    return text


def chat(m, key, system, user, max_tokens=700, transport=http, json_mode=False):
    """Text of one reply from registry model `m` ({kind, model, base_url?}). json_mode asks OpenAI for a JSON object
    (the prompt must then mention JSON)."""
    kind = m['kind']
    if kind == 'openai':
        out = transport(OPENAI, {'Authorization': 'Bearer ' + key},
                        {'model': m['model'], 'instructions': system, 'input': user, 'max_output_tokens': max_tokens,
                         'store': False, **({'text': {'format': {'type': 'json_object'}}} if json_mode else {})})
        if out.get('status') != 'completed':
            raise ValueError('incomplete provider response')
        return ''.join(c.get('text', '') for msg in out.get('output', []) if msg.get('type') == 'message'
                       for c in msg.get('content', []) if c.get('type') == 'output_text')
    if kind == 'anthropic':
        out = transport(CLAUDE, {'x-api-key': key, 'anthropic-version': '2023-06-01'},
                        {'model': m['model'], 'max_tokens': max_tokens, 'system': system,
                         'messages': [{'role': 'user', 'content': user}]})
        if out.get('stop_reason') != 'end_turn':
            raise ValueError('incomplete provider response')
        return ''.join(c.get('text', '') for c in out.get('content', []) if c.get('type') == 'text')
    if kind == 'google':
        return _chat_completions(GOOGLE_OPENAI, key, m['model'], system, user, max_tokens, transport)
    if kind == 'openai-compatible':
        return _chat_completions(m['base_url'], key, m['model'], system, user, max_tokens, transport)
    raise ValueError('unknown provider kind')


def pydantic_model(m, key):
    """The Pydantic AI model browser-use drives BASEER with."""
    kind = m['kind']
    if kind == 'anthropic':
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider
        return AnthropicModel(m['model'], provider=AnthropicProvider(api_key=key))
    if kind == 'openai':
        from pydantic_ai.models.openai import OpenAIResponsesModel
        from pydantic_ai.providers.openai import OpenAIProvider
        return OpenAIResponsesModel(m['model'], provider=OpenAIProvider(api_key=key))
    if kind == 'google':
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider
        return GoogleModel(m['model'], provider=GoogleProvider(api_key=key))
    if kind == 'openai-compatible':
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider
        return OpenAIChatModel(m['model'], provider=OpenAIProvider(base_url=m['base_url'], api_key=key or 'not-needed'))
    raise ValueError('unknown provider kind')


def needs_key(m):
    """A model on this computer may need no key; every remote service does."""
    return not (m['kind'] == 'openai-compatible' and str(m.get('base_url', '')).startswith('http://'))
