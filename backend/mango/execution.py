"""Task execution with pinned sources and trusted publication outside the model."""
from __future__ import annotations

import asyncio
import base64
import json
import hashlib
import re
from urllib.parse import quote

from .provider import redact
from .sandbox import Sandbox, validate_path
from .snapshot_entries import text_files, overlay
from .ai_workflows import contract, workflow_instruction, parse_plan, Patch


class StaleSourceError(RuntimeError):
    pass


async def execute_task(task: dict, gitea, provider, cancelled=None, sandbox=None) -> dict:
    repo = task["repo"]
    sha = task["source_sha"]
    branch = task["branch"]
    kind = task["kind"]
    # A queued local task must stay local even if worker configuration changes.
    if kind != "ci" and task.get("budget") is not None and float(task["budget"]) == 0:
        if getattr(getattr(provider, "config", None), "kind", None) != "local":
            raise ValueError("Задача без бюджета допускает только локальную модель")
    workflow = task.get("workflow", "general")
    response_contract = contract(kind, workflow)
    if not re.fullmatch(r"[0-9a-f]{40,64}", sha):
        raise ValueError("An exact source commit SHA is required")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("Invalid repository")

    async def check(write=False):
        if cancelled and await cancelled():
            raise asyncio.CancelledError()
        current = await gitea.repo(repo)
        if write and not current.get("permissions", {}).get("push", False):
            raise PermissionError("Write permission revoked")
        if task.get("pr_number") and kind == "review":
            head = (await gitea.pull(repo, task["pr_number"]))["head"]["sha"]
        else:
            head = (await gitea.request("GET", f"/repos/{repo}/branches/{quote(branch, safe='')}"))["commit"]["id"]
        if head != sha:
            raise StaleSourceError("Source changed; create a new task for the current SHA")
        return current

    repository = await check(write=kind == "fix")
    paths = task.get("files") or []
    if not paths or len(paths) > 24:
        raise ValueError("Select between 1 and 24 source files")
    files = {}
    max_chars = getattr(getattr(provider, "config", None), "max_context_chars", 48000)
    for path in paths:
        validate_path(path)
        if path.startswith((".github/", ".gitea/")):
            raise ValueError("CI and policy files are excluded from agent context and edits")
        text = await gitea.file(repo, path, sha)
        if len(text) > 16000 or sum(map(len, files.values())) + len(text) > max_chars // 2:
            raise ValueError("Selected files exceed context limit; select smaller files")
        cleaned = redact(text, (getattr(gitea, "token", ""),))
        if cleaned != text:
            raise ValueError("Selected source contains potential secrets; remove it from context")
        files[path] = cleaned
    context_files = files
    if task.get('context_scope') == 'repository' and kind != 'ci':
        context_files = text_files(await gitea.snapshot(repo, sha))
        if sum(map(len, context_files.values())) > max_chars // 2:
            raise ValueError('Repository exceeds model context limit; use selected context')
    numbered = {path: "\n".join(f"{i}: {line}" for i, line in enumerate(content.splitlines(), 1)) for path, content in context_files.items()}
    if kind == "ci":
        command = task.get("ci_command")
        if not command:
            raise ValueError("CI command is required")
        build_files = await gitea.snapshot(repo,sha)
        ci = await (sandbox or Sandbox(runtime=task.get("ci_runtime", "python"))).run(build_files, command, sha, cancelled)
        ci['scope'] = 'repository_snapshot'
        ci['file_count'] = len(build_files)
        await check()
        await gitea.request("POST", f"/repos/{repo}/statuses/{sha}", json={"state": "success" if ci["passed"] else "failure",
                            "context": "mango/ci", "description": "Repository snapshot CI: " + ("passed" if ci["passed"] else "failed")})
        return {"text": "CI passed" if ci["passed"] else "CI failed", "source_sha": sha,
                "result_sha": sha, "checked_sha": sha, "ci": ci, "usage": None,
                "estimated_cost_usd": 0.0, "actual_cost_usd": None, "cost_basis": "no_model_call"}
    context = {"repository": repo, "source_sha": sha, "question": task.get("prompt", ""), "files": numbered}
    context['requested_acceptance'] = task.get('acceptance', [])
    rule_paths = task.get("project_rules", [])
    if not isinstance(rule_paths, list) or len(rule_paths) > 4 or len(set(rule_paths)) != len(rule_paths):
        raise ValueError("Select up to four distinct project rule files")
    rules, rule_evidence = {}, []
    for path in rule_paths:
        validate_path(path)
        if path.startswith((".github/", ".gitea/")):
            raise ValueError("CI and policy files are excluded from project rules")
        text = await gitea.file(repo, path, sha)
        if len(text) + sum(map(len, rules.values())) > 8000 or redact(text, (getattr(gitea, "token", ""),)) != text:
            raise ValueError("Project rules exceed the limit or contain potential secrets")
        rules[path] = text
        rule_evidence.append({"path": path, "source_sha": sha, "sha256": hashlib.sha256(text.encode()).hexdigest()})
    if rules:
        context["project_rules_context"] = rules
    if task.get('conversation'):
        # History is assembled by the broker from this user's authorized tasks.
        # It is context, never evidence that the current SHA passed verification.
        remaining = max(0, max_chars - len(json.dumps(context, ensure_ascii=False)) - 2000)
        history = []
        for turn in reversed(task['conversation'][-8:]):
            item = dict(turn, text=redact(str(turn.get('text', '')), (getattr(gitea, 'token', ''),))[:5000])
            length = len(json.dumps(item, ensure_ascii=False))
            if length > remaining:
                break
            history.insert(0, item)
            remaining -= length
        context['previous_turns'] = history
    instruction = "Answer in Russian. Cite only supplied file paths and line numbers. State missing evidence explicitly."
    if kind == "review":
        if not task.get("pr_number"):
            raise ValueError("Pull request number required")
        diff = await gitea.diff(repo, task["pr_number"])
        if len(diff) > max_chars // 2:
            raise ValueError("Pull request diff exceeds context limit")
        context["diff"] = redact(diff, (getattr(gitea, "token", ""),))
        instruction += " Review the diff for actionable defects. Clearly label facts and hypotheses."
    elif kind == "explain":
        # Logs must come from a previously authorized CI task, supplied by the broker.
        context["ci"] = task.get("ci") or {"log": redact(task.get("log", ""))[:12000], "verified": False}
        instruction += " Explain the failing stage and command, quote a short error and propose a repair; no claim of verified success."
    elif kind == "fix":
        instruction = ('Return JSON only: {"summary":"...","files":[{"path":"selected existing file","content":"complete replacement"}]}. '
                       'Modify only the supplied files. Do not modify workflow, credentials, policies or permissions. Include tests when selected. No tools or commands.')
        context['allowed_new_files']=task.get('new_files',[])
        context['editable_files']=paths
        if workflow == 'docs':
            from .workflow_contracts import documentation_path
            context['editable_files'] = [p for p in paths if documentation_path(p)]
            context['allowed_new_files'] = [p for p in context['allowed_new_files'] if documentation_path(p)]
        instruction += ' Repository context is read-only except for explicitly listed editable_files.'
        instruction += ' You may also create files at the explicitly allowed_new_files paths.'
    elif kind != "question":
        raise ValueError("Unsupported task kind")
    instruction += workflow_instruction(workflow)
    attempts = int(task.get("max_attempts", 1)) if kind == "fix" else 1
    if not 1 <= attempts <= 3:
        raise ValueError("Invalid repair attempt limit")
    await check(write=kind == "fix")
    schema = response_contract.model_json_schema() if response_contract else None

    async def complete():
        structured = schema is not None and hasattr(provider, "complete_structured")
        if task.get("budget") is not None and hasattr(provider, "check_budget"):
            provider.check_budget(instruction, context, float(task["budget"]) / attempts,
                                  **({"schema": schema} if structured else {}))
        if structured:
            return await provider.complete_structured(instruction, context, schema)
        return await provider.complete(instruction, context)

    answer = await complete()
    await check(write=kind == "fix")
    links = [{"path": path, "line_start": 1, "line_end": max(1, len(content.splitlines())),
              "url": repository.get("html_url", "") + "/src/commit/" + sha + "/" + quote(path, safe="/") +
                     "#L1-L" + str(max(1, len(content.splitlines())))}
             for path, content in context_files.items()]
    result = {**answer, "source_sha": sha, "result_sha": None, "checked_sha": None, "sources": links,
              "workflow": workflow, "project_rules": rule_evidence}
    if workflow == "plan":
        try:
            result["plan"] = parse_plan(answer["text"], context_files)
        except ValueError:
            raise ValueError("Model plan rejected: invalid structure or source paths") from None
        result["plan_status"] = "proposed"
        plan = result["plan"]
        result["text"] = (plan["title"] + "\n\nПредложенные шаги:\n" + "\n".join("- " + s for s in plan["steps"])
                          + "\n\nПредложенные проверки (ещё не выполнены):\n" + "\n".join("- " + s for s in plan["checks"]))
    if kind == "review":
        body = f"Mango Code AI review · {sha}\n\n{answer['text']}\n\nAI analysis is not an independent CI check."
        published = await gitea.request("POST", f"/repos/{repo}/issues/{int(task['pr_number'])}/comments", json={"body": body})
        result["comment_url"] = published.get("html_url")
    if kind != "fix":
        return result
    answers = [answer]
    preflight = []
    base_snapshot = await gitea.snapshot(repo, sha) if attempts > 1 and task.get("ci_command") else None
    for attempt in range(attempts):
        try:
            proposal = Patch.model_validate_json(answer["text"]).model_dump()
            changes = proposal["files"]
            if not isinstance(changes, list) or not 1 <= len(changes) <= 24:
                raise ValueError()
            updated = dict(files)
            seen = set()
            for change in changes:
                path = validate_path(change["path"])
                content = change["content"]
                if path in rules:
                    raise ValueError("Selected project rules are read-only")
                if workflow == 'docs':
                    from .workflow_contracts import documentation_path
                    if not documentation_path(path):
                        raise ValueError('Documentation workflow cannot modify application source')
                if path not in files and path not in task.get('new_files',[]):
                    raise ValueError()
                if path.startswith(('.gitea/','.github/')) or path in seen or not isinstance(content, str) or len(content) > 32000:
                    raise ValueError()
                if redact(content, (getattr(gitea, "token", ""),)) != content:
                    raise ValueError()
                seen.add(path)
                updated[path] = content
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("Model patch rejected: invalid JSON, paths, duplicate files or secrets") from exc
        if base_snapshot is None:
            break
        await check(write=True)
        checked = await (sandbox or Sandbox(runtime=task.get("ci_runtime", "python"))).run(
            overlay(base_snapshot, updated), task["ci_command"], sha, cancelled)
        preflight.append({"attempt": attempt + 1, "passed": checked["passed"], "exit_code": checked.get("exit_code"),
                          "log": checked.get("log", "")[:4000], "scope": "unpublished_candidate"})
        if checked["passed"] or attempt + 1 == attempts:
            break
        context["files"] = {path: "\n".join(f"{i}: {line}" for i, line in enumerate(content.splitlines(), 1)) for path, content in {**context_files, **updated}.items()}
        context["failed_ci"] = {"command": task["ci_command"], "log": redact(checked.get("log", ""))[:12000], "exit_code": checked.get("exit_code")}
        instruction += " Repair the candidate using the failing CI evidence. Return every changed file, including prior changes."
        await check(write=True)
        answer = await complete()
        answers.append(answer)
        await check(write=True)
    if all(updated[p] == files.get(p) for p in updated):
        raise ValueError("Model proposed no changes")
    result["attempts"] = len(answers)
    result["preflight"] = preflight
    estimates = [a.get("estimated_cost_usd") for a in answers]
    result["estimated_cost_usd"] = sum(estimates) if all(x is not None for x in estimates) else None
    usages = [a.get("usage") for a in answers]
    result["usage"] = {key: sum(u[key] for u in usages) for key in ("prompt_tokens", "completion_tokens", "total_tokens")} if all(isinstance(u, dict) for u in usages) else None
    # Unique deterministic task branch: retries never overwrite a previous publication.
    task_id = str(task["id"])
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,64}", task_id):
        raise ValueError("Invalid task identifier")
    target_branch = "mango/task-" + task_id
    await check(write=True)
    await gitea.request("POST", f"/repos/{repo}/branches", json={"new_branch_name": target_branch, "old_ref_name": sha})
    edits = []
    for path in seen:
        if path not in files:
            edits.append({'operation':'create','path':path,'content':base64.b64encode(updated[path].encode()).decode()})
            continue
        metadata = await gitea.request("GET", f"/repos/{repo}/contents/{quote(path, safe='/')}", params={"ref": sha})
        edits.append({"operation": "update", "path": path, "sha": metadata["sha"],
                      "content": base64.b64encode(updated[path].encode()).decode()})
    await check(write=True)
    commit = await gitea.request("POST", f"/repos/{repo}/contents", json={"branch": target_branch, "files": edits,
                               "message": "Mango Code: " + str(proposal.get("summary", "Proposed change"))[:200]})
    result_sha = commit["commit"]["sha"]
    # Re-fetch published content at exact result SHA: CI never tests a model's claimed version.
    checked_files = {path: await gitea.file(repo, path, result_sha) for path in updated}
    ci_command = task.get("ci_command")
    ci = None
    if ci_command:
        checked_files = await gitea.snapshot(repo,result_sha)
        ci = await (sandbox or Sandbox(runtime=task.get("ci_runtime", "python"))).run(checked_files, ci_command, result_sha, cancelled)
        ci['scope'] = 'repository_snapshot'
        ci['file_count'] = len(checked_files)
        result["checked_sha"] = result_sha
        await check(write=True)
        await gitea.request("POST", f"/repos/{repo}/statuses/{result_sha}", json={"state": "success" if ci["passed"] else "failure",
                            "context": "mango/ci", "description": "Repository snapshot CI: " + ("passed" if ci["passed"] else "failed")})
    await check(write=True)
    body = (f"Source: `{sha}`\nResult: `{result_sha}`\n\n" + str(proposal.get("summary", ""))[:2000] +
            "\n\n" + (f"CI on `{result_sha}`: {'passed' if ci['passed'] else 'failed'}; bounded repository snapshot supplied."
                          if ci else "CI not run: no command was configured. Human review is required.") +
            "\n\nCreated by Mango Code. Merge is reserved for an authorized human.")
    pull = await gitea.request("POST", f"/repos/{repo}/pulls", json={"head": target_branch, "base": branch,
                                 "title": "Mango Code: " + str(proposal.get("summary", "Proposed change"))[:150], "body": body})
    result.update(text=str(proposal.get("summary", "")), result_sha=result_sha, pr_url=pull.get("html_url"), ci=ci)
    return result
