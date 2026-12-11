FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY megalodon/ ./megalodon/
COPY megalodon.toml .
RUN install -d -m 0750 -o 10001 -g 10001 /app/runtime

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "megalodon.api:app", "--host", "0.0.0.0", "--port", "8000"]
