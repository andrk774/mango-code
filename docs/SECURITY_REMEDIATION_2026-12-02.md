# Security remediation ? 2026-12-02

## Result and scope

The local Mango Code installation now runs the scanned API, Gitea and Caddy images.
PostgreSQL was rescanned without changing its existing image. The worker uses
immutable IDs of the scanned Python, Node and Go sandbox images. Exact before/after
IDs and the encrypted backup path are in [deployment.json](checks/2026-12-02-remediation/deployment.json).
API, proxy and Gitea `/api/healthz` passed; the worker resumed with no expired leases.
The first deployment validation used an authenticated Gitea version endpoint and
rolled back on its expected HTTP 403. The final deployment uses the health endpoint.
No production repository data or model API calls were needed for these checks.
Backup restoration has not been verified in this remediation run.

This is **not a zero-vulnerability claim**. Raw HIGH findings remain visible:
two source backports and one component-name false positive repeated across four
Python-based images. All other HIGH/CRITICAL findings block the gate.

## Fresh image results

| Image | CRITICAL | Raw HIGH | MEDIUM | LOW | Verified backport | Proven false positive | Blocking HIGH/CRITICAL |
|---|---:|---:|---:|---:|---:|---:|---:|
| api | 0 | 1 | 1 | 1 | 0 | 1 | 0 |
| caddy | 0 | 1 | 2 | 0 | 1 | 0 | 0 |
| gitea | 0 | 1 | 0 | 0 | 1 | 0 | 0 |
| python | 0 | 1 | 1 | 1 | 0 | 1 | 0 |
| node | 0 | 1 | 19 | 1 | 0 | 1 | 0 |
| go | 0 | 1 | 1 | 1 | 0 | 1 | 0 |
| postgres | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Full reports and per-image gate proofs: [checks/2026-12-02-remediation](checks/2026-12-02-remediation).
Original audit evidence remains in [SECURITY_REVIEW_2026-12-02.md](SECURITY_REVIEW_2026-12-02.md).

## Changes

- API and CI runtimes use digest-pinned Python 3.12.16 / Alpine 3.24 bases; Node
  24.23.0 and Go 1.26.11 runtimes are pinned. API dependencies use locked binary wheels.
- npm archive/glob dependencies were upgraded. A tested transport adapter bridges
  npm's Node streams and tar 8.0.5 Web streams; archive validation remains in tar 8.
- Gitea 28.4.0 is rebuilt with Go 1.27.4, updated chi/x-crypto and a checked local
  fix for negative/malformed ar archive sizes (GHSA-8r27-mm5g-38ww).
- Caddy includes a bounded-RSA validation backport for go-jose v3
  (CVE-2026-116587), adapted from upstream. The original component versions stay
  in SBOMs so future advisories remain discoverable.
- The image gate binds Trivy results to immutable Docker IDs. Backports require
  the exact advisory, package, patch hash, binary location and matching binary/patch
  attestation. These are local build proofs, not an external package signature.
- pip's setuptools 70.3.0 identity is accepted only after a read-only, network-disabled
  probe proves the vulnerable PackageIndex code absent in that exact image.
  This narrow exception expires 2026-12-16; backports require review by 2027-01-01.

Patch provenance, tests and limitations: [backports/README.md](../deploy/security/backports/README.md).

## CI changes

Push, pull requests, manual runs and daily schedules run security checks. Python
lockfile auditing and full reachable Git-history Gitleaks scanning are independent
of application tests. The image gate covers all seven service/runtime images and
blocks HIGH as well as CRITICAL. Scanner/schema/identity errors fail closed. Image
scanning still runs when regression tests fail after a successful image build.
Raw JSON and decisions are uploaded even after failures. Actionlint 1.7.12 passed.

A green run means these defined gates passed on that commit and advisory database;
it does not mean all risks are absent. Branch protection and required-status-check
settings were not changed. Remote runs on commit `8840223c6f45e6d295618af16fc97a71c6de4b5c` passed:
[dependency/secret audit](https://github.com/andrk774/mango-code/actions/runs/46942696385)
and [full checks + seven image gates](https://github.com/andrk774/mango-code/actions/runs/46942703749).
The clean-runner build and tests reported **84 PASS, 2 SKIP, 0 FAIL**. All seven
remote gates passed with the same raw finding counts as the local scans. The
downloaded artifact matched GitHub SHA-256; see remote-ci.json, remote-tests.xml
and remote-image-gates.json. The Python audit covered 30 locked dependencies with
no findings. Full-history secret scanning passed with eight exact public Python
GPG fingerprint false positives documented in secrets-triage.json.

## Local validation

- Image policy regression tests: 5 PASS (unproved findings, wrong identity,
  invalid reports, expiry, changed patch, and extra unpatched binary all block).
- Real Docker sandbox and CI tests: 10 PASS, including offline npm pack/install/test.
- API container tests: 25 PASS, 51 SKIP; skipped integrations require the live fixture.
- Operator tests: 9 PASS, 1 SKIP.
- Gitea ar tests and the go-jose v3 suite plus added malformed-RSA/valid-key tests
  passed during image builds; Caddy configuration validation passed.
- Live PostgreSQL/Gitea integration and security regressions: **44 PASS**, one
  existing Starlette/httpx deprecation warning; see integration-tests.xml.

## Remaining work

MEDIUM/LOW findings listed above remain open, including two separate go-jose
MEDIUM advisories. Source backports must eventually be replaced by upstream fixed
releases, and npm's stream adapter requires continued compatibility testing.
This work does not replace external penetration testing, native IDE acceptance,
package signing, or validation of a publicly deployed HTTPS service.
