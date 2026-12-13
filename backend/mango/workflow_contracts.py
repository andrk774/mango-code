"""Revision-bound acceptance and transport contracts; model text is never proof."""
import hashlib
import json
import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SHA = r'^(?:[a-f0-9]{40}|[a-f0-9]{64})$'


class Criterion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    type: Literal['manual', 'check']
    text: str = Field(min_length=1, max_length=500)


class Project(BaseModel):
    model_config = ConfigDict(extra='forbid')
    repo: str = Field(pattern=r'^[\w.-]+/[\w.-]+$')
    branch: str = Field(min_length=1, max_length=200)
    source_sha: str = Field(pattern=SHA)


class ContextFile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    path: str = Field(min_length=1, max_length=300)
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')


class Conversation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['user', 'assistant']
    text: str = Field(max_length=3000)


class Handoff(BaseModel):
    model_config = ConfigDict(extra='forbid')
    format: Literal['mango-task/v1']
    request_id: uuid.UUID
    project: Project
    task: dict
    context: list[ContextFile] = Field(min_length=1, max_length=28)
    conversation: list[Conversation] = Field(default_factory=list, max_length=6)
    plan: dict | None = None


class Confirmation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    criterion_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    revision: str = Field(pattern=SHA)


def request_hash(data, context=None):
    return hashlib.sha256(json.dumps({'task': data, 'context': context}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def revision(task):
    return (task.get('result') or {}).get('result_sha') or task['source_sha']


def acceptance(task):
    params = task.get('params') or {}
    result = task.get('result') or {}
    target = revision(task)
    evidence = params.get('acceptance_evidence', {})
    rows = []
    for criterion in params.get('acceptance', []):
        row = {**criterion, 'revision': target, 'status': 'pending'}
        if task.get('stale'):
            row['status'] = 'stale'
        elif criterion['type'] == 'check':
            ci = result.get('ci') or {}
            if result.get('checked_sha') == target and ci.get('sha') == target:
                row['status'] = 'verified' if ci.get('passed') is True else 'failed'
        else:
            proof = evidence.get(criterion['id'])
            if proof:
                row['status'] = 'confirmed' if proof.get('revision') == target else 'stale'
                row['confirmation'] = proof
        rows.append(row)
    return {'revision': target, 'criteria': rows,
            'ready': bool(rows) and task['state'] == 'succeeded' and all(r['status'] in ('verified', 'confirmed') for r in rows),
            'basis': 'recorded_revision_not_unchecked_working_tree'}


def documentation_path(path):
    return bool(re.search(r'\.(?:md|rst|txt)$', path, re.I) or re.search(r'(?:^|/)(?:openapi|swagger)\.(?:json|ya?ml)$', path, re.I))
