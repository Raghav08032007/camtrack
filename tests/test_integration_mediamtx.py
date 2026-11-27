"""Integration test against a live MediaMTX stream at rtsp://localhost:8554/test."""

import pytest

from edge_core import stream as edge_stream


@pytest.mark.integration
def test_mediamtx_live_stream():
    url = "rtsp://localhost:8554/test"
    res = edge_stream.test_connection(url, timeout_seconds=8.0)
    assert res.success is True, f"Expected MediaMTX stream at {url} to succeed, got: {res}"
    assert res.width and res.height

    frame, snap_res = edge_stream.grab_snapshot(url, timeout_seconds=8.0)
    assert snap_res.success is True
    assert frame is not None
    jpeg = edge_stream.encode_jpeg(frame)
    assert jpeg[:2] == b"\xff\xd8"
