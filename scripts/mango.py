"""Mango Code CLI. Authentication never appears in command arguments or output."""
import argparse
import getpass
import json
import os
from urllib.parse import urlsplit
import httpx


def endpoint(value):
    u = urlsplit(value)
    if not u.hostname or u.username or u.password or u.query or u.fragment or u.scheme not in ('http','https'):
        raise ValueError('Use a plain HTTP(S) API base URL without credentials')
    if u.scheme != 'https' and u.hostname not in ('localhost','127.0.0.1','::1'):
        raise ValueError('Remote servers require HTTPS')
    return value.rstrip('/')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server',default=os.getenv('MANGO_URL','http://localhost:8088'))
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('repos','tasks','health','settings'): sub.add_parser(name)
    get=sub.add_parser('task');get.add_argument('id')
    cancel=sub.add_parser('cancel');cancel.add_argument('id')
    create=sub.add_parser('run');create.add_argument('--repo',required=True);create.add_argument('--branch',default='main');create.add_argument('--kind',choices=['ci','question','review','explain','fix'],required=True);create.add_argument('--file',action='append',required=True);create.add_argument('--prompt-file');create.add_argument('--budget',type=float,default=.1);create.add_argument('--pr',type=int);create.add_argument('--ci-task');create.add_argument('--argv',help='CI command as JSON array')
    create.add_argument('--runtime',choices=['python','node','go'],default='python')
    args=parser.parse_args()
    try:
        base=endpoint(args.server)
        token=os.getenv('MANGO_TOKEN') or getpass.getpass('Gitea personal access token: ')
        with httpx.Client(base_url=base,timeout=60,follow_redirects=False,trust_env=False,headers={'X-Mango-Request':'1'}) as client:
            login=client.post('/api/session',json={'token':token})
            if login.status_code!=200: raise RuntimeError(f'Login rejected: HTTP {login.status_code}')
            try:
                if args.command=='run':
                    from pathlib import Path
                    data=dict(repo=args.repo,branch=args.branch,kind=args.kind,files=args.file,prompt=Path(args.prompt_file).read_text(encoding='utf-8') if args.prompt_file else '',budget=args.budget)
                    data['ci_runtime']=args.runtime
                    if args.pr:data['pr_number']=args.pr
                    if args.ci_task:data['ci_task_id']=args.ci_task
                    if args.argv:data['ci_command']=json.loads(args.argv)
                    response=client.post('/api/tasks',json=data)
                elif args.command in ('task','cancel'):
                    import uuid
                    task_id=str(uuid.UUID(args.id))
                    response=client.post(f'/api/tasks/{task_id}/cancel') if args.command=='cancel' else client.get(f'/api/tasks/{task_id}')
                else: response=client.get('/api/'+args.command)
                if response.status_code>=400: raise RuntimeError(f'Request rejected: HTTP {response.status_code}')
                # Redact literal credential even if an upstream error accidentally reflected it.
                print(json.dumps(response.json(),ensure_ascii=False,indent=2,default=str).replace(token,'[REDACTED]'))
            finally: client.delete('/api/session')
    except (httpx.HTTPError,ValueError,RuntimeError,OSError) as exc:
        parser.exit(1,f'{type(exc).__name__}: operation failed; check server/configuration.\n')

if __name__=='__main__':main()
