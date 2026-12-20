"""Service flow correctness, tenant isolation, evidence freshness and real-video inference."""
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import cv2
import pytest
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "edge-agent"))
from service_flow import ServiceFlowAnalyzer
from detector import OnnxDetector
from tracker import ByteTracker


def rect(a, b):
    return [{"x": a, "y": 0}, {"x": b, "y": 0}, {"x": b, "y": 1}, {"x": a, "y": 1}]


def layout():
    return [{"id": i+1, "type": kind, "name": kind, "polygon_json": rect(a,b)} for i,(kind,a,b) in enumerate([
        ("queue",0,.3),("service",.3,.6),("exit",.6,.8),("counter",.8,1)])]


def person(tid,x):
    return {"label":"person","track_id":tid,"centroid":(x,.5),"confidence":.85}


def test_journey_proxy_and_occlusion():
    a=ServiceFlowAnalyzer(); zones=layout()
    first=a.analyze(None,[],[person(1,.1),person(2,.2),person(3,.15)],zones,{"now":100})
    assert first[0]["meta"]["queue_depth"]==3
    a.analyze(None,[],[person(1,.4),person(2,.2)],zones,{"now":103})
    result=a.analyze(None,[],[person(1,.7),person(2,.7)],zones,{"now":106})
    outcomes={e["meta"]["outcome"]:e["meta"] for e in result if e["event_type"]=="service_journey"}
    assert set(outcomes)=={"service_zone_then_exit","exit_before_service_zone","unresolved"}
    assert outcomes["service_zone_then_exit"]["queue_wait_seconds"]==3
    assert not any(e["event_type"]=="service_journey" for e in a.analyze(None,[],[person(1,.7)],zones,{"now":107}))


def register(client,email):
    data=client.post("/api/auth/register",json={"organization_name":email,"name":"Owner","email":email,"password":"password123"}).get_json()
    return {"Authorization":f"Bearer {data['access_token']}"}


def test_live_rule_flow_permissions_retries_and_stale_data(client):
    h=register(client,"service@example.com"); other=register(client,"other@example.com")
    cam=client.post("/api/cameras",headers=h,json={"name":"Dining","rtsp_url":"rtsp://127.0.0.1:8554/test"}).get_json()["id"]
    zones=[]
    for z in layout():
        r=client.post(f"/api/cameras/{cam}/zones",headers=h,json=z)
        assert r.status_code==201,r.get_json()
        zones.append(r.get_json()["id"])
    rule={"camera_id":cam,"requirement":"Customers waiting too long","metric":"longest_wait_seconds","threshold":30,"cooldown_seconds":120}
    assert client.post("/api/operational/rules",json=rule).status_code==401
    assert client.post("/api/operational/rules",headers=other,json=rule).status_code==404
    rule_id=client.post("/api/operational/rules",headers=h,json=rule).get_json()["id"]
    assert client.delete(f"/api/operational/rules/{rule_id}",headers=other).status_code==404
    assert client.get(f"/api/operational/summary?camera_id={cam}",headers=other).status_code==404
    assert client.get(f"/api/operational/summary?camera_id={cam}",headers=h).get_json()["latest"] is None
    edge={"X-API-Key":client.post("/api/edge-agents",headers=h,json={"name":"Edge"}).get_json()["api_key"]}
    def payload(kind="service_observation",**meta):
        return {"camera_id":cam,"type":kind,"source_uid":str(uuid4()),"occurred_at":datetime.now(timezone.utc).isoformat(),"meta_json":{"source":"edge_onnx","schema":"service_flow_v1","zone_id":zones[0],**meta}}
    sample=payload(queue_depth=4,longest_wait_seconds=45,counter_zone_people=0)
    invalid={**sample,"meta_json":{**sample["meta_json"],"source":"mock"}}
    assert client.post("/api/edge/events",headers=edge,json=invalid).status_code==400
    initial=client.post("/api/edge/events",headers=edge,json=sample)
    assert initial.status_code==201,initial.get_json()
    assert initial.get_json()["alerts_created"]==1
    assert client.post("/api/edge/events",headers=edge,json=sample).get_json()["duplicate"]
    second=payload(queue_depth=5,longest_wait_seconds=55,counter_zone_people=0)
    assert client.post("/api/edge/events",headers=edge,json=second).get_json()["alerts_created"]==0
    old=payload(queue_depth=10,longest_wait_seconds=300,counter_zone_people=0)
    old["occurred_at"]=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat()
    assert client.post("/api/edge/events",headers=edge,json=old).get_json()["alerts_created"]==0
    for outcome in ("service_zone_then_exit","exit_before_service_zone","unresolved"):
        assert client.post("/api/edge/events",headers=edge,json=payload("service_journey",outcome=outcome,queue_wait_seconds=18 if outcome=="service_zone_then_exit" else None,observed_duration_seconds=25)).status_code==201
    result=client.get(f"/api/operational/summary?camera_id={cam}",headers=h).get_json()
    assert result["latest"]["queue_depth"]==5
    assert result["observation_samples"]==3
    assert result["potential_missed_service_pct"]==50
    assert result["unresolved_journeys"]==1
    assert result["orders_delivered"] is None and result["customer_churn_rate"] is None
    assert len(result["alerts"])==1


