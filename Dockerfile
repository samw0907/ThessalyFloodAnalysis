FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libexpat1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY scripts/ ./scripts/
COPY config/pipeline_config.yaml ./config/pipeline_config.yaml
COPY pyproject.toml .
RUN pip install --no-cache-dir -e . --no-deps

CMD ["python", "scripts/run_analysis.py"]
