# Mango Code CLI

Use the same virtual environment as the backend: `python scripts/mango.py --help`.
The CLI exchanges a Gitea personal access token for a short-lived Mango session
and logs out after each command. It prompts without echo. For automation, inject
`MANGO_TOKEN` from your secret manager into the process environment; never put it
in arguments, source files, shell history or CI logs. `MANGO_URL` defaults to
`http://localhost:8088`. Remote hosts require HTTPS. Redirects and proxy environment
variables are disabled to avoid forwarding credentials unexpectedly.

```powershell
.venv\Scripts\python.exe scripts/mango.py repos
.venv\Scripts\python.exe scripts/mango.py tasks
.venv\Scripts\python.exe scripts/mango.py settings
.venv\Scripts\python.exe scripts/mango.py run --repo team/project --kind ci --file test.py --argv '["python","test.py"]'
.venv\Scripts\python.exe scripts/mango.py run --repo team/project --kind ci --runtime node --file test.js --argv '["node","test.js"]'
.venv\Scripts\python.exe scripts/mango.py task TASK_UUID
.venv\Scripts\python.exe scripts/mango.py cancel TASK_UUID
```

For question/review/explain/fix, select files with repeated `--file`, pass a UTF-8
`--prompt-file`, and set a per-task `--budget`. Fix publication requires `--pr`
and `--ci-task` from a successful CI task; backend authorization and SHA checks
remain authoritative. JSON responses go to stdout; failures exit nonzero without
printing credentials or upstream exception payloads. The CLI never approves or
merges a pull request automatically. `health` returns authenticated API health;
`scripts/load_probe.py` is the separate unauthenticated liveness probe.
