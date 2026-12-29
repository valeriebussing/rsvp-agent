FROM python:3.12-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY . .
RUN uv sync --no-dev
RUN useradd --create-home app && mkdir -p data && chown app data
USER app
EXPOSE 8000
CMD [".venv/bin/rsvp-agent"]
