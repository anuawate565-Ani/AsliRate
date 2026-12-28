FROM python:3.13-slim

WORKDIR /app

# Unicode font for ₹ glyph rendering inside PDF exports (F03)
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*

COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

COPY asli_rate/ ./asli_rate/
COPY api/ ./api/
COPY ui/ ./ui/
COPY fixtures/ ./fixtures/
COPY .streamlit/ ./.streamlit/

ENV ASLIRATE_OFFLINE=1 \
    ASLIRATE_ENV=prod \
    ASLIRATE_DB=/tmp/asli_rate_demo.db \
    ASLIRATE_PDF_FONT=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf \
    PYTHONUNBUFFERED=1

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health').read().strip() == b'ok'"

CMD ["python", "-m", "streamlit", "run", "ui/app.py", "--server.headless=true", "--server.address=0.0.0.0", "--server.port=8501"]
