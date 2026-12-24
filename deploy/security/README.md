# Local security rebuilds

These Dockerfiles retain PostgreSQL 17.12, Gitea 28.4.0 and Caddy 2.11.9 while
applying Alpine updates. PostgreSQL's gosu is rebuilt with the pinned Go toolchain
and explicit dependency versions. Caddy is rebuilt with patched networking,
cryptography and telemetry dependencies; its custom version is visible in the CLI.
Gitea is rebuilt with Go 1.27.4 and a checked archive-reader fix; Caddy includes
a checked RSA parsing fix. See [backport provenance and limits](backports/README.md).

The 2026-12-12 r3 Gitea/Caddy candidates also pin `github.com/klauspost/compress`
to 1.20.2 for CVE-2026-116591. The earlier r2 images were blocked by the current
Trivy database. This source update is not a claim that deployed containers have
been replaced; the ordinary HIGH/CRITICAL gate remains enabled.

`docker compose -f compose.yml -f compose.development.yml build` prepares these
images and the API. Back up the existing data, drain workers and review image IDs
before recreating services. A build alone does not replace a running container.
OS repositories change over time; these builds are not claimed to be bit-identical
across dates. Record final identities and scan the actual deployed images.

CI produces full Trivy reports and blocks unresolved HIGH/CRITICAL. Exact local
backports and one probed component-name false positive are recorded separately
with review deadlines. MEDIUM findings remain; this gate is not a declaration
that all vulnerabilities are fixed. See
[the acceptance report](../../docs/FIXES_2026-12-02.md) for the actual findings,
failed checks, corrected runtime retention and successful targeted rerun.

### 2026-12-24 r4

The gosu and Caddy builders use Go 1.26.12. Gitea uses 1.27.5. Caddy and
Gitea select x/net 0.64.0. The existing archive and JOSE backport proofs
remain required. Rebuild using the r4 tags before deployment.
