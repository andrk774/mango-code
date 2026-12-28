"""Same small repair fixtures for each model; publication is never available."""
import hashlib
import json
import math
import re
import time
from .sandbox import validate_path

from .ai_workflows import Patch
from .provider import Provider, redact

CASES = [
    {"id": "addition", "prompt": "Fix add(a,b) to add both arguments. Change calc.py only.",
     "files": {"calc.py": "def add(a, b):\n    return a - b\n",
               "test_calc.py": "from calc import add\nassert add(2, 3) == 5\nassert add(-2, 2) == 0\n"}},
    {"id": "empty-average", "prompt": "Fix average(values) to return 0 for an empty list and the arithmetic mean otherwise. Change calc.py only.",
     "files": {"calc.py": "def average(values):\n    return sum(values) / len(values)\n",
               "test_calc.py": "from calc import average\nassert average([]) == 0\nassert average([2, 4]) == 3\n"}},
]


def normalize_cases(cases):
    if not isinstance(cases, list) or not 1 <= len(cases) <= 8:
        raise ValueError('Select 1–8 reproducible tasks')
    normalized = []
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get('id'), str) or not 1 <= len(case['id']) <= 80 or not isinstance(case.get('prompt'), str) or not 1 <= len(case['prompt']) <= 8000:
            raise ValueError('Invalid case identity or prompt')
        files = case.get('files')
        if not isinstance(files, dict) or not 1 <= len(files) <= 512:
            raise ValueError('A snapshot requires 1–512 files')
        size = 0
        for path, text in files.items():
            validate_path(path)
            if not isinstance(text, str) or '\0' in text:
                raise ValueError('Snapshots accept text files only')
            size += len(text.encode())
        if size > 8 * 1024 * 1024:
            raise ValueError('Snapshot exceeds 8 MiB')
        editable = case.get('editable', ['calc.py'])
        context_files = case.get('context_files', list(files))
        if not isinstance(editable, list) or not 1 <= len(editable) <= 24 or len(set(editable)) != len(editable) or any(p not in files for p in editable):
            raise ValueError('Choose 1–24 distinct editable snapshot files')
        if not isinstance(context_files, list) or not 1 <= len(context_files) <= 48 or any(p not in files for p in context_files) or not set(editable).issubset(context_files):
            raise ValueError('Model context must include every editable file')
        if not set(files) - set(editable):
            raise ValueError('Keep tests and validation files outside editable scope')
        command = case.get('command', ['python', 'test_calc.py'])
        if not isinstance(command, list) or not 1 <= len(command) <= 32 or any(not isinstance(p, str) or not p or len(p) > 4096 for p in command):
            raise ValueError('Provide a fixed test command as arguments')
        runtime = case.get('runtime', 'python')
        if runtime not in ('python', 'node', 'go'):
            raise ValueError('Unsupported test runtime')
        normalized.append({**case, 'files': files, 'editable': editable, 'context_files': context_files, 'command': command, 'runtime': runtime})
    if len({c['id'] for c in normalized}) != len(normalized):
        raise ValueError('Case identifiers must be unique')
    return normalized


def load_suite(value):
    if not isinstance(value, dict) or value.get('version') != 1:
        raise ValueError('Unsupported evaluation suite')
    cases = normalize_cases(value.get('cases'))
    if 'snapshot_sha256' in value:
        checksum = value['snapshot_sha256']
        if len(cases) != 1 or not isinstance(checksum, str) or not re.fullmatch(r'[a-f0-9]{64}', checksum):
            raise ValueError('Snapshot checksum requires exactly one case and a valid SHA256')
        encoded = json.dumps(sorted(cases[0]['files'].items(), key=lambda item: item[0].encode()), ensure_ascii=False, separators=(',', ':')).encode()
        if hashlib.sha256(encoded).hexdigest() != value['snapshot_sha256']:
            raise ValueError('Snapshot checksum changed; regenerate the suite')
    return cases


def ranking(results, required, verified):
    models = {}
    for item in results:
        key = (item['provider'], item['model'])
        models.setdefault(key, []).append(item)
    rows = []
    for (provider, model), entries in models.items():
        costs = [e.get('estimated_cost_usd') for e in entries]
        eligible = verified and len(entries) == required and all(c is not None for c in costs) and any(e.get('tests_passed') is not None for e in entries)
        rows.append({'provider': provider, 'model': model, 'ranked': eligible, 'passed': sum(e.get('tests_passed') is True for e in entries),
                     'required': required, 'tests_executed': sum(e.get('tests_passed') is not None for e in entries),
                     'estimated_cost_usd': sum(costs) if all(c is not None for c in costs) else None,
                     'latency_ms': sum(e.get('latency_ms', 0) for e in entries)})
    return sorted(rows, key=lambda r: (not r['ranked'], -r['passed'], r['estimated_cost_usd'] if r['estimated_cost_usd'] is not None else float('inf'), r['latency_ms']))


