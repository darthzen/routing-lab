# routing-lab: OpenRouter routing demo (stdlib Python proxy + one static page)
FROM registry.suse.com/bci/python:3.13
WORKDIR /app
COPY app/ /app/
RUN useradd -u 10001 -M -s /sbin/nologin lab 2>/dev/null || true
USER 10001
ENV PYTHONUNBUFFERED=1 ROUTING_LAB_PORT=8080
EXPOSE 8080
CMD ["python3", "/app/server.py"]
