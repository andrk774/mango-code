FROM golang:1.26.11-bookworm@sha256:ea47ee45f1284d60f9cc09cb2c3bb4f508c256b640bd8bb30342ff13d1adcb52 AS build
ENV GOTOOLCHAIN=local CGO_ENABLED=0
WORKDIR /build
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build go mod init mango-caddy-build && timeout 720s go get github.com/caddyserver/caddy/v2@v2.11.9 golang.org/x/net@v0.62.0 golang.org/x/crypto@v0.59.0 go.opentelemetry.io/otel/sdk@v1.47.0 go.opentelemetry.io/otel/trace@v1.47.0 go.opentelemetry.io/otel/sdk/log@v1.47.0 && timeout 720s go build -mod=mod -trimpath -ldflags '-X github.com/caddyserver/caddy/v2.CustomVersion=v2.11.9+mango.20261202' -o /out/caddy github.com/caddyserver/caddy/v2/cmd/caddy
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN apk upgrade --no-cache
COPY --from=build /out/caddy /usr/bin/caddy
