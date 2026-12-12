FROM docker.gitea.com/gitea:28.4.0@sha256:aa90e8f00b755b0d665214ab9c14447ea44d3190dbe6b6d0cb46cd9c4f55d309 AS assets
RUN mkdir /tmp/mango-assets && chown git /tmp/mango-assets \
    && su git -s /bin/sh -c 'gitea embedded extract --include-vendored --destination /tmp/mango-assets "**"'

FROM golang:1.27.4-alpine3.24@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS build
RUN apk add --no-cache make git patch gcc musl-dev
ENV GOTOOLCHAIN=local CGO_ENABLED=1
WORKDIR /src
ADD --checksum=sha256:bde39cf81d024884e5bc289bac0e5da2ddb021e21908b11041ec3276e37e5983 https://codeload.github.com/go-gitea/gitea/tar.gz/refs/tags/v28.4.0 /tmp/gitea.tar.gz
RUN tar -xzf /tmp/gitea.tar.gz --strip-components=1 -C /src
COPY --from=assets /tmp/mango-assets/ /src/
COPY backports/ar-negative-size.patch backports/ar_security_test.go /patches/
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    go mod download github.com/blakesmith/ar \
    && cp -a /go/pkg/mod/github.com/blakesmith/ar@v0.0.0-20190502131153-809d4375e1fb /src/mango-ar \
    && chmod -R u+w /src/mango-ar \
    && cd /src/mango-ar && patch --fuzz=0 -p1 < /patches/ar-negative-size.patch \
    && cp /patches/ar_security_test.go . && go mod init github.com/blakesmith/ar \
    && go test -vet=off ./... \
    && cd /src && go mod edit -replace github.com/blakesmith/ar=/src/mango-ar \
    && go get github.com/go-chi/chi/v5@v5.4.0 golang.org/x/crypto@v0.59.0 github.com/klauspost/compress@v1.20.2 \
    && TAGS='bindata sqlite sqlite_unlock_notify' GITEA_VERSION=28.4.0+mango.20261212.r3 make backend

FROM docker.gitea.com/gitea:28.4.0@sha256:aa90e8f00b755b0d665214ab9c14447ea44d3190dbe6b6d0cb46cd9c4f55d309
RUN apk upgrade --no-cache
COPY --from=build /src/gitea /app/gitea/gitea
COPY backports/ar.cdx.json /usr/share/mango-security/bom.cdx.json
COPY backports/ar-negative-size.patch /usr/share/mango-security/source.patch
RUN sha256sum /app/gitea/gitea /usr/share/mango-security/source.patch > /usr/share/mango-security/attestation.sha256
