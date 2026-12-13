FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/rxlee123/agent-ci-mcp-server"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home mcp
USER mcp
ENTRYPOINT ["agent-ci-mcp"]
