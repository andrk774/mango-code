"""Compare models on bundled fixtures. Default prints the plan without an API call."""
import argparse
import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from mango.model_evaluation import CASES, evaluate, load_suite, normalize_cases
from mango.provider import ProviderConfig
from mango.sandbox import Sandbox


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+', required=True, help='1–8 identifiers using the configured protocol, key and upper prices')
    parser.add_argument('--budget', type=float, default=1.0)
    parser.add_argument('--run', action='store_true', help='Allow model API requests within this total ceiling')
    parser.add_argument('--verify', action='store_true', help='Run fixed tests through the configured immutable Sandbox image')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--suite', type=Path, help='Reproducible project snapshot and fixed tests exported from Mango IDE')
    args = parser.parse_args()
    if not 1 <= len(args.models) <= 8 or len(set(args.models)) != len(args.models) or any(not model.strip() for model in args.models):
        parser.error('Select 1–8 distinct nonempty models')
    if not math.isfinite(args.budget) or args.budget <= 0:
        parser.error('Provide a positive finite total budget')
    if args.suite:
        if args.suite.stat().st_size > 32 * 1024 * 1024:
            parser.error('Suite exceeds 32 MiB')
        cases = load_suite(json.loads(args.suite.read_text(encoding='utf-8')))
    else:
        cases = normalize_cases(CASES)
    if not args.run:
        print(json.dumps({'mode':'plan_only','models':args.models,'fixtures':[c['id'] for c in cases],
                          'budget_usd':args.budget,'tests':'Docker Sandbox' if args.verify else 'not run'}, indent=2))
        return
    cfg = ProviderConfig.from_env()
    configs = [replace(cfg, model=model) for model in args.models]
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
    report = asyncio.run(evaluate(configs, args.budget, cases=cases, sandbox_factory=(lambda runtime: Sandbox(runtime=runtime)) if args.verify else None, checkpoint=checkpoint))
    print('Report:', output)
    print('Status:', report['status'], '— valid_patch alone does not establish passing tests.')
    if report['status'] != 'completed':
        sys.exit(1)


if __name__ == '__main__':
    main()
