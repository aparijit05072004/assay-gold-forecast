FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-optional.txt ./
RUN pip install --no-cache-dir -r requirements.txt psycopg[binary] redis
COPY . .
EXPOSE 8000
HEALTHCHECK --interval=30s --start-period=300s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8000/healthz', timeout=5)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
