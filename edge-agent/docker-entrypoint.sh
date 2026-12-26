#!/bin/sh
# Keeps config (API key, queue) in /data so container restarts stay paired.
set -e
CFG=/data/config.yaml
if [ ! -f "$CFG" ]; then
  cat > "$CFG" <<YAML
agent_name: "Shop Edge Box"
detector:
  type: onnx
  onnx_model_path: /app/edge-agent/models/yolox_nano.onnx
  confidence_threshold: 0.45
  threads: 2
queue_db_path: /data/edge_queue.db
YAML
fi
exec python /app/edge-agent/agent.py --config "$CFG" "$@"
