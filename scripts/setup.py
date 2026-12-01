"""Generate private, unique development secrets. Never replaces an existing file."""
import base64
import os
from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
path = root / '.env'
values = {
    'POSTGRES_PASSWORD': secrets.token_hex(32),
    'GITEA_DB_PASSWORD': secrets.token_hex(32),
    'MANGO_DB_PASSWORD': secrets.token_hex(32),
    'SECRET_KEY': base64.urlsafe_b64encode(os.urandom(32)).decode(),
    'WEBHOOK_SECRET': secrets.token_hex(32),
    'WORKER_TOKEN': secrets.token_hex(32),
    'GITEA_PUBLIC_URL': 'http://localhost:3300',
    'MODEL_ENDPOINT': 'https://api.openai.com/v1',
    'MODEL_NAME': '',
    'MODEL_API_KEY': '',
}
fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
    stream.write(''.join(f'{key}={value}\n' for key, value in values.items()))
print('Created .env with unique secrets; no administrator account was created.')
