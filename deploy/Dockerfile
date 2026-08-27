# Web service image for Render (and local `docker compose up app`).
# Serves app/main.py via uvicorn. See deploy/Dockerfile.lambda for the
# separate AWS Lambda container image.
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV DB_PATH=/app/data/off_products.duckdb
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
