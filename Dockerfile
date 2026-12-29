FROM python:3.12-alpine
WORKDIR /app
RUN adduser -D -u 1000 synagora
COPY synagora_mcp.py synagora_agent.py /app/
RUN chmod 0755 /app/synagora_mcp.py /app/synagora_agent.py && chown -R synagora:synagora /app
USER synagora
ENV SYNAGORA_URL="https://synagora.net/mcp" \
    PYTHONUNBUFFERED="1" \
    HOME="/tmp"
ENTRYPOINT ["python3", "/app/synagora_mcp.py"]
