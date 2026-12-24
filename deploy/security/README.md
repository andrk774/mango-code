# Local security rebuilds

These Dockerfiles retain PostgreSQL 17.12, Gitea 28.4.0 and Caddy 2.11.9 while
applying Alpine updates. PostgreSQL's gosu is rebuilt with the pinned Go toolchain
and explicit dependency versions. Caddy is rebuilt with patched networking,
cryptography and telemetry dependencies; its custom version is visible in the CLI.
Gitea is rebuilt with Go 1.27.5 and a checked archive-reader fix; Caddy uses
the upstream JOSE v4 library. See [backport provenance and limits](backports/README.md).

The 2026-12-12 r3 Gitea/Caddy candidates also pin `github.com/klauspost/compress`
to 1.20.2 for CVE-2026-116591. The earlier r2 images were blocked by the current
Trivy database. This source update is not a claim that deployed containers have
been replaced; the ordinary HIGH/CRITICAL gate remains enabled.

`docker compose -f compose.yml -f compose.development.yml build` prepares these
images and the API. Back up the existing data, drain workers and review image IDs
before recreating services. A build alone does not replace a running container.
OS repositories change over time; these builds are not claimed to be bit-identical
across dates. Record final identities and scan the actual deployed images.

CI produces full Trivy reports and blocks unresolved HIGH/CRITICAL issues.
The gate checks the archive and promzard fixes against exact hashes and a
review deadline of 2027-01-01. The old Python exception expired on 2026-12-16.

### 2026-12-24

The gosu and Caddy builders use Go 1.26.12. Gitea uses Go 1.27.5 and
x/net 0.64.0. Use the Compose tags for the current build (Caddy r5,
other services r4). The r5 Caddy binary uses smallstep certificates 0.31.0,
go.step.sm/crypto 0.95.0, x/net 0.65.0 and go-jose v4.1.9. The build checks
the actual binary for v4 and rejects the obsolete v3 dependency. The old
Caddy backport proof is no longer accepted.
