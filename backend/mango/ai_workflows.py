"""Small structured contracts; neither a plan nor a model answer executes tools."""
from pydantic import BaseModel, ConfigDict, Field, StrictStr


class PatchFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: StrictStr = Field(min_length=1, max_length=300)
    content: StrictStr = Field(max_length=32000)


class Patch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: StrictStr = Field(min_length=1, max_length=2000)
    files: list[PatchFile] = Field(min_length=1, max_length=24)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: StrictStr = Field(min_length=1, max_length=200)
    steps: list[StrictStr] = Field(min_length=1, max_length=32)
    files: list[StrictStr] = Field(max_length=24)
    checks: list[StrictStr] = Field(max_length=24)


def contract(kind, workflow):
    if workflow not in ("general", "plan", "docs", "tests"):
        raise ValueError("Unsupported AI workflow")
    if workflow == "plan" and kind != "question":
        raise ValueError("Planning is a read-only question task")
    if workflow in ("docs", "tests") and kind not in ("question", "fix"):
        raise ValueError("Documentation/tests require a question or fix task")
    if kind == "fix":
        return Patch
    return Plan if workflow == "plan" else None


def workflow_instruction(workflow):
    return {
        "general": "",
        "plan": ' Return JSON only with title, steps (strings), files (paths) and checks (strings). Describe future work, never completed work. Use only supplied file paths. No changes or execution.',
        "docs": " Document only the supplied implementation, with file/line citations. Explain supported API, inputs, outputs and examples. Mark unknown authorization and runtime behavior explicitly; documentation is a draft.",
        "tests": " Propose focused regression tests for the supplied behavior, including failure cases. Distinguish suggested tests from independently executed tests.",
    }[workflow]


def parse_plan(text, allowed_files):
    plan = Plan.model_validate_json(text).model_dump()
    if any(not x.strip() or len(x) > 2000 for x in plan["steps"] + plan["checks"]):
        raise ValueError("Invalid plan step or check")
    if any(x not in allowed_files for x in plan["files"]):
        raise ValueError("Plan references a file outside supplied context")
    return plan
