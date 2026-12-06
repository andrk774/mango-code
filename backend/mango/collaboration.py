"""Project-scoped collaboration. Drafts are never executed or committed implicitly."""
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb
from . import db


class Node(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    kind: Literal['process', 'database', 'decision', 'note'] = 'process'
    label: str = Field(max_length=160)
    x: int = Field(ge=0, le=1400)
    y: int = Field(ge=0, le=900)


class Edge(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    source: str
    target: str
    label: str = Field(default='', max_length=80)


class Diagram(BaseModel):
    model_config = ConfigDict(extra='forbid')
    nodes: list[Node] = Field(default_factory=list, max_length=80)
    edges: list[Edge] = Field(default_factory=list, max_length=160)

    @model_validator(mode='after')
    def references(self):
        ids = {n.id for n in self.nodes}
        if len(ids) != len(self.nodes) or len({e.id for e in self.edges}) != len(self.edges):
            raise ValueError('Повторяющийся идентификатор')
        if any(e.source not in ids or e.target not in ids or e.source == e.target for e in self.edges):
            raise ValueError('Связь должна соединять два существующих блока')
        return self


class CreateRoom(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: uuid.UUID
    title: str = Field(min_length=1, max_length=120)


class CodeChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)
    code: str = Field(max_length=100_000)
    language: Literal['python', 'javascript', 'typescript', 'go', 'java', 'sql', 'text']


class DiagramChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1)
    diagram: Diagram


def router(session):
    routes = APIRouter(prefix='/api/collaboration')

    async def access(auth, owner, repo, write=False):
        name = owner + '/' + repo
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', name):
            raise HTTPException(422, 'Некорректный проект')
        repository = await auth[1].repo(name)
        allowed = bool(repository.get('permissions', {}).get('push'))
        if write and not allowed:
            raise HTTPException(403, 'Для редактирования нужны права записи в проект')
        # Bind to immutable Gitea repository ID: renaming/deleting and recreating
        # the same path must never give access to the former project's drafts.
        return repository['id'], allowed

    @routes.get('/{owner}/{repo}/rooms')
    async def rooms(owner: str, repo: str, auth=Depends(session)):
        repo_id, allowed = await access(auth, owner, repo)
        with db.connection() as conn:
            rows = conn.execute('SELECT id,title,updated_at FROM collaboration_rooms WHERE repo_id=%s ORDER BY updated_at DESC LIMIT 200', (repo_id,)).fetchall()
        return dict(items=rows, can_edit=allowed)

    @routes.post('/{owner}/{repo}/rooms', status_code=201)
    async def create(owner: str, repo: str, data: CreateRoom, auth=Depends(session)):
        repo_id, _ = await access(auth, owner, repo, True)
        if not data.title.strip():
            raise HTTPException(422, 'Укажите название')
        with db.connection() as conn:
            conn.execute('SELECT pg_advisory_xact_lock(%s)', (repo_id,))
            existing = conn.execute('SELECT id,repo_id FROM collaboration_rooms WHERE id=%s', (data.id,)).fetchone()
            if existing:
                if existing['repo_id'] != repo_id:
                    raise HTTPException(409, 'Идентификатор уже используется')
                return dict(id=data.id)
            if conn.execute('SELECT count(*) AS n FROM collaboration_rooms WHERE repo_id=%s', (repo_id,)).fetchone()['n'] >= 200:
                raise HTTPException(409, 'В проекте уже 200 комнат')
            conn.execute('INSERT INTO collaboration_rooms(id,repo_id,title,created_by) VALUES(%s,%s,%s,%s)', (data.id, repo_id, data.title.strip(), auth[0]['id']))
            db.audit(conn, auth[0]['id'], 'collaboration.created', detail=str(data.id))
        return dict(id=data.id)

    @routes.get('/{owner}/{repo}/rooms/{room}')
    async def get(owner: str, repo: str, room: uuid.UUID, auth=Depends(session)):
        repo_id, allowed = await access(auth, owner, repo)
        with db.connection() as conn:
            row = conn.execute('SELECT * FROM collaboration_rooms WHERE id=%s AND repo_id=%s', (room, repo_id)).fetchone()
        if not row:
            raise HTTPException(404, 'Комната не найдена')
        return dict(row, can_edit=allowed)

    async def update(auth, owner, repo, room, kind, data):
        repo_id, _ = await access(auth, owner, repo, True)
        with db.connection() as conn:
            row = conn.execute('SELECT * FROM collaboration_rooms WHERE id=%s AND repo_id=%s FOR UPDATE', (room, repo_id)).fetchone()
            if not row:
                raise HTTPException(404, 'Комната не найдена')
            if row[kind + '_version'] != data.version:
                raise HTTPException(409, 'Другой участник уже сохранил изменения. Ваш черновик сохранён в окне редактора.')
            if kind == 'code':
                conn.execute('UPDATE collaboration_rooms SET code=%s,language=%s,code_version=code_version+1,updated_at=now() WHERE id=%s', (data.code, data.language, room))
            else:
                conn.execute('UPDATE collaboration_rooms SET diagram=%s,diagram_version=diagram_version+1,updated_at=now() WHERE id=%s', (Jsonb(data.diagram.model_dump()), room))
            return dict(version=data.version + 1)

    @routes.put('/{owner}/{repo}/rooms/{room}/code')
    async def code(owner: str, repo: str, room: uuid.UUID, data: CodeChange, auth=Depends(session)):
        return await update(auth, owner, repo, room, 'code', data)

    @routes.put('/{owner}/{repo}/rooms/{room}/diagram')
    async def diagram(owner: str, repo: str, room: uuid.UUID, data: DiagramChange, auth=Depends(session)):
        return await update(auth, owner, repo, room, 'diagram', data)

    return routes
