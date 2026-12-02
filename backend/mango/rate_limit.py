"""Shared database limiter; forwarded identity is accepted only from configured peers."""
import hashlib
import hmac
import ipaddress
import os
from . import db
from .config import settings


def client_address(request):
    peer = request.client.host if request.client else 'unknown'
    try:
        address = ipaddress.ip_address(peer)
        trusted = [ipaddress.ip_network(x.strip()) for x in os.getenv('TRUSTED_PROXY_CIDRS', '').split(',') if x.strip()]
        if any(address in network for network in trusted):
            # Caddy must overwrite this header, never append a client supplied value.
            forwarded = request.headers.get('x-mango-client-ip', '')
            return str(ipaddress.ip_address(forwarded))
        return str(address)
    except ValueError:
        return peer


def check(request):
    if (request.method, request.url.path) not in {
        ('POST', '/api/session'), ('GET', '/auth/gitea/start'), ('GET', '/auth/gitea/callback')
    }:
        return 0
    limit = int(os.getenv('AUTH_RATE_LIMIT', '20'))
    if not 1 <= limit <= 1000:
        raise RuntimeError('AUTH_RATE_LIMIT must be between 1 and 1000')
    key = hmac.new(settings.secret_key.encode(), client_address(request).encode(), hashlib.sha256).hexdigest()
    with db.connection() as conn:
        conn.execute('DELETE FROM auth_limits WHERE expires_at < now()')
        row = conn.execute('''INSERT INTO auth_limits(key,hits,expires_at) VALUES(%s,1,now()+interval '60 seconds')
          ON CONFLICT(key) DO UPDATE SET hits=least(auth_limits.hits+1,%s)
          RETURNING hits, greatest(1,ceil(extract(epoch FROM expires_at-now())))::integer AS wait''', (key, limit+1)).fetchone()
    return row['wait'] if row['hits'] > limit else 0
