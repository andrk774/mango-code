# Reviewed local backports

These are source fixes, not upstream fixed releases. Base versions remain in
`*.cdx.json` inside final images, so new advisories still appear in Trivy.
The gate accepts only the named advisory, exact base version, exact patch
SHA-256 and an attestation matching the final binary and patch. Other HIGH and
CRITICAL findings block; these backports require review by 2027-01-31.

## Gitea / blakesmith/ar

Base: `v0.0.0-20190502131153-809d4375e1fb`, MIT, Blake Smith.
[GHSA-8r27-mm5g-38ww](https://github.com/advisories/GHSA-8r27-mm5g-38ww)
has no patched upstream release at the time of this change. The patch rejects
negative and malformed member sizes before assigning the reader byte count.
Tests cover rejection, safe subsequent Read, and a valid archive round trip.

Gitea 28.4.0 is rebuilt from a checksum-pinned source archive using Go 1.27.5.
Frontend assets come from the same checksum-pinned official Gitea image.
SQLite support remains enabled; Mango uses PostgreSQL. Go chi and x/crypto
dependencies are updated. The Gitea version suffix identifies the local build.

## Caddy / go-jose v3 (historical, superseded by r5)

Base: v3.0.5, Apache-2.0, go-jose contributors. RSA bounds are adapted from
[upstream commit a0111f8](https://github.com/go-jose/go-jose/commit/a0111f82742fa92bceec9ede40845e73319e6230)
for [CVE-2026-116587](https://github.com/advisories/GHSA-mgcc-cww5-fp2q).
The v3 API remains intact: modulus size is bounded and prime sizes/products
are validated before calling the expensive RSA validator. This is not a full
v4 migration or a claim that every v4 change has been backported.

The upstream v3 test suite plus malformed RSA input and valid 2048-bit key
round-trip tests run during the build. Default maximum RSA modulus: 4096 bits.
This patch did not cover CVE-2026-116585 and CVE-2026-116586. The 2026-12-24
r5 build moved to upstream go-jose v4.1.9, checks the module list and no longer
uses this v3 patch, its inventory or its acceptance rule.

## Python component-name false positive

pip 26.3 vendors `pkg_resources` with a setuptools 70.3.0 SBOM identity, but
does not contain setuptools' vulnerable `PackageIndex`. The gate runs a
network-disabled, read-only probe against the same image ID as the report.
It verifies absent setuptools import and absent `package_index.py`, including
bundled wheels, plus the expected vendored component. Only CVE-2025-47273 for
exactly that component is classified as a false positive, until 2026-12-16.
Probe failure, other versions or other HIGH advisories fail closed. Raw findings
and probe results remain in reports.

No `--ignore-unfixed`, wildcard CVE exemptions or deletion of SBOM metadata is used.

## 2027-01-02 review

The Go proxy still lists ar at the base revision above. The npm registry
still lists promzard 4.0.0. Reapplied the exact archive patch with zero fuzz
and ran the upstream and Mango tests with Go 1.27.5 (8 passed). Reapplied
the checked promzard patch to 4.0.0 and ran both template tests on Node 24.
Both SHA-256 values match the proof fields from the January 2 scan in
[run 53284858415](https://github.com/andrk774/mango-code/actions/runs/53284858415).
The deadline covers these two HIGH records through January 31 inclusive.
A severity escalation to CRITICAL, missing proof or unrelated advisory blocks
the build. Before renewal recheck the upstream versions, review the patches,
rerun the tests and compare fresh reports for the rebuilt images.
