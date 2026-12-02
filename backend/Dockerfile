FROM python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DEFAULT_TIMEOUT=120
WORKDIR /app
COPY build-requirements-lock.txt ./
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --require-hashes -r build-requirements-lock.txt
COPY requirements-lock.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-lock.txt && useradd --uid 10001 --create-home mango
COPY mango ./mango
USER 10001:10001
EXPOSE 8010
CMD ["uvicorn", "mango.main:app", "--host", "0.0.0.0", "--port", "8010", "--no-proxy-headers"]
