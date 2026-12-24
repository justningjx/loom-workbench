FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    LOOM_DATA_DIR=/data \
    PORT=8123

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./
COPY core ./core
COPY web ./web
COPY seed ./seed

RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8123

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8123/api/health')" || exit 1

CMD ["sh", "-c", "python -m uvicorn app:app --host 0.0.0.0 --port ${PORT}"]
