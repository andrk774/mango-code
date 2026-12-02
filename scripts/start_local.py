"""Run API or worker against the isolated Compose development databases."""
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
for line in (root / '.env').read_text(encoding='utf-8').splitlines():
    if line and not line.startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        os.environ.setdefault(key, value)
os.environ.setdefault('DATABASE_URL', 'postgresql://mango:' + os.environ['MANGO_DB_PASSWORD'] + '@127.0.0.1:5548/mango')
os.environ.setdefault('GITEA_URL', 'http://localhost:3300')
os.environ.setdefault('API_BASE_URL', 'http://localhost:8010')
sys.path.insert(0, str(root / 'backend'))
if len(sys.argv)>1 and sys.argv[1]=='worker':
    import asyncio
    from mango.worker import main
    asyncio.run(main())
else:
    import uvicorn
    uvicorn.run('mango.main:app',host='127.0.0.1',port=8010,proxy_headers=False)
