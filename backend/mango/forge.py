"""Repository browsing and GitHub migration through the authenticated Gitea API."""
import re
import uuid
from urllib.parse import quote, urlsplit
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from . import db
from . import imports

class CreateRepo(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,80}$')
    description: str = Field(default='', max_length=1000)
    require_ci: bool = True

class ImportRepo(CreateRepo):
    source: str = Field(max_length=300)
    mirror: bool = True

class NewPull(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1,max_length=200)
    body: str = Field(default='',max_length=10000)
    head: str = Field(min_length=1,max_length=200)
    base: str = Field(min_length=1,max_length=200)


def github_source(value):
    url=urlsplit(value)
    if url.scheme!='https' or url.netloc!='github.com' or url.query or url.fragment or not re.fullmatch(r'/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+(?:\.git)?',url.path):
        raise HTTPException(422,'Разрешён только HTTPS URL github.com/owner/repository без токена, параметров и порта')
    if '..' in url.path:
        raise HTTPException(422,'Некорректный путь GitHub')
    return value


def router(session):
    routes=APIRouter(prefix='/api/forge')
    def audit(user,action,detail):
        with db.connection() as conn: db.audit(conn,user['id'],action,detail=detail)

    @routes.post('/repos',status_code=201)
    async def create(data:CreateRepo,auth=Depends(session)):
        repo=await auth[1].request('POST','/user/repos',json={'name':data.name,'description':data.description,'private':True,'auto_init':True,'default_branch':'main'})
        if data.require_ci:
            try:
                await auth[1].request('POST',f'/repos/{repo["full_name"]}/branch_protections',json={'branch_name':'main','enable_push':False,'enable_force_push':False,'required_approvals':1,'enable_status_check':True,'status_check_contexts':['mango/ci'],'block_on_rejected_reviews':True})
            except HTTPException:
                raise HTTPException(502,'Репозиторий создан, но защита main не настроена. Настройте обязательную проверку mango/ci в Gitea перед merge.')
        audit(auth[0],'repository.created',repo['full_name'])
        return repo

    @routes.post('/imports',status_code=202)
    async def migrate(data:ImportRepo,auth=Depends(session)):
        github_source(data.source)
        return await imports.submit(data,auth)

    @routes.get('/imports')
    async def import_list(auth=Depends(session)):
        with db.connection() as conn:
            rows=conn.execute('SELECT * FROM repository_imports WHERE user_id=%s ORDER BY updated_at DESC LIMIT 100',(auth[0]['id'],)).fetchall()
        return [imports.public(row) for row in rows]

    @routes.get('/imports/{job_id}')
    async def import_status(job_id:uuid.UUID,auth=Depends(session)):
        return imports.public(imports.owned(job_id,auth[0]['id']))

    @routes.post('/imports/{job_id}/reconcile')
    async def import_reconcile(job_id:uuid.UUID,auth=Depends(session)):
        row=imports.owned(job_id,auth[0]['id'])
        if row['state'] in ('uncertain','failed'):
            try:
                await imports.reconcile(row,auth[1])
            except HTTPException:
                raise HTTPException(502,'Не удалось подтвердить готовность или настроить защиту ветки. Повторите проверку позже.')
        return imports.public(imports.owned(job_id,auth[0]['id']))

    @routes.post('/imports/{job_id}/retry',status_code=202)
    async def import_retry(job_id:uuid.UUID,auth=Depends(session)):
        row=imports.owned(job_id,auth[0]['id'])
        if row['state']!='failed':
            raise HTTPException(409,'Повтор разрешён только после подтверждённого отказа; неизвестный исход сначала проверьте')
        if await auth[1].request('GET',f'/repos/{row["login"]}/{row["name"]}',missing_ok=True):
            raise HTTPException(409,'Репозиторий уже существует. Используйте проверку результата; повтор не выполняется.')
        with db.connection() as conn:
            conn.execute("UPDATE repository_imports SET state='queued',attempt=NULL,token=%s,error=NULL,updated_at=now() WHERE id=%s AND state='failed'",(auth[2]['token'],job_id))
        return imports.public(imports.owned(job_id,auth[0]['id']))

    async def tree(client,name,sha):
        data=await client.request('GET',f'/repos/{name}/git/trees/{sha}',params={'recursive':True})
        if data.get('truncated') or len(data.get('tree',[]))>5000:
            raise HTTPException(413,'Дерево слишком велико для браузера пилота')
        return data

    @routes.get('/repos/{owner}/{repo}/tree')
    async def browse(owner:str,repo:str,ref:str=Query(max_length=200),auth=Depends(session)):
        name=owner+'/'+repo
        await auth[1].repo(name)
        commit=await auth[1].request('GET',f'/repos/{name}/commits/{quote(ref,safe="")}')
        sha=commit['sha']
        return {**await tree(auth[1],name,sha),'sha':sha}

    @routes.get('/repos/{owner}/{repo}/file')
    async def file(owner:str,repo:str,path:str,sha:str=Query(pattern=r'^[0-9a-f]{40,64}$'),auth=Depends(session)):
        await auth[1].repo(owner+'/'+repo)
        try: content=await auth[1].file(owner+'/'+repo,path,sha)
        except (ValueError,UnicodeError,KeyError): raise HTTPException(422,'Файл бинарный, слишком большой или исключён политикой безопасности')
        return {'sha':sha,'path':path,'content':content}

    @routes.get('/repos/{owner}/{repo}/search')
    async def search(owner:str,repo:str,sha:str=Query(pattern=r'^[0-9a-f]{40,64}$'),q:str=Query(min_length=1,max_length=100),auth=Depends(session)):
        name=owner+'/'+repo;await auth[1].repo(name)
        data=await tree(auth[1],name,sha)
        hits=[{'path':x['path'],'type':x['type']} for x in data['tree'] if q.casefold() in x['path'].casefold()]
        return {'sha':sha,'matches':hits[:100],'truncated':len(hits)>100,'scope':'file_names'}

    @routes.get('/repos/{owner}/{repo}/pulls')
    async def pulls(owner:str,repo:str,page:int=Query(default=1,ge=1),auth=Depends(session)):
        await auth[1].repo(owner+'/'+repo)
        return await auth[1].request('GET',f'/repos/{owner}/{repo}/pulls',params={'state':'all','page':page,'limit':30})

    @routes.get('/repos/{owner}/{repo}/pulls/{number}')
    async def pull(owner:str,repo:str,number:int,auth=Depends(session)):
        name=owner+'/'+repo;await auth[1].repo(name)
        data=await auth[1].pull(name,number)
        diff=await auth[1].diff(name,number)
        current=await auth[1].pull(name,number)
        if current['head']['sha']!=data['head']['sha']:
            raise HTTPException(409,'PR изменился во время чтения; обновите страницу')
        return {'pull':data,'diff':diff,'sha':data['head']['sha']}

    @routes.post('/repos/{owner}/{repo}/pulls',status_code=201)
    async def create_pull(owner:str,repo:str,data:NewPull,auth=Depends(session)):
        name=owner+'/'+repo;repository=await auth[1].repo(name)
        if not repository.get('permissions',{}).get('push'): raise HTTPException(403,'Нужны права записи')
        result=await auth[1].request('POST',f'/repos/{name}/pulls',json=data.model_dump())
        audit(auth[0],'pull.created',name+'#'+str(result['number']))
        return result
    return routes
