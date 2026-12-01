"""Model-driven examiner on browser-use (ADR-001). Optional: RAQEEB_ENGINE=browser-use.

Raqeeb launches and owns the Chromium (route allowlist, screenshots); browser-use attaches over CDP with
allowed_domains, and every Python cell the model writes passes PolicyGate.cell before it runs (before_tool, from
elmajed2007/browser-use branch raqeeb/before-tool-hook). The model only reports observations: the reviewer is the
deterministic Playwright replay in engine.py, and the verdict comes from fixture.judge. A run the model does not
finish yields missing observations, so its cases end in 'review', never 'pass'.
"""
import hashlib, os, shutil, socket, tempfile
from pathlib import Path

os.environ.setdefault('ANONYMIZED_TELEMETRY', 'false')  # ADR-001: browser-use telemetry is on by default

from fixture import FIELDS, SCENARIOS  # noqa: E402
from browsers import BROWSER_ENV, CHROMIUM_ARGS, headed  # noqa: E402

MAX_STEPS, CASE_TIMEOUT_S = 8, 180
LLM_OVERRIDE = None  # tests inject a scripted Pydantic AI model here; never a default paid model


def resolve_llm():
    """The examiner's model from Settings (provider + model + that provider's key), built with an explicit key so
    nothing is read from or written to the process environment. Never the bu-* gateway default (ADR-001)."""
    if LLM_OVERRIDE is not None:
        return LLM_OVERRIDE
    from settings import ConfigError, KeyStore, effective
    cfg = effective()
    provider, model = cfg['provider'], cfg['model']
    if not model or model.startswith('bu-'):
        raise ConfigError('اختر نموذج الفاحص من الإعدادات قبل التشغيل بمحرك browser-use')
    key = KeyStore().get(provider)
    if not key:
        raise ConfigError(f'لا يوجد مفتاح {provider} محفوظ؛ أضفه من الإعدادات')
    if provider == 'anthropic':
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider
        return AnthropicModel(model, provider=AnthropicProvider(api_key=key))
    if provider == 'openai':
        from pydantic_ai.models.openai import OpenAIResponsesModel
        from pydantic_ai.providers.openai import OpenAIProvider
        return OpenAIResponsesModel(model, provider=OpenAIProvider(api_key=key))
    if provider == 'google':
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider
        return GoogleModel(model, provider=GoogleProvider(api_key=key))
    raise ConfigError('مزوّد غير معروف: ' + provider)


def task_for(case, entry):
    steps = []
    for s in case['steps']:
        if s['action'] == 'fill':
            steps.append(f'Type exactly «{s["value"]}» into the input labelled «{s["label"]}» (replace what is there).')
        elif s['action'] == 'click':
            steps.append(f'Click the button «{s["name"]}».')
        elif s['action'] == 'reload':
            steps.append('Reload the page and wait for it to load.')
    report = [f'- {f}: the text of {FIELDS[f]["selector"]}' + (' (one string per element, in order)'
              if FIELDS[f]['kind'] == 'texts' else '') for f in case['fields']]
    return ('You are a QA examiner. A local synthetic test app is already open in the current tab at ' + entry +
            '. Stay on that tab and that address. Do only these steps, in order:\n' +
            '\n'.join(f'{i}. {s}' for i, s in enumerate(steps, 1)) +
            '\nThen report exactly what the page shows, without correcting or interpreting it:\n' + '\n'.join(report))


def output_model(case):
    from pydantic import create_model
    return create_model('Obs_' + case['id'], **{f: (list[str] if FIELDS[f]['kind'] == 'texts' else str, ...)
                                                 for f in case['fields']})


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


async def run_examiner(origin, mode, folder, emit, gate, frame=None):
    from browser_use import Agent, Browser
    from playwright.async_api import async_playwright

    llm, port = resolve_llm(), _free_port()  # fails before any browser starts if Settings are incomplete
    entry = origin + SCENARIOS['entry'] + '?mode=' + mode
    allowed = {entry, origin + '/fixture.js', origin + '/style.css'}
    out, scratch = {}, [tempfile.mkdtemp(prefix='raqeeb-bu-')]  # browser profile + per-case workspaces, removed at the end
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(
            scratch[0], executable_path=os.environ.get('RAQEEB_CHROMIUM') or None,
            headless=not headed('examiner'), locale='ar-SA', viewport={'width': 1080, 'height': 670},
            args=[*CHROMIUM_ARGS, f'--remote-debugging-port={port}'], env={**os.environ, **BROWSER_ENV})
        await ctx.route('**/*', lambda r: r.continue_() if r.request.url in allowed else r.abort())
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(entry, wait_until='domcontentloaded')
        browser = Browser(cdp_url=f'http://127.0.0.1:{port}', allowed_domains=[origin], keep_alive=True)
        try:
            for case in SCENARIOS['cases']:
                cid = case['id']
                emit('examiner', 'بدء (نموذج عبر browser-use): ' + case['label'], case=cid)

                async def before(name, args, cid=cid):
                    return gate.cell('examiner', cid, args.get('code', ''), origin) if name == 'python' else None

                async def after(name, args, result, cid=cid):  # live view after each model-written cell
                    if frame:
                        live = next((p for p in reversed(ctx.pages) if p.url.startswith(origin)), page)
                        frame('examiner', await live.screenshot(type='jpeg', quality=60), 'python', cid)

                workspace = tempfile.mkdtemp(prefix='raqeeb-ws-')
                scratch.append(workspace)
                agent = Agent(task_for(case, entry), llm, browser=browser, judge=False, highlight_actions=False,
                              output_model_schema=output_model(case), before_tool=before, after_tool=after,
                              workspace=workspace)
                result = await agent.run(max_steps=MAX_STEPS, timeout=CASE_TIMEOUT_S)
                got = result.structured_output if result.status == 'completed' else None
                obs = got.model_dump() if hasattr(got, 'model_dump') else {}
                out[cid] = {'obs': {f: obs.get(f) for f in case['fields']}}
                shot = next((p for p in reversed(ctx.pages) if p.url.startswith(entry.split('?')[0])), page)
                img = Path(folder) / (cid + '.png')
                await shot.screenshot(path=str(img))
                out[cid]['sha256'] = hashlib.sha256(img.read_bytes()).hexdigest()
                emit('examiner', 'سُجّلت الملاحظة: ' + case['label'] + ('' if got is not None else ' (النموذج لم يُكمل)'),
                     case=cid, evidence=cid + '.png')
        finally:
            await browser.stop()
            await ctx.close()
            for d in scratch:
                shutil.rmtree(d, ignore_errors=True)
    return out
