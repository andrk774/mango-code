from starlette.requests import Request
from mango.rate_limit import client_address


def test_forwarded_identity_only_from_explicit_proxy(monkeypatch):
    request=Request({'type':'http','client':('172.20.0.3',123),'headers':[(b'x-mango-client-ip',b'192.0.2.20')]})
    monkeypatch.delenv('TRUSTED_PROXY_CIDRS',raising=False)
    assert client_address(request)=='172.20.0.3'
    monkeypatch.setenv('TRUSTED_PROXY_CIDRS','172.20.0.3/32')
    assert client_address(request)=='192.0.2.20'
    request.scope['headers']=[(b'x-mango-client-ip',b'invalid, spoofed')]
    assert client_address(Request(request.scope))=='172.20.0.3'
