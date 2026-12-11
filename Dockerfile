FROM python:3.12-slim

WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
RUN python -m pip install --no-cache-dir uv==0.10.0
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache
COPY app/ ./app/
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
