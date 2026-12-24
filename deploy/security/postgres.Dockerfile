FROM golang:1.26.12-bookworm@sha256:d82c8c8dab5c865232fec0667bc1d1e7796800739ec1cac0c9ba88dd744adeb0 AS gosu
ENV GOTOOLCHAIN=local CGO_ENABLED=0
WORKDIR /build
RUN go mod init mango-gosu-build && go get github.com/tianon/gosu@1.19 github.com/moby/sys/user@v0.4.1 golang.org/x/sys@v0.44.0 && go build -trimpath -o /out/gosu github.com/tianon/gosu
FROM postgres:17.12-alpine@sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73
RUN apk upgrade --no-cache
COPY --from=gosu /out/gosu /usr/local/bin/gosu
