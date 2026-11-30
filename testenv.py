"""Imported first by every test module: tests never read or write the user's real settings or keyring."""
import os, tempfile

os.environ['RAQEEB_CONFIG_DIR'] = tempfile.mkdtemp(prefix='raqeeb-test-config-')
os.environ['RAQEEB_KEYRING'] = '0'
for var in ('RAQEEB_ENGINE', 'RAQEEB_BU_LLM', 'RAQEEB_HEADED', 'ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'GOOGLE_API_KEY',
            'RAQEEB_OPENAI_MODEL', 'RAQEEB_CLAUDE_MODEL'):
    os.environ.pop(var, None)
