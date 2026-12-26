# CamTrack edge agent. Build from the repository root:
#   docker build -f edge-agent/Dockerfile -t camtrack-agent .
# Run (Linux; host networking is needed for ONVIF discovery multicast and LAN scans):
#   docker run -d --name camtrack-agent --restart unless-stopped --network host \
#     -v camtrack-agent:/data camtrack-agent --pair ABC123 --server https://YOUR-CAMTRACK-SERVER
# After pairing the code is used up; restarts reuse /data/config.yaml.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 iproute2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY edge-agent/requirements.txt /app/edge-agent/requirements.txt
RUN pip install --no-cache-dir -r /app/edge-agent/requirements.txt

COPY edge_core /app/edge_core
COPY edge-agent/*.py /app/edge-agent/
COPY edge-agent/models/yolox_nano.onnx /app/edge-agent/models/yolox_nano.onnx
COPY edge-agent/docker-entrypoint.sh /app/docker-entrypoint.sh
RUN chmod +x /app/docker-entrypoint.sh && useradd -r -u 10001 camtrack && mkdir -p /data && chown camtrack /data

USER camtrack
VOLUME ["/data"]
ENTRYPOINT ["/app/docker-entrypoint.sh"]
