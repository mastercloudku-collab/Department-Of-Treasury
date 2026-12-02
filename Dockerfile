FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 PORT=5000 BUKU_ENV=production BUKU_DATABASE=/data/buku.sqlite3
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 buku \
    && mkdir -p /data && chown buku:buku /data
COPY --chown=buku:buku *.py ./
COPY --chown=buku:buku templates ./templates
COPY --chown=buku:buku static ./static
USER buku
EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','5000')+'/healthz',timeout=4)" || exit 1
CMD ["python", "app.py"]