def test_real_sample_onnx_to_service_telemetry():
    # Video replay verifies actual model execution, not restaurant KPI ground truth.
    if not (ROOT/"samples/test.mp4").exists():
        pytest.skip("Local sample footage not supplied")
    cap=cv2.VideoCapture(str(ROOT/"samples/test.mp4")); model=OnnxDetector(str(ROOT/"edge-agent/models/yolox_nano.onnx"),model_variant="nano")
    tracker=ByteTracker(); analyzer=ServiceFlowAnalyzer(); frames=0; observations=0
    while frames<25:
        ok,frame=cap.read()
        if not ok: break
        tracks=tracker.update(model.detect(frame))
        events=analyzer.analyze(frame,[],tracks,layout(),{"now":100+frames/5})
        observations += sum(e["event_type"]=="service_observation" for e in events)
        frames+=1
    cap.release()
    assert frames>0 and observations>=1
    print(f"Decoded {frames} actual video frames; emitted {observations} service observation(s)")


def test_raw_yolox_grid_decode_and_nms():
    # Two overlapping predictions for one person should become one correctly scaled box.
    from unittest.mock import MagicMock
    d=OnnxDetector.__new__(OnnxDetector)
    d.input_size=(416,416); d.is_yolox=True; d.conf_threshold=.45; d.input_name="images"
    d.session=MagicMock(); raw=np.zeros((1,3549,85),dtype=np.float32)
    for idx,dx in [(20*52+20,0.0),(20*52+21,-1.0)]:
        raw[0,idx,:6]=[dx,0,np.log(10),np.log(20),.9,.9]
    d.session.run.return_value=[raw]
    det=d.detect(np.zeros((360,640,3),dtype=np.uint8))
    assert len(det)==1 and det[0]["label"]=="person"
    assert .28<det[0]["bbox"][0]<.30 and .47<det[0]["bbox"][2]<.49


def test_order_import_site_scoped_and_idempotent(client):
    h=register(client,"orders@example.com"); other=register(client,"orders-other@example.com")
    cam=client.post("/api/cameras",headers=h,json={"name":"Counter","rtsp_url":"rtsp://127.0.0.1:8554/test"}).get_json()
    site=cam["site_id"]; now=datetime.now(timezone.utc)-timedelta(minutes=1)
    content="order_id,accepted_at,delivered_at\nA001,"+(now-timedelta(seconds=240)).isoformat()+","+now.isoformat()+"\n"
    body={"site_id":site,"csv_text":content}
    assert client.post("/api/operational/orders/import",headers=other,json=body).status_code==404
    for _ in range(2):
        assert client.post("/api/operational/orders/import",headers=h,json=body).status_code==201
    r=client.get(f"/api/operational/summary?camera_id={cam['id']}",headers=h).get_json()
    assert r["orders_delivered"]==1 and r["order_delivery_seconds"]==240 and r["customer_churn_rate"] is None
    assert r["order_source"]=="owner_uploaded_pos_kds_csv"
    invalid={"site_id":site,"csv_text":"order_id,accepted_at,delivered_at\nA02,2026-01-01T10:00:00,2026-01-01T10:01:00"}
    assert client.post("/api/operational/orders/import",headers=h,json=invalid).status_code==400


def test_edge_worker_replay_to_backend(client, tmp_path):
    """Exercise actual worker/capture, ONNX, local retry queue, API and dashboard together."""
    import time
    from agent import CameraWorker
    from queue_db import EventRetryQueue
    path=ROOT/"samples/test.mp4"
    if not path.exists():
        pytest.skip("Local sample footage not supplied")
    h=register(client,"replay@example.com")
    cam=client.post("/api/cameras",headers=h,json={"name":"Local replay","rtsp_url":"rtsp://127.0.0.1:8554/test"}).get_json()
    zones=[]
    for z in layout():
        r=client.post(f"/api/cameras/{cam['id']}/zones",headers=h,json=z)
        assert r.status_code==201
        zones.append(r.get_json())
    key=client.post("/api/edge-agents",headers=h,json={"name":"Replay Edge"}).get_json()["api_key"]
    queue=EventRetryQueue(str(tmp_path/"edge-replay.db"))
    model=OnnxDetector(str(ROOT/"edge-agent/models/yolox_nano.onnx"))
    worker=CameraWorker({"id":cam["id"],"rtsp_url":str(path),"zones":zones},model,queue,sample_fps=5)
    worker.start()
    sample=None
    try:
        deadline=time.monotonic()+8
        while time.monotonic()<deadline and sample is None:
            sample=next((p for _,p,_,_ in queue.peek_all() if p["type"]=="service_observation"),None)
            time.sleep(.1)
    finally:
        worker._stop_event.set()
        worker.join(timeout=6)
    assert sample is not None
    assert client.post("/api/edge/events",headers={"X-API-Key":key},json=sample).status_code==201
    result=client.get(f"/api/operational/summary?camera_id={cam['id']}",headers=h).get_json()
    assert result["status"]=="receiving_observations"
    assert result["observation_samples"]==1
