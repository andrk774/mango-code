import os
from dataclasses import dataclass


@dataclass
class Settings:
    database_url: str = os.getenv('DATABASE_URL', 'postgresql://mango@localhost/mango')
    gitea_url: str = os.getenv('GITEA_URL', 'http://localhost:3300')
    gitea_public_url: str = os.getenv('GITEA_PUBLIC_URL', 'http://localhost:3300')
    secret_key: str = os.getenv('SECRET_KEY', '')
    webhook_secret: str = os.getenv('WEBHOOK_SECRET', '')
    worker_token: str = os.getenv('WORKER_TOKEN', '')
    secure_cookie: bool = os.getenv('SECURE_COOKIE', 'false').lower() == 'true'
    max_parallel: int = int(os.getenv('MAX_PARALLEL', '2'))
    user_budget: float = float(os.getenv('USER_BUDGET', '10'))
    org_budget: float = float(os.getenv('ORG_BUDGET', '50'))
    max_task_budget: float = float(os.getenv('MAX_TASK_BUDGET', '1'))
    task_timeout: int = int(os.getenv('TASK_TIMEOUT', '600'))
    lease_seconds: int = int(os.getenv('LEASE_SECONDS', '45'))


settings = Settings()
