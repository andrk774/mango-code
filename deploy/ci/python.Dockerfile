FROM python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
COPY backend/build-requirements-lock.txt /tmp/build-requirements-lock.txt
RUN apk upgrade --no-cache && pip install --no-cache-dir --require-hashes -r /tmp/build-requirements-lock.txt
