# Trusted CI images

The Python, Node and Go Dockerfiles include a Python bootstrap used to stream the source
into the sandbox without host mounts. Base images are pinned by version and
registry digest. Upstream release references: [Node24.23.0](https://nodejs.org/en/blog/release/v24.23.0)
and [Go releases](https://go.dev/dl/). Review security updates and rebuild deliberately.

```powershell
.venv\Scripts\python.exe scripts/build_ci_images.py --configure
```

The helper builds all three images, then atomically writes only their immutable IDs
to the existing .env. It does not modify provider credentials or send model requests.
Use the corresponding .venv/bin/python on Linux. Restart the idle worker afterwards.
For multiple machines publish images through your controlled registry and configure
its `repository@sha256:digest` on every worker. Mutable tags and unknown runtime
names are refused. Users select only `python`, `node` or `go`; they cannot choose an
image. Missing images fail the job. `SANDBOX_IMAGE` is required for Python, and also
requires a digest; there is no fallback to the old unpatched upstream image.
Builds may access the network; job containers never do. Python 3.12.16/Alpine 3.24 includes
OS security updates and a hash-locked pip 26.3 installer; Node includes npm 12.2.3
with tar 8.0.5, minimatch 11.0.10 and glob 15.0.0. A tested Node-stream adapter
keeps npm compatible with tar 8. Build-time tests cover stream round trips,
content callbacks and traversal rejection; sandbox tests cover offline npm
pack/install/test. Archive validation is delegated to the patched tar library.
OS repositories can change between builds, so byte-for-byte reproducibility of these
security rebuilds is not claimed. Record final image IDs and package inventories.

Job defaults: nonroot 65534, no capabilities, no-new-privileges, no network, no host
mounts/socket/credentials, read-only root, 1 CPU, 64 processes, 128 file descriptors,
120-second execution timeout and 64KiB returned log. Python/Node have 256MiB RAM and
64MiB work tmpfs; Go has 768MiB RAM and 256MiB work tmpfs. Go work tmpfs permits
execution for compiled tests; Python/Node work and all /tmp mounts use noexec.
Go uses CGO_ENABLED=0, local toolchain, no module proxy/checksum network and an
ephemeral work cache. Node npm operates offline. No dependency download occurs at
job execution. Vendor source dependencies or bake approved tools/packages into a
reviewed image; the Docker build layer cache is reusable, mutable job caches are
not shared between users or repositories. Complex native projects may need another
operator-reviewed image and larger limits; arbitrary custom images are not exposed.

A job may place up to 8 directly contained regular files in `/work/.mango-artifacts`.
Each must be at most 16KiB and their combined size at most 32KiB. Use ASCII filenames
of letters/digits/dot/underscore/hyphen, starting with a letter/digit. Symlinks,
directories and oversized files are skipped. Artifacts are base64 in the task
result and inherit task access/retention controls. Treat them as untrusted downloads,
never render HTML inline or execute them. They are small reports, not build binaries.
Docker's exit status determines CI success, independently of artifact metadata.

```powershell
$env:PYTHONPATH='backend'
$env:RUN_DOCKER_TESTS='1'
.venv\Scripts\python.exe -m unittest discover -s backend/tests -p test_ci_artifacts.py -v
```

The runtime test needs both image variables above. Real local builds and Python,
Node and Go execution passed on 2026-12-01. These checks do not validate arbitrary
third-party project dependency graphs or prove protection against kernel exploits;
keep untrusted workers on dedicated hosts separate from application credentials.

## 2026-12-24 runtime refresh

Go uses 1.26.12. The Python installer and ensurepip are build-only. Bundle any
Python dependencies before submitting an offline job. The API also discards
its installer after installing its hashed requirements.

npm 12.2.3 ships promzard 4.0.0. The build verifies its source hash, separates
template code and parameter names using compileFunction, validates every name,
and tests template values and offline npm init. This change addresses
CVE-2026-127109 locally. The template itself must still be trusted.
The scanner retains the raw finding. The gate requires an exact path, version,
CVE, and SHA-256 of the patched JavaScript from the scanned image ID through
2027-01-01. All mismatches fail closed. Remove the local patch and its proof
when a fixed upstream version is available.

The r5 Node image verifies every installed copy of glob, minimatch, tar and
postcss-selector-parser in the npm tree. Updating top-level npm dependencies
alone can leave older copies in nested packages. Update the exact versions
in npm-refresh.cjs and rerun the offline CLI and workbench checks together.
