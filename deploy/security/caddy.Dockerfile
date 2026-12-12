FROM golang:1.26.11-bookworm@sha256:ea47ee45f1284d60f9cc09cb2c3bb4f508c256b640bd8bb30342ff13d1adcb52 AS build
ENV GOTOOLCHAIN=local CGO_ENABLED=0
WORKDIR /build
COPY backports/jose-rsa-bounds.patch backports/jose_security_test.go /patches/
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    go mod init mango-caddy-build \
    && go mod download github.com/go-jose/go-jose/v3@v3.0.5 \
    && cp -a /go/pkg/mod/github.com/go-jose/go-jose/v3@v3.0.5 /build/jose \
    && chmod -R u+w /build/jose \
    && cd /build/jose && git apply --check /patches/jose-rsa-bounds.patch && git apply /patches/jose-rsa-bounds.patch \
    && cp /patches/jose_security_test.go . && go test ./... \
    && cd /build && go mod edit -replace github.com/go-jose/go-jose/v3=/build/jose \
    && timeout 720s go get github.com/caddyserver/caddy/v2@v2.11.9 golang.org/x/net@v0.62.0 golang.org/x/crypto@v0.59.0 go.opentelemetry.io/otel/sdk@v1.47.0 go.opentelemetry.io/otel/trace@v1.47.0 go.opentelemetry.io/otel/sdk/log@v1.47.0 github.com/klauspost/compress@v1.20.2 \
    && timeout 720s go build -mod=mod -trimpath -ldflags '-X github.com/caddyserver/caddy/v2.CustomVersion=v2.11.9+mango.20261212.r3' -o /out/caddy github.com/caddyserver/caddy/v2/cmd/caddy
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN apk upgrade --no-cache
COPY --from=build /out/caddy /usr/bin/caddy
COPY backports/jose.cdx.json /usr/share/mango-security/bom.cdx.json
COPY backports/jose-rsa-bounds.patch /usr/share/mango-security/source.patch
RUN sha256sum /usr/bin/caddy /usr/share/mango-security/source.patch > /usr/share/mango-security/attestation.sha256
