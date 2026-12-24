FROM python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DEFAULT_TIMEOUT=120
WORKDIR /app
COPY build-requirements-lock.txt ./
RUN apk upgrade --no-cache
RUN pip install --no-cache-dir --require-hashes -r build-requirements-lock.txt
COPY requirements-lock.txt ./
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements-lock.txt && adduser -D -u 10001 mango
# Build-only tools include a vendored setuptools copy. Leave no installer
# or bootstrap wheel in these network-isolated runtime images.
RUN python -m pip uninstall -y pip \
    && python -c "import importlib.util, shutil; p=importlib.util.find_spec('ensurepip'); p and shutil.rmtree(next(iter(p.submodule_search_locations))); assert importlib.util.find_spec('pip') is None"
COPY mango ./mango
USER 10001:10001
EXPOSE 8010
CMD ["uvicorn", "mango.main:app", "--host", "0.0.0.0", "--port", "8010", "--no-proxy-headers"]
