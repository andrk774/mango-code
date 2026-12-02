FROM golang:1.26.11-bookworm@sha256:ea47ee45f1284d60f9cc09cb2c3bb4f508c256b640bd8bb30342ff13d1adcb52 AS gosu
ENV GOTOOLCHAIN=local CGO_ENABLED=0
WORKDIR /build
RUN go mod init mango-gosu-build && go get github.com/tianon/gosu@1.19 github.com/moby/sys/user@v0.4.1 golang.org/x/sys@v0.44.0 && go build -trimpath -o /out/gosu github.com/tianon/gosu
FROM postgres:17.12-alpine@sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73
RUN apk upgrade --no-cache
COPY --from=gosu /out/gosu /usr/local/bin/gosu
