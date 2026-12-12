import json
import pytest
from mango.ai_workflows import contract
from mango.execution import execute_task
from test_execution import FakeGitea, FakeProvider, task, SHA


@pytest.mark.asyncio
async def test_plan_is_validated_and_never_publishes_or_runs_checks():
    git = FakeGitea()
    model = FakeProvider(json.dumps({"title": "Fix", "steps": ["Inspect", "Test"], "files": ["app.py"], "checks": ["pytest"]}))
    result = await execute_task({**task(), "workflow": "plan"}, git, model)
    assert result["plan_status"] == "proposed" and result["checked_sha"] is None
    assert "ещё не выполнены" in result["text"]
    assert not any(c[0] == "POST" for c in git.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [
    {"title": "bad", "steps": ["Read"], "files": ["unread.py"], "checks": []},
    {"title": "bad", "steps": [""], "files": [], "checks": []},
    {"title": "bad", "steps": ["Read"], "files": [], "checks": [], "passed": True},
])
async def test_plan_rejects_invented_paths_and_completion_fields(value):
    with pytest.raises(ValueError, match="Model plan rejected"):
        await execute_task({**task(), "workflow": "plan"}, FakeGitea(), FakeProvider(json.dumps(value)))


@pytest.mark.asyncio
async def test_explicit_project_rules_are_pinned_and_hashed_without_granting_writes():
    class Repo(FakeGitea):
        async def file(self, repo, path, sha):
            assert sha == SHA
            return "Use project conventions" if path == "AGENTS.md" else await super().file(repo, path, sha)
    model, git = FakeProvider(), Repo()
    result = await execute_task({**task(), "workflow": "docs", "project_rules": ["AGENTS.md"]}, git, model)
    assert model.context["project_rules_context"] == {"AGENTS.md": "Use project conventions"}
    assert result["project_rules"][0]["source_sha"] == SHA
    assert len(result["project_rules"][0]["sha256"]) == 64
    assert not any(c[0] == "POST" for c in git.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("paths", [[".github/workflows/ci.yml"], ["AGENTS.md", "AGENTS.md"], ["../outside"]])
async def test_invalid_rules_stop_before_model_call(paths):
    model = FakeProvider()
    with pytest.raises(ValueError):
        await execute_task({**task(), "project_rules": paths}, FakeGitea(), model)
    assert model.context is None


def test_planning_cannot_be_combined_with_publication():
    for kind in ("fix", "ci", "review"):
        with pytest.raises(ValueError): contract(kind, "plan")


@pytest.mark.asyncio
async def test_fix_cannot_rewrite_the_rules_selected_for_that_task():
    model = FakeProvider(json.dumps({'summary':'change','files':[{'path':'AGENTS.md','content':'New rules'}]}))
    git = FakeGitea()
    with pytest.raises(ValueError, match='Model patch rejected'):
        await execute_task({**task('fix'), 'files':['AGENTS.md'], 'project_rules':['AGENTS.md']}, git, model)
    assert not any(c[0] == 'POST' for c in git.calls)
