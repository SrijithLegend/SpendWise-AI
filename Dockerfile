# Live app image: serves the aliased snapshot + trained model; never needs the raw dataset.
# Works on Hugging Face Spaces (port 7860) and hosts that set $PORT. LLM key: set ANTHROPIC_API_KEY as a host secret.
FROM python:3.11-slim
RUN useradd -m -u 1000 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=app . .
USER app
ENV PORT=7860
CMD uvicorn src.api.app:create_app --factory --host 0.0.0.0 --port $PORT
