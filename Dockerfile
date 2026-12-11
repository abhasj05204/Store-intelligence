FROM python:3.12-slim

WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
RUN python -m pip install --no-cache-dir uv==0.10.0
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache
COPY services/api/ ./services/api/
COPY services/__init__.py ./services/__init__.py
COPY packages/contracts/ ./packages/contracts/
COPY packages/__init__.py ./packages/__init__.py
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "services.api.src.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
