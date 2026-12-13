"""Check the configured model catalogue without generation or paid calls."""
import asyncio
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from mango.provider import Provider, ProviderConfig, ProviderError

if __name__ == '__main__':
    try:
        print(json.dumps(asyncio.run(Provider(ProviderConfig.from_env()).diagnose()), indent=2))
    except (ProviderError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
