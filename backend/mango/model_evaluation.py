"""Same small repair fixtures for each model; publication is never available."""
import hashlib
import json
import math
import time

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


async def evaluate(configs, budget, *, sandbox=None, provider_factory=Provider, checkpoint=lambda report: None):
    if not 1 <= len(configs) <= 8 or not math.isfinite(budget) or budget <= 0:
        raise ValueError("Select 1–8 models and a positive finite total budget")
    schema = Patch.model_json_schema()
    allowance = budget / (len(configs) * len(CASES))
    report = {"version": 1, "fixture_sha256": hashlib.sha256(json.dumps(CASES, sort_keys=True).encode()).hexdigest(),
              "budget_usd": budget, "per_call_ceiling_usd": allowance, "status": "running", "results": []}
    instruction = 'Return JSON only with summary and files [{path,content}]. Fix the supplied arithmetic example. Do not change test_calc.py.'
    for cfg in configs:
        provider = provider_factory(cfg)
        for case in CASES:
            entry = {"provider": cfg.kind, "model": cfg.model, "fixture": case["id"], "status": "request_pending",
                     "valid_patch": False, "tests_passed": None, "estimated_cost_usd": None}
            report["results"].append(entry)
            context = {"question": case["prompt"], "files": case["files"]}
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
            entry.update(latency_ms=round((time.monotonic()-started)*1000), usage=answer.get("usage"), estimated_cost_usd=answer.get("estimated_cost_usd"))
            cost = entry["estimated_cost_usd"]
            if cost is None or not isinstance(cost, (int, float)) or not math.isfinite(cost) or not 0 <= cost <= allowance:
                entry["status"] = "unknown_or_excess_cost"
                report["status"] = "stopped_unknown_usage"
                checkpoint(report)
                return report
            try:
                proposal = Patch.model_validate_json(answer["text"])
                if len(proposal.files) != 1 or proposal.files[0].path != "calc.py":
                    raise ValueError("Unexpected patch scope")
                content = proposal.files[0].content
                if redact(content, (cfg.api_key,)) != content or content == case["files"]["calc.py"]:
                    raise ValueError("Invalid or unchanged candidate")
                candidate = {**case["files"], "calc.py": content}
                entry.update(valid_patch=True, status="candidate_only", candidate_sha256=hashlib.sha256(json.dumps(candidate, sort_keys=True).encode()).hexdigest())
                if sandbox is not None:
                    verified = await sandbox.run(candidate, ["python", "test_calc.py"], entry["candidate_sha256"])
                    entry.update(tests_passed=bool(verified["passed"]), status="tests_passed" if verified["passed"] else "tests_failed")
            except Exception:
                entry["status"] = "check_failed" if entry["valid_patch"] else "patch_rejected"
            checkpoint(report)
    report["status"] = "completed"
    checkpoint(report)
    return report
