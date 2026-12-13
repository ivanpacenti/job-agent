import os
import tomllib
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(os.environ.get("JOB_AGENT_HOME", Path.cwd())).expanduser().resolve()
load_dotenv(ROOT/".env")
settings = ROOT/"config/settings.toml"
SETTINGS = tomllib.loads(settings.read_text()) if settings.exists() else {}

def provider(stage):
    config = SETTINGS.get(stage, {})
    name = config.get('provider', os.getenv('LLM_PROVIDER','ollama')).strip().lower()
    if name not in ('openai','ollama'):
        raise ValueError(f'Provider non riconosciuto per {stage}')
    default = 'gpt-5.4-mini' if name=='openai' else 'qwen3:4b'
    return name,config.get('model',os.getenv(name.upper()+'_MODEL',default))

def prompt(name):
    return (ROOT/'config/prompts'/f'{name}.md').read_text(encoding='utf8')
