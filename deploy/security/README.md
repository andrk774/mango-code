# Local security rebuilds

These Dockerfiles retain PostgreSQL 17.12, Gitea 28.4.0 and Caddy 2.11.9 while
applying Alpine updates. PostgreSQL's gosu is rebuilt with the pinned Go toolchain
and explicit dependency versions. Caddy is rebuilt with patched networking,
cryptography and telemetry dependencies; its custom version is visible in the CLI.
Gitea's application binary is unchanged.

`docker compose -f compose.yml -f compose.development.yml build` prepares these
images and the API. Back up the existing data, drain workers and review image IDs
before recreating services. A build alone does not replace a running container.
OS repositories change over time; these builds are not claimed to be bit-identical
across dates. Record final identities and scan the actual deployed images.

CI produces full Trivy reports and fails on CRITICAL. Known HIGH/MEDIUM findings
remain; this gate is not a declaration that all vulnerabilities are fixed. See
[the acceptance report](../../docs/FIXES_2026-12-02.md) for the actual findings,
failed checks, corrected runtime retention and successful targeted rerun.
