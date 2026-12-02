FROM golang:1.26.11-alpine3.24@sha256:ecb67f987aa1a57794c91d19ade7ae0209f2f0f5496aaef9e6ae85ddf92d02ab AS go
FROM python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
COPY backend/build-requirements-lock.txt /tmp/build-requirements-lock.txt
RUN apk upgrade --no-cache && pip install --no-cache-dir --require-hashes -r /tmp/build-requirements-lock.txt
COPY --from=go /usr/local/go /usr/local/go
ENV PATH=/usr/local/go/bin:$PATH HOME=/tmp GOCACHE=/work/.go-cache GOPATH=/work/.go GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0 GOTMPDIR=/work
