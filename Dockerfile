FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATE_DIR=/var/data \
    TRUST_PROXY=true \
    PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Log, cache jawaban, dan embedding ditulis ke sini. Pasang volume/disk persisten di path ini.
# (Instruksi VOLUME dihapus agar kompatibel dengan Railway Volumes.)
RUN mkdir -p /var/data

EXPOSE 8000
# Satu worker: log & antrean reviewer disimpan di memori + file JSON, jadi tidak boleh dibagi ke banyak proses.
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
