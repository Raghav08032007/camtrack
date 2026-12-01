"""Phase 32: End-to-End Owner Prompt Activity Tracking & Reporting Tests.

Verifies that given any business owner's prompt and real multi-frame video samples,
matching activities are detected, noted in the persistent activity log, counted with
labor headcount & efficiency, and reported to the business owner (EN / TA / HI).
"""

import numpy as np
import pytest
from cryptography.fernet import Fernet


def _make_sample_frames(n: int = 3, color=(40, 80, 120)):
    frames = []
    for _ in range(n):
        fr = np.full((240, 320, 3), color, dtype=np.uint8)
        frames.append(fr)
    return frames


class TestOwnerPromptActivityTracker:
    def setup_method(self):
        from edge_core.owner_prompt_tracker import OwnerPromptTracker
        OwnerPromptTracker.clear()

    def test_restaurant_unattended_table_and_chef_output_noted_and_reported(self):
        from edge_core.owner_prompt_tracker import OwnerPromptTracker

        frames = _make_sample_frames(4)
        dets = [
            [{"label": "person", "confidence": 0.92, "bbox": [0.20, 0.20, 0.35, 0.70]}],
            [{"label": "person", "confidence": 0.91, "bbox": [0.21, 0.20, 0.36, 0.70]}],
            [{"label": "person", "confidence": 0.90, "bbox": [0.22, 0.20, 0.37, 0.70]}],
            [{"label": "person", "confidence": 0.93, "bbox": [0.23, 0.20, 0.38, 0.70]}],
        ]

        res = OwnerPromptTracker.process_video_sample(
            vertical="restaurant",
            owner_prompt="Alert me if any customer table is waiting >5 min without a waiter and check chef dish output",
            frames=frames,
            detections_per_frame=dets,
            actions_observed=["table_unattended_6min", "chef_slow_dish_output"],
            labor_present=8,
            camera_name="Dining & Kitchen Cam 1",
            zone_name="Table 4 / Pass",
            language="en",
            use_gemini=False,
        )

        assert res["activity_noted"] is True
        assert res["note"] is not None
        assert res["note"]["reported_to_owner"] is True
        assert res["note"]["labor_present"] >= 1
        assert 0 <= res["team_efficiency_score"] <= 100
        tags = {t["tag"] for t in res["note"]["matched_triggers"]}
        assert "table_unattended" in tags
        assert "chef_output_check" in tags
        assert res["owner_report"]["notified_owner"] is True
        assert "Table 4 / Pass" in res["owner_report"]["whatsapp_message"]

        # Verify persisted in notes log
        notes = OwnerPromptTracker.list_notes("restaurant")
        assert len(notes) == 1
        assert notes[0]["note_id"] == res["note"]["note_id"]

    def test_all_five_verticals_note_and_report_to_owner(self):
        from edge_core.owner_prompt_tracker import OwnerPromptTracker

        scenarios = [
            ("retail", "Watch for shoplifting concealment and cashier queue", ["shoplifting_concealment", "queue_surge"], "concealment_alert"),
            ("restaurant", "Watch unattended tables and kitchen chef dish output", ["table_unattended"], "table_unattended"),
            ("industrial", "Check if any worker is missing hardhat PPE near forklift", ["hardhat_missing", "forklift_near"], "ppe_compliance_check"),
            ("services", "Alert on tailgating at secure door or patient fall", ["tailgating_detected"], "access_security_alert"),
            ("farming", "Alert if wild animal enters crop or sprayer lacks PPE", ["wild_animal_intrusion"], "farm_ops_alert"),
        ]

        frames = _make_sample_frames(3)
        dets = [[{"label": "person", "confidence": 0.9, "bbox": [0.2, 0.2, 0.4, 0.7]}] for _ in range(3)]

        for vertical, prompt, actions, expected_tag in scenarios:
            res = OwnerPromptTracker.process_video_sample(
                vertical=vertical,
                owner_prompt=prompt,
                frames=frames,
                detections_per_frame=dets,
                actions_observed=actions,
                labor_present=6,
                use_gemini=False,
            )
            assert res["activity_noted"] is True, f"{vertical} did not note activity"
            tags = {t["tag"] for t in res["note"]["matched_triggers"]}
            assert expected_tag in tags, f"{vertical} missing {expected_tag}, got {tags}"
            assert res["owner_report"]["notified_owner"] is True

        digest = OwnerPromptTracker.build_owner_digest()
        assert digest["total_noted_activities"] == 5

    def test_multilingual_owner_digest_and_acknowledgement(self):
        from edge_core.owner_prompt_tracker import OwnerPromptTracker

        watch = OwnerPromptTracker.register_watch(
            vertical="retail",
            owner_prompt="Watch cashier idle time and shoplifting",
            language="ta",
        )
        res = OwnerPromptTracker.process_video_sample(
            vertical="retail",
            owner_prompt=watch["owner_prompt"],
            frames=_make_sample_frames(2),
            detections_per_frame=[[{"label": "person", "confidence": 0.88, "bbox": [0.1, 0.1, 0.3, 0.6]}]] * 2,
            actions_observed=["shoplifting_bag_concealment"],
            watch_id=watch["watch_id"],
            language="ta",
            use_gemini=False,
        )
        note_id = res["note"]["note_id"]
        assert OwnerPromptTracker.list_watches("retail")[0]["noted_count"] == 1

        acked = OwnerPromptTracker.acknowledge_note(note_id)
        assert acked is not None
        assert acked["acknowledged"] is True

        digest_ta = OwnerPromptTracker.build_owner_digest(language="ta")
        digest_hi = OwnerPromptTracker.build_owner_digest(language="hi")
        assert "CamTrack" in digest_ta["header"]
        assert "CamTrack" in digest_hi["header"]
        assert digest_ta["unacknowledged_count"] == 0


