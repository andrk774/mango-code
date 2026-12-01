# Trusted CI images

The Node and Go Dockerfiles include a Python bootstrap used to stream the source
into the sandbox without host mounts. Base images are pinned by version and
registry digest. Upstream release references: [Node24.23.0](https://nodejs.org/en/blog/release/v24.23.0)
and [Go releases](https://go.dev/dl/). Review security updates and rebuild deliberately.

```powershell
docker build -f deploy/ci/node.Dockerfile -t mango-code-ci-node:24.23.0 .
docker build -f deploy/ci/go.Dockerfile -t mango-code-ci-go:1.26.11 .
$env:MANGO_CI_NODE_IMAGE = docker image inspect mango-code-ci-node:24.23.0 --format '{{.Id}}'
$env:MANGO_CI_GO_IMAGE = docker image inspect mango-code-ci-go:1.26.11 --format '{{.Id}}'
```

Set those immutable IDs in the trusted worker environment, then restart the worker.
For multiple machines publish images through your controlled registry and configure
its `repository@sha256:digest` on every worker. Mutable tags and unknown runtime
names are refused. Users select only `python`, `node` or `go`; they cannot choose an
image. Missing images fail the job. `SANDBOX_IMAGE` overrides Python only and also
requires a digest. Builds may access the network; job containers never do.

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
