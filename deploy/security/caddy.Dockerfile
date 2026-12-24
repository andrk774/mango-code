FROM golang:1.26.12-bookworm@sha256:d82c8c8dab5c865232fec0667bc1d1e7796800739ec1cac0c9ba88dd744adeb0 AS build
ENV GOTOOLCHAIN=local CGO_ENABLED=0
WORKDIR /build
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    go mod init mango-caddy-build \
    && timeout 720s go get github.com/caddyserver/caddy/v2@v2.11.9 github.com/smallstep/certificates@v0.31.0 go.step.sm/crypto@v0.95.0 github.com/go-jose/go-jose/v4@v4.1.9 golang.org/x/net@v0.65.0 golang.org/x/crypto@v0.61.0 go.opentelemetry.io/otel/sdk@v1.47.0 go.opentelemetry.io/otel/trace@v1.47.0 go.opentelemetry.io/otel/sdk/log@v1.47.0 github.com/klauspost/compress@v1.20.2 \
    && timeout 720s go build -mod=mod -trimpath -ldflags '-X github.com/caddyserver/caddy/v2.CustomVersion=v2.11.9+mango.20261224.r5' -o /out/caddy github.com/caddyserver/caddy/v2/cmd/caddy \
    && go version -m /out/caddy > /build/modules.txt \
    && grep -Eq 'dep[[:space:]]+github.com/go-jose/go-jose/v4[[:space:]]+v4\.1\.9[[:space:]]' /build/modules.txt \
    && ! grep -F 'github.com/go-jose/go-jose/v3' /build/modules.txt
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN apk upgrade --no-cache
COPY --from=build /out/caddy /usr/bin/caddy
