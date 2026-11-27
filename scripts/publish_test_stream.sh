#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SAMPLE_PATH="${SCRIPT_DIR}/../samples/test.mp4"
RTSP_TARGET="rtsp://localhost:8554/test"

if [[ ! -f "$SAMPLE_PATH" ]]; then
  echo "Missing samples/test.mp4. Place a 1-2 minute MP4 file at samples/test.mp4 first." >&2
  exit 1
fi

echo "Publishing ${SAMPLE_PATH} in a loop to ${RTSP_TARGET} ..."
if command -v ffmpeg >/dev/null 2>&1; then
  ffmpeg -re -stream_loop -1 -i "$SAMPLE_PATH" -c copy -f rtsp -rtsp_transport tcp "$RTSP_TARGET"
else
  echo "ffmpeg not found on host PATH; using Dockerized ffmpeg..."
  docker run --rm --network host -v "${SAMPLE_PATH}:/input/test.mp4:ro" jrottenberg/ffmpeg:6.1-alpine \
    -re -stream_loop -1 -i /input/test.mp4 -c copy -f rtsp -rtsp_transport tcp "$RTSP_TARGET"
fi
