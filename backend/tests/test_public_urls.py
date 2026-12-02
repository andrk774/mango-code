from mango.config import settings
from mango.public_urls import public_link, public_result


def test_historical_links_use_browser_origin_without_modifying_evidence(monkeypatch):
    monkeypatch.setattr(settings,'gitea_url','http://gitea:3000')
    monkeypatch.setattr(settings,'gitea_public_url','http://localhost:3300')
    source={'pr_url':'http://gitea:3000/team/repo/pulls/17',
            'sources':[{'url':'http://gitea:3000/team/repo/src/commit/abc/app.py#L1'}]}
    result=public_result(source)
    assert result['pr_url']=='http://localhost:3300/team/repo/pulls/17'
    assert result['sources'][0]['url'].endswith('app.py#L1')
    assert source['pr_url'].startswith('http://gitea:3000/')
    for value in ('http://gitea:3000.attacker.test/file','https://example.org/file','http://user@gitea:3000/file'):
        assert public_link(value)==value
