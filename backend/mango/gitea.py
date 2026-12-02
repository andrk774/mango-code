import base64
from urllib.parse import quote
import httpx
from fastapi import HTTPException
from .config import settings
from .security import safe_file


class Gitea:
    def __init__(self, token: str):
        self.token = token

    async def request(self, method: str, path: str, **kwargs):
        missing_ok = kwargs.pop('missing_ok', False)
        if not path.startswith('/') or '..' in path or '://' in path:
            raise ValueError('Invalid API path')
        async with httpx.AsyncClient(timeout=20, follow_redirects=False, trust_env=False) as client:
            async with client.stream(method, settings.gitea_url.rstrip('/') + '/api/v1' + path,
                                     headers={'Authorization': 'token ' + self.token}, **kwargs) as response:
                if response.status_code == 404 and missing_ok and method == 'GET':
                    return None
                if response.status_code in (401, 403, 404):
                    raise HTTPException(403, 'Нет доступа к ресурсу Gitea')
                if response.status_code in (400, 409, 422):
                    raise HTTPException(response.status_code, 'Gitea отклонила изменение: проверьте данные, уникальность логина/email и права токена')
                if response.status_code >= 400:
                    raise HTTPException(502, 'Ошибка Gitea: ' + str(response.status_code))
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 2_000_000:
                        raise HTTPException(413, 'Ответ Gitea превышает лимит')
                if not data:
                    return None
                if 'json' in response.headers.get('content-type', ''):
                    import json
                    return json.loads(data)
                return data.decode('utf-8', errors='replace')

    async def user(self):
        return await self.request('GET', '/user')

    async def repo(self, name):
        result = await self.request('GET', '/repos/' + name)
        if not result.get('permissions', {}).get('pull'):
            raise HTTPException(403, 'Нет прав чтения репозитория')
        return result

    async def branches(self, repo):
        return await self.request('GET', f'/repos/{repo}/branches', params={'limit': 100})

    async def file(self, repo, path, sha):
        result = await self.request('GET', f'/repos/{repo}/contents/{quote(safe_file(path), safe="/")}', params={'ref': sha})
        if not isinstance(result, dict) or result.get('type') != 'file' or result.get('size', 0) > 100_000:
            raise ValueError('Not a small regular file')
        return base64.b64decode(result['content']).decode('utf-8')

    async def pull(self, repo, number):
        return await self.request('GET', f'/repos/{repo}/pulls/{int(number)}')

    async def diff(self, repo, number):
        return await self.request('GET', f'/repos/{repo}/pulls/{int(number)}.diff')

    async def snapshot(self, repo, sha):
        from .snapshot import snapshot
        return await snapshot(self,repo,sha)