class TestOwnerWatchAPI:
    @pytest.fixture
    def client(self):
        from backend.app import create_app
        app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "JWT_SECRET_KEY": "owner-watch-test-secret-32-bytes-ok!",
            "FERNET_KEY": Fernet.generate_key().decode(),
            "ENABLE_SCHEDULER": False,
        })
        return app.test_client()

    def test_owner_watch_end_to_end_api(self, client):
        from edge_core.owner_prompt_tracker import OwnerPromptTracker
        OwnerPromptTracker.clear()

        # 1. Register owner watch prompt
        w = client.post("/api/owner-watch/watches", json={
            "vertical": "restaurant",
            "owner_prompt": "Alert me when customer waits at table without waiter",
            "camera_name": "Dining Cam 2",
            "zone_name": "Table 7",
        })
        assert w.status_code == 201
        watch_id = w.get_json()["watch_id"]

        # 2. Analyze live sample against the prompt
        an = client.post("/api/owner-watch/analyze", json={
            "vertical": "restaurant",
            "owner_prompt": "Alert me when customer waits at table without waiter",
            "watch_id": watch_id,
            "n_frames": 3,
            "labor_present": 7,
            "actions_observed": ["table_unattended_7min"],
            "detections_per_frame": [
                [{"label": "person", "confidence": 0.9, "bbox": [0.2, 0.2, 0.35, 0.7]}],
                [{"label": "person", "confidence": 0.9, "bbox": [0.21, 0.2, 0.36, 0.7]}],
                [{"label": "person", "confidence": 0.9, "bbox": [0.22, 0.2, 0.37, 0.7]}],
            ],
        })
        assert an.status_code == 200
        data = an.get_json()
        assert data["activity_noted"] is True
        assert data["owner_report"]["notified_owner"] is True
        note_id = data["note"]["note_id"]

        # 3. Verify note appears in owner notes & digest
        notes_res = client.get("/api/owner-watch/notes?vertical=restaurant")
        assert notes_res.status_code == 200
        assert notes_res.get_json()["total"] == 1

        digest_res = client.get("/api/owner-watch/digest?vertical=restaurant&language=en")
        assert digest_res.status_code == 200
        assert digest_res.get_json()["total_noted_activities"] == 1

        # 4. Acknowledge note
        ack_res = client.post(f"/api/owner-watch/notes/{note_id}/ack")
        assert ack_res.status_code == 200
        assert ack_res.get_json()["acknowledged"] is True
