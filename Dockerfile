FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000 DB_PATH=/data/krikbuzz/score.db
COPY requirements.txt .
ARG WITH_REDIS=0
RUN pip install --no-cache-dir -r requirements.txt && \
    if [ "$WITH_REDIS" = "1" ]; then pip install --no-cache-dir "redis>=5,<7"; fi && \
    useradd --uid 10001 --create-home cricket && mkdir /data && chown cricket:cricket /data
COPY *.py ./
COPY static static
ENTRYPOINT ["python","container_start.py"]
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=12s --retries=3 CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/api/health',timeout=3)"
CMD ["python","server.py"]
