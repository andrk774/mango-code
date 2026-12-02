"""Translate historical internal Gitea links at the presentation boundary only."""
from copy import deepcopy
from urllib.parse import urlsplit, urlunsplit
from .config import settings


def public_link(value):
    if not isinstance(value,str):
        return value
    try:
        source=urlsplit(settings.gitea_url)
        target=urlsplit(settings.gitea_public_url)
        link=urlsplit(value)
        prefix=source.path.rstrip('/')
        if (link.scheme,link.netloc)!=(source.scheme,source.netloc) or link.username or link.password:
            return value
        if prefix and not (link.path==prefix or link.path.startswith(prefix+'/')):
            return value
        return urlunsplit((target.scheme,target.netloc,target.path.rstrip('/')+link.path[len(prefix):],link.query,link.fragment))
    except ValueError:
        return value


def public_result(result):
    if not isinstance(result,dict):
        return result
    result=deepcopy(result)
    for key in ('pr_url','pull_request_url','comment_url'):
        if key in result:
            result[key]=public_link(result[key])
    for source in result.get('sources',[]):
        if isinstance(source,dict) and 'url' in source:
            source['url']=public_link(source['url'])
    return result
