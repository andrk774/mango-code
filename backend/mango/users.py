"""Gitea is the only identity/permission store. Admin PAT never leaves the API."""
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, SecretStr, ConfigDict

from . import db


def public_user(user):
    return {**{key: user.get(key) for key in ('id','login','full_name','email','created','last_login')},
            'role': 'admin' if user.get('is_admin') else 'member',
            'enabled': not user.get('prohibit_login', False) and user.get('active', True)}


class NewUser(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: str = Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,38}$')
    email: str = Field(pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$', max_length=254)
    full_name: str = Field(default='', max_length=100)
    password: SecretStr = Field(min_length=12, max_length=128)


class EditUser(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['admin','member']
    enabled: bool
    full_name: str = Field(max_length=100)


class MemberRole(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['read','write','admin']


def router(session):
    routes = APIRouter(prefix='/api')

    async def administrator(auth=Depends(session)):
        if not auth[0].get('is_admin'):
            raise HTTPException(403, 'Только администратор платформы может управлять аккаунтами')
        return auth

    async def repository_admin(owner, repo, auth):
        repository = await auth[1].repo(owner+'/'+repo)
        if not repository.get('permissions',{}).get('admin'):
            raise HTTPException(403,'Управлять доступом может только администратор проекта')
        return repository

    @routes.get('/admin/users')
    async def users(page: int = Query(default=1, ge=1), auth=Depends(administrator)):
        items = await auth[1].request('GET','/admin/users',params={'page':page,'limit':50})
        return {'items':[public_user(user) for user in items], 'page':page, 'has_more':len(items)==50}

    @routes.post('/admin/users',status_code=201)
    async def create_user(data:NewUser, auth=Depends(administrator)):
        with db.connection() as conn:
            db.audit(conn,auth[0]['id'],'user.create.requested',detail=data.username)
        user = await auth[1].request('POST','/admin/users',json={
            'username':data.username,'email':data.email,'full_name':data.full_name,
            'password':data.password.get_secret_value(),'must_change_password':True,
            'send_notify':False,'visibility':'private'})
        with db.connection() as conn:
            db.audit(conn,auth[0]['id'],'user.created',detail=user['login'])
        return public_user(user)

    @routes.patch('/admin/users/{username}')
    async def update_user(username:str, data:EditUser, auth=Depends(administrator)):
        # Nonblocking global administration lock avoids cross-demotion races.
        with db.connection() as conn:
            if not conn.execute('SELECT pg_try_advisory_xact_lock(73201852) AS locked').fetchone()['locked']:
                raise HTTPException(409,'Другой администратор меняет права; повторите запрос')
            actor = await auth[1].user()
            if not actor.get('is_admin'):
                raise HTTPException(403,'Административные права отозваны')
            target = await auth[1].request('GET','/users/'+quote(username,safe=''))
            if target['id']==actor['id'] and (data.role!='admin' or not data.enabled):
                raise HTTPException(409,'Нельзя отключить себя или снять с себя роль администратора')
            # Fetch authoritative admin-only data, rather than accepting source_id from the client.
            user = await auth[1].request('PATCH','/admin/users/'+quote(username,safe=''),json={
                'source_id':target.get('source_id',0), 'login_name':target.get('login_name',target['login']),
                'full_name':data.full_name,'admin':data.role=='admin','active':data.enabled,'prohibit_login':not data.enabled})
            conn.execute('DELETE FROM sessions WHERE user_id=%s',(target['id'],))
            db.audit(conn,actor['id'],'user.updated',detail=f"{target['login']}: role={data.role}, enabled={data.enabled}")
        return public_user(user)

    @routes.get('/admin/user-audit')
    async def user_audit(auth=Depends(administrator)):
        with db.connection() as conn:
            return conn.execute("SELECT id,user_id,action,detail,created_at FROM audit WHERE action LIKE 'user.%%' OR action LIKE 'member.%%' ORDER BY id DESC LIMIT 100").fetchall()

    @routes.get('/repos/{owner}/{repo}/members')
    async def members(owner:str,repo:str,page:int=Query(default=1,ge=1),auth=Depends(session)):
        repository = await repository_admin(owner,repo,auth)
        prefix=f'/repos/{owner}/{repo}/collaborators'
        rows = await auth[1].request('GET',prefix,params={'page':page,'limit':50})
        result=[]
        for user in rows:
            rights = await auth[1].request('GET',prefix+'/'+quote(user['login'],safe='')+'/permission')
            result.append({'id':user['id'],'login':user['login'],'full_name':user.get('full_name',''),
                           'permission':rights['permission'],'protected':user['id'] in (auth[0]['id'],repository['owner']['id'])})
        return {'items':result,'has_more':len(rows)==50,'page':page,
                'owner':repository['owner']['login'], 'note':'Здесь управляются прямые назначения. Команды и организации могут предоставлять дополнительные права в Gitea.'}

    async def change_member(owner,repo,username,role,auth):
        repository=await repository_admin(owner,repo,auth)
        target=await auth[1].request('GET','/users/'+quote(username,safe=''))
        if target['id'] in (auth[0]['id'],repository['owner']['id']):
            raise HTTPException(409,'Права владельца и собственный доступ изменяются через Gitea')
        path=f'/repos/{owner}/{repo}/collaborators/'+quote(username,safe='')
        await auth[1].request('PUT' if role else 'DELETE',path,**({'json':{'permission':role}} if role else {}))
        effective=await auth[1].request('GET',path+'/permission') if role else None
        with db.connection() as conn:
            db.audit(conn,auth[0]['id'],'member.changed' if role else 'member.removed',
                     detail=f'{owner}/{repo}: {username}: {role or "removed"}')
        return {'ok':True,'effective_permission':effective['permission'] if effective else None}

    @routes.put('/repos/{owner}/{repo}/members/{username}')
    async def set_member(owner:str,repo:str,username:str,data:MemberRole,auth=Depends(session)):
        return await change_member(owner,repo,username,data.role,auth)

    @routes.delete('/repos/{owner}/{repo}/members/{username}')
    async def remove_member(owner:str,repo:str,username:str,auth=Depends(session)):
        return await change_member(owner,repo,username,None,auth)

    return routes
