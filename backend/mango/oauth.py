"""Gitea authorization-code OAuth with PKCE, browser-bound one-use state and refresh."""
import base64
import hashlib
import os
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from . import db
from .config import settings
from .gitea import Gitea
from .security import encrypt, decrypt


def migrate():
    with db.connection() as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS oauth_states (
          state text PRIMARY KEY, binding text NOT NULL, verifier text NOT NULL,
          expires_at timestamptz NOT NULL DEFAULT now()+interval '10 minutes');
          CREATE TABLE IF NOT EXISTS oauth_credentials (
          session_id text PRIMARY KEY, refresh_token text NOT NULL, expires_at timestamptz NOT NULL);''')


def config():
    return (os.getenv('GITEA_OAUTH_CLIENT_ID',''),os.getenv('GITEA_OAUTH_CLIENT_SECRET',''),
            os.getenv('API_PUBLIC_URL','http://localhost:8088').rstrip('/'))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


async def exchange(fields):
    client_id,secret,public=config()
    if not client_id or not secret:
        raise HTTPException(503,'OAuth Gitea не настроен')
    async with httpx.AsyncClient(timeout=20,follow_redirects=False,trust_env=False) as client:
        response=await client.post(settings.gitea_url.rstrip('/')+'/login/oauth/access_token',
                                   data={'client_id':client_id,'client_secret':secret,**fields})
    if response.status_code!=200:
        raise HTTPException(401,'Авторизация Gitea истекла или отозвана; войдите снова')
    try:
        data=response.json()
    except ValueError:
        raise HTTPException(502,'Некорректный ответ OAuth Gitea') from None
    if not isinstance(data,dict) or not isinstance(data.get('access_token'),str) or not data['access_token'] or not isinstance(data.get('refresh_token'),str) or not data['refresh_token'] or type(data.get('expires_in')) is not int or not 1<=data['expires_in']<=86400:
        raise HTTPException(502,'Некорректный ответ OAuth Gitea')
    return data


async def session_token(row):
    with db.connection() as conn:
        credential=conn.execute('SELECT * FROM oauth_credentials WHERE session_id=%s',(row['id'],)).fetchone()
        if not credential:
            return decrypt(row['token'])
        if credential['expires_at']>datetime.now(timezone.utc):
            return decrypt(row['token'])
        if not conn.execute('SELECT pg_try_advisory_xact_lock(%s) AS locked',(int(row['user_id'])+81000000,)).fetchone()['locked']:
            raise HTTPException(409,'Обновление сессии; повторите запрос')
        current=conn.execute('SELECT * FROM sessions WHERE id=%s AND expires_at>now()',(row['id'],)).fetchone()
        credential=conn.execute('SELECT * FROM oauth_credentials WHERE session_id=%s',(row['id'],)).fetchone()
        if not current or not credential:
            raise HTTPException(401,'Сессия завершена')
        if credential['expires_at']>datetime.now(timezone.utc):
            row['token']=current['token']
            return decrypt(current['token'])
        data=await exchange({'grant_type':'refresh_token','refresh_token':decrypt(credential['refresh_token'])})
        token=encrypt(data['access_token'])
        conn.execute('UPDATE sessions SET token=%s WHERE id=%s',(token,row['id']))
        conn.execute("UPDATE tasks SET token=%s WHERE user_id=%s AND token=%s AND state IN ('queued','running')",(token,row['user_id'],current['token']))
        conn.execute('UPDATE oauth_credentials SET refresh_token=%s,expires_at=now()+make_interval(secs => %s) WHERE session_id=%s',
                     (encrypt(data['refresh_token']),max(1,data['expires_in']-30),row['id']))
        row['token']=token
        return data['access_token']


async def task_token(token,user_id):
    with db.connection() as conn:
        row=conn.execute('SELECT * FROM sessions WHERE user_id=%s AND token=%s AND expires_at>now()',(user_id,token)).fetchone()
    return await session_token(row) if row else decrypt(token)


def router():
    routes=APIRouter(prefix='/auth/gitea')

    @routes.get('/status')
    async def status():
        client,secret,_=config()
        return {'enabled':bool(client and secret)}

    @routes.get('/start')
    async def start():
        client,secret,public=config()
        if not client or not secret:
            raise HTTPException(503,'OAuth Gitea не настроен')
        state=secrets.token_urlsafe(32);binding=secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(48)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        with db.connection() as conn:
            conn.execute('DELETE FROM oauth_states WHERE expires_at<now()')
            conn.execute('DELETE FROM oauth_credentials WHERE session_id NOT IN (SELECT id FROM sessions WHERE expires_at>now())')
            conn.execute('INSERT INTO oauth_states(state,binding,verifier) VALUES(%s,%s,%s)',(digest(state),digest(binding),encrypt(verifier)))
        params={'client_id':client,'redirect_uri':public+'/auth/gitea/callback','response_type':'code',
                'scope':'write:user write:repository write:issue','state':state,'code_challenge':challenge,'code_challenge_method':'S256'}
        response=RedirectResponse(settings.gitea_public_url.rstrip('/')+'/login/oauth/authorize?'+urlencode(params),status_code=302)
        response.set_cookie('mango_oauth_state',binding,httponly=True,secure=settings.secure_cookie,samesite='lax',max_age=600,path='/auth/gitea')
        return response

    @routes.get('/callback')
    async def callback(request:Request,code:str='',state:str='',error:str=''):
        if error or not code or not state or len(code)>2048 or len(state)>128:
            raise HTTPException(400,'Авторизация не завершена')
        binding=request.cookies.get('mango_oauth_state','')
        with db.connection() as conn:
            record=conn.execute('DELETE FROM oauth_states WHERE state=%s AND binding=%s AND expires_at>now() RETURNING verifier',
                                (digest(state),digest(binding))).fetchone()
        if not record:
            raise HTTPException(400,'OAuth state недействителен, истёк или уже использован')
        _,_,public=config()
        data=await exchange({'grant_type':'authorization_code','code':code,'redirect_uri':public+'/auth/gitea/callback','code_verifier':decrypt(record['verifier'])})
        user=await Gitea(data['access_token']).user()
        if user.get('prohibit_login') or user.get('active') is False:
            raise HTTPException(403,'Учётная запись отключена')
        value=secrets.token_urlsafe(48);session_id=digest(value)
        with db.connection() as conn:
            conn.execute('INSERT INTO sessions(id,user_id,login,token) VALUES(%s,%s,%s,%s)',(session_id,user['id'],user['login'],encrypt(data['access_token'])))
            conn.execute('INSERT INTO oauth_credentials(session_id,refresh_token,expires_at) VALUES(%s,%s,now()+make_interval(secs => %s))',
                        (session_id,encrypt(data['refresh_token']),max(1,data['expires_in']-30)))
            db.audit(conn,user['id'],'session.oauth.created')
        response=RedirectResponse(public+'/',status_code=303)
        response.set_cookie('mango_session',value,httponly=True,secure=settings.secure_cookie,samesite='strict',max_age=43200)
        response.delete_cookie('mango_oauth_state',path='/auth/gitea')
        return response
    return routes
