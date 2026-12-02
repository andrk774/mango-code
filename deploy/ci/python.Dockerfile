FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
COPY backend/build-requirements-lock.txt /tmp/build-requirements-lock.txt
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir --require-hashes -r /tmp/build-requirements-lock.txt
