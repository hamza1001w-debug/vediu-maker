FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-core ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY services/agents/requirements.txt /app/services/agents/requirements.txt
RUN pip install --no-cache-dir -r services/agents/requirements.txt
COPY services/agents /app/services/agents
ENV AGENT_HOST=0.0.0.0
CMD ["python", "services/agents/server.py"]
