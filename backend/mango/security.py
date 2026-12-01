import re
from cryptography.fernet import Fernet
from .config import settings


def encrypt(value: str) -> str:
    return Fernet(settings.secret_key.encode()).encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return Fernet(settings.secret_key.encode()).decrypt(value.encode()).decode()


def redact(value: str) -> str:
    value = re.sub(r'(?i)(authorization\s*[:=]\s*|bearer\s+|token\s*[:=]\s*|password\s*[:=]\s*|api[_-]?key\s*[:=]\s*)[^\s,;]+', r'\1[REDACTED]', value)
    value = re.sub(r'(?s)-----BEGIN .*?PRIVATE KEY-----.*?-----END .*?PRIVATE KEY-----', '[REDACTED KEY]', value)
    return re.sub(r'\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{15,})\b', '[REDACTED]', value)


def safe_file(path: str) -> str:
    if not path or path.startswith(('/', '\\')) or '\\' in path or any(p in ('', '.', '..') for p in path.split('/')) or '\x00' in path:
        raise ValueError('Invalid repository path')
    if any(p.lower() in ('.git', '.env', '.ssh') for p in path.split('/')) or path.lower().endswith(('.pem', '.key')):
        raise ValueError('Sensitive path excluded')
    return path
