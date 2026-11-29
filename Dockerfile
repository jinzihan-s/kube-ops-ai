FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /opt/kube-ops

COPY requirements.txt .
RUN python -m pip install --no-cache-dir \
    --index-url https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple \
    --timeout 30 \
    --retries 2 \
    -r requirements.txt

COPY app/ ./app/

ARG APP_VERSION=development
ENV APP_VERSION=${APP_VERSION}

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).close()"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
