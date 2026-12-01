"""Task execution with pinned sources and trusted publication outside the model."""
from __future__ import annotations

import asyncio
import base64
import json
import re
from urllib.parse import quote

from .provider import redact
from .sandbox import Sandbox, validate_path


class StaleSourceError(RuntimeError):
    pass


async def execute_task(task: dict, gitea, provider, cancelled=None, sandbox=None) -> dict:
    repo = task["repo"]
    sha = task["source_sha"]
    branch = task["branch"]
    kind = task["kind"]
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
    numbered = {path: "\n".join(f"{i}: {line}" for i, line in enumerate(content.splitlines(), 1)) for path, content in files.items()}
    if kind == "ci":
        command = task.get("ci_command")
        if not command:
            raise ValueError("CI command is required")
        ci = await (sandbox or Sandbox()).run(files, command, sha, cancelled)
        await check()
        await gitea.request("POST", f"/repos/{repo}/statuses/{sha}", json={"state": "success" if ci["passed"] else "failure",
                            "context": "mango/ci", "description": "Selected-file isolated CI: " + ("passed" if ci["passed"] else "failed")})
        return {"text": "CI passed" if ci["passed"] else "CI failed", "source_sha": sha,
                "result_sha": sha, "checked_sha": sha, "ci": ci, "usage": None,
                "estimated_cost_usd": None, "actual_cost_usd": None}
    context = {"repository": repo, "source_sha": sha, "question": task.get("prompt", ""), "files": numbered}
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
    elif kind != "question":
        raise ValueError("Unsupported task kind")
    await check(write=kind == "fix")
    if task.get("budget") is not None and hasattr(provider, "check_budget"):
        provider.check_budget(instruction, context, float(task["budget"]))
    answer = await provider.complete(instruction, context)
    await check(write=kind == "fix")
    links = [{"path": path, "line_start": 1, "line_end": max(1, len(content.splitlines())),
              "url": repository.get("html_url", "") + "/src/commit/" + sha + "/" + quote(path, safe="/") +
                     "#L1-L" + str(max(1, len(content.splitlines())))}
             for path, content in files.items()]
    result = {**answer, "source_sha": sha, "result_sha": None, "checked_sha": None, "sources": links}
    if kind == "review":
        body = f"Mango Code AI review · {sha}\n\n{answer['text']}\n\nAI analysis is not an independent CI check."
        published = await gitea.request("POST", f"/repos/{repo}/issues/{int(task['pr_number'])}/comments", json={"body": body})
        result["comment_url"] = published.get("html_url")
    if kind != "fix":
        return result
    try:
        proposal = json.loads(answer["text"])
        changes = proposal["files"]
        if not isinstance(changes, list) or not 1 <= len(changes) <= 24:
            raise ValueError()
        updated = dict(files)
        seen = set()
        for change in changes:
            path = validate_path(change["path"])
            content = change["content"]
            if path not in files or path in seen or not isinstance(content, str) or len(content) > 32000:
                raise ValueError()
            if redact(content, (getattr(gitea, "token", ""),)) != content:
                raise ValueError()
            seen.add(path)
            updated[path] = content
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("Model patch rejected: invalid JSON, paths, duplicate files or secrets") from exc
    if all(updated[p] == files[p] for p in updated):
        raise ValueError("Model proposed no changes")
    # Unique deterministic task branch: retries never overwrite a previous publication.
    task_id = str(task["id"])
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,64}", task_id):
        raise ValueError("Invalid task identifier")
    target_branch = "mango/task-" + task_id
    await check(write=True)
    await gitea.request("POST", f"/repos/{repo}/branches", json={"new_branch_name": target_branch, "old_ref_name": sha})
    edits = []
    for path in seen:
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
        ci = await (sandbox or Sandbox()).run(checked_files, ci_command, result_sha, cancelled)
        result["checked_sha"] = result_sha
        await check(write=True)
        await gitea.request("POST", f"/repos/{repo}/statuses/{result_sha}", json={"state": "success" if ci["passed"] else "failure",
                            "context": "mango/ci", "description": "Selected-file isolated CI: " + ("passed" if ci["passed"] else "failed")})
    await check(write=True)
    body = (f"Source: `{sha}`\nResult: `{result_sha}`\n\n" + str(proposal.get("summary", ""))[:2000] +
            "\n\n" + (f"CI on `{result_sha}`: {'passed' if ci['passed'] else 'failed'}; only the explicitly selected files were supplied."
                          if ci else "CI not run: no command was configured. Human review is required.") +
            "\n\nCreated by Mango Code. Merge is reserved for an authorized human.")
    pull = await gitea.request("POST", f"/repos/{repo}/pulls", json={"head": target_branch, "base": branch,
                                 "title": "Mango Code: " + str(proposal.get("summary", "Proposed change"))[:150], "body": body})
    result.update(text=str(proposal.get("summary", "")), result_sha=result_sha, pr_url=pull.get("html_url"), ci=ci)
    return result
