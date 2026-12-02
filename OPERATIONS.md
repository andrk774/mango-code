# Operating Mango Code

These tools are implemented locally. They do not establish production availability,
horizontal Git storage or parity with Origin. Keep the Compose stack on loopback
until a real domain, TLS, backup destination and operational ownership are configured.

## Monitoring and bounded maintenance

On the local Windows installation, run `powershell -File scripts/install-worker-windows.ps1 -Start` once. The current-user scheduled task starts at logon, restarts on failure and has a one-minute repetition trigger; duplicate instances are rejected by the scheduler and a process file lock. It requires an active Windows session and Docker Desktop. It is not a system service running before logon. Logs rotate at 2 MB with three backups in `.runtime/worker-service`. To intentionally stop it, disable **and** stop the scheduled task; killing its process alone triggers recovery. Re-enable and start it after maintenance. `scripts/test-worker-restart.ps1` deliberately terminates only the identified idle worker to verify automatic recovery; do not run it while tasks are queued/running.

Windows model configuration uses current-user DPAPI; the API container receives no model credential. `scripts/configure-model-from-ide.ps1` can explicitly copy an existing local IDE DPAPI configuration without a model request. It does not share the IDE's spending ledger automatically: the operator must reserve any shared acceptance budget separately. Runtime task budgets remain enforced by Mango Code.

Auth attempts share a PostgreSQL bucket (`AUTH_RATE_LIMIT=20` per minute). Set `TRUSTED_PROXY_CIDRS` to the actual Caddy peer IP/network; never trust every source. Caddy overwrites `X-Mango-Client-IP`, and Uvicorn runs with `--no-proxy-headers`. Empty configuration safely groups proxied clients into the proxy's bucket. Update the trusted address if Docker recreates Caddy with a different IP. Direct API callers cannot choose another bucket using forwarding headers.

GitHub migration is asynchronous: POST `/api/forge/imports` returns HTTP 202 and an owner-scoped job. States are queued/running/succeeded/failed/uncertain. Repeated submissions for the same owner/name/parameters return the same job; conflicting parameters return 409. An interrupted migration is never replayed automatically. `/reconcile` checks the actual repository source, creation time and properties before accepting it; `/retry` permits only a confirmed failed job with an absent target. These conservative checks may require manual review when Gitea does not expose enough source metadata. Keep the original job evidence. Only Git data migrates; issues/PR/Actions do not.

Gitea `PUBLIC_URL_DETECTION=never` keeps generated browser links on the configured `GITEA_PUBLIC_URL` rather than a Docker hostname. Historical task result links matching the configured internal Gitea origin are translated when returned to the browser; stored results remain unchanged.

`.github/workflows/checks.yml` installs hash-locked Python dependencies, tests/builds/audits the frontend, creates an ephemeral Gitea/PostgreSQL stack and runs backend/operator/sandbox tests. Public GitHub import tests are opt-in in workflow_dispatch. CI contains no real model key or paid scenario. Local actionlint and equivalent integration checks passed; no remote CI execution is claimed without a configured Git remote/runner.

`python scripts/operations.py health` emits JSON and returns nonzero if no worker
has checked in within 60 seconds, a running lease has expired, local free space is
below 5 GiB, or no encrypted backup newer than 48 hours exists. Set
`--minimum-free-gib` and `--backup-directory` for the deployment. This is an
operator command with direct DB access, not a public metrics endpoint. Configure
an external monitor to run it each minute and alert on nonzero exit. Also monitor
HTTP `/healthz`, API authenticated `/api/health`, PostgreSQL, Docker host disk and
memory, and TLS expiry. A fresh file timestamp alone is not proof of restoreability.

`/internal/metrics` provides Prometheus task-state, active-worker and expired-lease
metrics with `Authorization: Bearer WORKER_TOKEN`. Keep it on the internal network,
load the credential from a protected Prometheus authorization credentials file,
and never put it in a scrape URL or log. This credential also controls worker
operations; restrict its readers to trusted operators.

`python scripts/operations.py retention --older-than-days 30` previews deletion.
Append `--apply` only to remove expired sessions and terminal task payloads older
than the retention interval. Minimum retention is seven days; active tasks, audit
records and cumulative budget counters are preserved. Database backups retain old
payloads until their own retention expiry. Review disk usage and retention against
organizational requirements. Task concurrency, queue count, source bytes, container
RAM/CPU/disk, timeouts and spending limits are enforced by the existing backend;
these are not filesystem quotas on Gitea repositories. Host-level volume quotas
and repository growth alerts remain deployment responsibilities.

## Consistent encrypted backup and separate storage

Use `scripts/backup.py --help` for the existing consistent snapshot. Drain and stop
all workers first. The `--worker-stopped` switch is an operator assertion; it does
not stop remote workers. Backup briefly stops this project's writers, captures
both PostgreSQL databases and Gitea data, encrypts the archive, then restores the
previous service state. Keep the encryption key separately from the archive.
Do not schedule that assertion unless your service supervisor actually guarantees
all workers are stopped and always restarted on failure.

After a successful snapshot, run:

```text
python scripts/export_backup.py --source backups/state.fernet --destination /mnt/mango-backups
```

The destination must already exist and should be a separately mounted storage
system under operator control. SHA-256 is checked before and after publication;
a same-filesystem hard link publishes complete bytes without overwriting an
existing backup. The filesystem must support hard links; unsupported storage fails
closed. An identical existing file is an idempotent success. The tool exports only
`.fernet` files, never the encryption key, and never deletes old backups. A local
folder smoke test is not an off-host durability test. Storage encryption, mount
credentials, retention and remote deletion protection belong to the storage owner.

`deploy/mango-export.service` and `.timer` are opt-in Linux examples for exporting
the newest completed `.fernet` archive. Adjust paths/user/mount first; install only
after a valid backup exists. Nothing installs or enables these units automatically.
Use uniquely named archives (for example with UTC timestamps) for retention; a
fixed name deliberately refuses replacement if bytes differ. The exporter preserves
the selected source name and never schedules the snapshot itself.

Restore with `scripts/restore.py` into a fresh `mango-restore-*` project. It refuses
existing target volumes, authenticates the ciphertext, verifies archive hashes,
and publishes no host ports. Verify users, repository refs/object IDs, tasks and
permissions before controlled promotion. A failed restore must never redirect
production traffic. Test restore periodically and measure actual RPO/RTO; neither
is promised by these templates.

## Reproducible bounded load probe

```text
python scripts/load_probe.py --server http://localhost:8088 --requests 100 --concurrency 5 --output .runtime/load-probe.json
```

The probe permits at most 1,000 requests and concurrency 20. It measures GET
`/healthz` latency/status/throughput only, not Git operations, database scheduling,
AI providers or CI. A local run on 2026-12-01 returned 100/100 HTTP200, p50 34.13ms,
p95 44.73ms and 136.67 requests/s. These numbers depend on this machine and sample;
repeat on deployment hardware. They cannot support comparison to Origin's Git
benchmark. Sustained push/clone/PR load needs a dedicated disposable deployment,
representative repositories, realistic concurrency and failure injection before
publishing capacity claims.

## Trusted CI runtimes

See `deploy/ci/README.md`. Build/configure all three runtimes with `scripts/build_ci_images.py --configure`. Python, Node and Go use explicitly
configured immutable images built before job execution. Jobs have no network and
cannot install dependencies from public registries. Bake approved dependencies
into a reviewed image or vendor them into the repository. Dependencies requiring
network access fail rather than silently relaxing isolation.
