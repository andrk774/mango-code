"""Compare models on bundled fixtures. Default prints the plan without an API call."""
import argparse
import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from mango.model_evaluation import CASES, evaluate
from mango.provider import ProviderConfig
from mango.sandbox import Sandbox


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+', required=True, help='1–8 identifiers using the configured protocol, key and upper prices')
    parser.add_argument('--budget', type=float, default=1.0)
    parser.add_argument('--run', action='store_true', help='Allow model API requests within this total ceiling')
    parser.add_argument('--verify', action='store_true', help='Run fixed tests through the configured immutable Sandbox image')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= len(args.models) <= 8:
        parser.error('Select 1–8 models')
    if not args.run:
        print(json.dumps({'mode':'plan_only','models':args.models,'fixtures':[c['id'] for c in CASES],
                          'budget_usd':args.budget,'tests':'Docker Sandbox' if args.verify else 'not run'}, indent=2))
        return
    cfg = ProviderConfig.from_env()
    configs = [replace(cfg, model=model) for model in args.models]
    sandbox = Sandbox() if args.verify else None
    output = args.output or Path('.runtime/evaluations') / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        json.dump({'status':'not_started'}, stream)
    def checkpoint(report):
        temporary = output.with_suffix('.tmp')
        try:
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.flush(); os.fsync(stream.fileno())
            os.replace(temporary, output)
        finally:
            temporary.unlink(missing_ok=True)
    report = asyncio.run(evaluate(configs, args.budget, sandbox=sandbox, checkpoint=checkpoint))
    print('Report:', output)
    print('Status:', report['status'], '— valid_patch alone does not establish passing tests.')
    if report['status'] != 'completed':
        sys.exit(1)


if __name__ == '__main__':
    main()