async def evaluate(configs, budget, *, sandbox=None, sandbox_factory=None, cases=None, provider_factory=Provider, checkpoint=lambda report: None):
    if not 1 <= len(configs) <= 8 or not math.isfinite(budget) or budget <= 0:
        raise ValueError("Select 1–8 models and a positive finite total budget")
    if len({(cfg.kind,cfg.model) for cfg in configs}) != len(configs):
        raise ValueError('Select distinct provider/model pairs; compare identical names on different endpoints in separate runs')
    schema = Patch.model_json_schema()
    cases = normalize_cases(CASES if cases is None else cases)
    allowance = budget / (len(configs) * len(cases))
    report = {"version": 2, "fixture_sha256": hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
              "budget_usd": budget, "per_call_ceiling_usd": allowance, "status": "running", "results": []}
    for cfg in configs:
        provider = provider_factory(cfg)
        for case in cases:
            instruction = 'Return JSON only with summary and files [{path,content}]. Complete the supplied task. Change only editable_files. Tests, commands and other files are immutable.'
            entry = {"provider": cfg.kind, "model": cfg.model, "fixture": case["id"], "status": "request_pending",
                     "valid_patch": False, "tests_passed": None, "estimated_cost_usd": None}
            report["results"].append(entry)
            context = {"question": case["prompt"], "files": {p: case['files'][p] for p in case['context_files']}, 'editable_files': case['editable']}
            try:
                provider.check_budget(instruction, context, allowance, schema=schema)
            except Exception:
                entry["status"] = "configuration_or_budget_rejected"
                checkpoint(report)
                continue
            # Persist intent before any paid call. A crash leaves unknown spend, not a successful result.
            checkpoint(report)
            started = time.monotonic()
            try:
                answer = await provider.complete_structured(instruction, context, schema)
            except Exception:
                entry.update(status="provider_failed_usage_unknown", latency_ms=round((time.monotonic()-started)*1000))
                report["status"] = "stopped_unknown_usage"
                checkpoint(report)
                return report
            entry.update(latency_ms=round((time.monotonic()-started)*1000), usage=answer.get("usage"), estimated_cost_usd=answer.get("estimated_cost_usd"), performance=answer.get("performance"))
            cost = entry["estimated_cost_usd"]
            if cost is None or not isinstance(cost, (int, float)) or not math.isfinite(cost) or not 0 <= cost <= allowance:
                entry["status"] = "unknown_or_excess_cost"
                report["status"] = "stopped_unknown_usage"
                checkpoint(report)
                return report
            try:
                proposal = Patch.model_validate_json(answer["text"])
                if len({f.path for f in proposal.files}) != len(proposal.files) or any(f.path not in case['editable'] for f in proposal.files):
                    raise ValueError("Unexpected patch scope")
                if any(redact(f.content, (cfg.api_key,)) != f.content for f in proposal.files) or all(f.content == case['files'][f.path] for f in proposal.files):
                    raise ValueError("Invalid or unchanged candidate")
                candidate = {**case["files"], **{f.path: f.content for f in proposal.files}}
                entry.update(valid_patch=True, status="candidate_only", candidate_sha256=hashlib.sha256(json.dumps(candidate, sort_keys=True).encode()).hexdigest())
                runner = sandbox_factory(case['runtime']) if sandbox_factory else sandbox
                if runner is not None:
                    if getattr(runner, 'runtime', case['runtime']) != case['runtime']:
                        raise ValueError('The configured runner does not match the case runtime')
                    verified = await runner.run(candidate, case['command'], entry["candidate_sha256"])
                    entry.update(tests_passed=bool(verified["passed"]), status="tests_passed" if verified["passed"] else "tests_failed")
            except Exception:
                entry["status"] = "check_failed" if entry["valid_patch"] else "patch_rejected"
            checkpoint(report)
    report["status"] = "completed"
    report['ranking'] = ranking(report['results'], len(cases), sandbox is not None or sandbox_factory is not None)
    checkpoint(report)
    return report
