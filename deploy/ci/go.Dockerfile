FROM golang:1.26.12-alpine3.24@sha256:331a6c8bb44067c328e5bf9b1dece056b1583432ece8f14fd160166c12fc98ef AS go
FROM python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
COPY backend/build-requirements-lock.txt /tmp/build-requirements-lock.txt
RUN apk upgrade --no-cache && pip install --no-cache-dir --require-hashes -r /tmp/build-requirements-lock.txt
# Build-only tools include a vendored setuptools copy. Leave no installer
# or bootstrap wheel in these network-isolated runtime images.
RUN python -m pip uninstall -y pip \
    && python -c "import importlib.util, shutil; p=importlib.util.find_spec('ensurepip'); p and shutil.rmtree(next(iter(p.submodule_search_locations))); assert importlib.util.find_spec('pip') is None"
COPY --from=go /usr/local/go /usr/local/go
ENV PATH=/usr/local/go/bin:$PATH HOME=/tmp GOCACHE=/work/.go-cache GOPATH=/work/.go GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0 GOTMPDIR=/work
