FROM python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-lock.txt ./
RUN pip install --no-cache-dir -r requirements-lock.txt && useradd --uid 10001 --create-home mango
COPY mango ./mango
USER 10001:10001
EXPOSE 8010
CMD ["uvicorn", "mango.main:app", "--host", "0.0.0.0", "--port", "8010"]
