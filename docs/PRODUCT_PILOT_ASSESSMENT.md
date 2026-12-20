# CamTrack — Product assessment and deployment gates

Date: 20 December 2026. This is an engineering/pilot assessment, not a production certification.

## Product mission

Turn existing authorised CCTV into an edge-first operational intelligence service for SMEs. Owners select an observable business requirement, configure the relevant camera/zone, approve a metric and threshold, and receive an evidence-backed alert. The common engine should support an industry-specific vocabulary without inventing observations or classifying individual workers.

## Product organisation

| Group | Modules | Status |
|---|---|---|
| Overview | Dashboard, live service monitor | Experimental; new monitor reads persisted model-derived telemetry |
| Business solutions | Restaurant, Retail, Factory/Warehouse, Services, Agriculture | Restaurant uses live service monitor; other legacy cockpits contain manual/simulation endpoints and remain experimental |
| Monitoring | Sites, cameras, zone calibration, NVR, alerts | Existing features; new camera zones, event de-duplication, tenant-scoped media |
| Insights | Owner reports, operations, vision tools, POS/KDS records | Some real data paths, many legacy heuristics; do not claim validated accuracy |
| Account | Settings, MFA, roles, subscription & billing | Existing; live billing and WhatsApp still disabled until validated |

## Restaurant pilot: end-to-end

1. Authorised camera must see queue, service area and exit together. Draw non-overlapping polygons; optionally draw a staff-only counter polygon. Camera roles need a real site walkthrough. No private spaces. Restart the edge agent after changes.
2. Edge agent runs actual YOLOX detection and anonymous within-camera tracking. The new service analyzer reports queue depth, maximum wait, staff-zone occupancy and resolved/unresolved journeys. Degraded frames and tracking loss are not attributed to customer decisions. Mock mode cannot emit live events.
3. Every service observation includes a source, schema, UTC observation timestamp and UID. Edge API validates fields, deduplicates retry deliveries and associates events with an organisation/site. The server evaluates an explicit requirement (condition, threshold, cooldown), creates a dashboard event with evidence-event ID, and can use an already configured Telegram channel.
4. Dashboard polls every 10 seconds and shows stale/unavailable data rather than fabricated numbers. Queue-to-service-to-exit is a camera proxy. Exit before service zone is *potential missed service*, not proven abandonment or true retention churn. Unresolved journeys excluded from the denominator. A person in the staff-side polygon is not proof of role, productivity, or work quality.
5. Owner/manager can upload POS/KDS delivered order CSV (site-level). Required headers: `order_id,accepted_at,delivered_at` (ISO 8601 with UTC offset; actual business records). Repeat imports upsert by site/order ID. Count and average duration reflect the records imported, not all transactions unless the export is complete. Live POS integration remains future work. Churn needs lawful CRM cohort/repeat-purchase data and never facial recognition.

## Other verticals — shared engine and specialised measurements

| Business | Shared pilot | Needs additional data/model |
|---|---|---|
| Retail | Checkout queue/wait, service coverage | POS transaction matching, shelf inventory, SKU training |
| Services | Reception queue, service coverage and flow | Appointment system, case arrival/completion |
| Factory / warehouse | Dispatch gate/zone and handover queues | WMS/MES/ERP job IDs, pallet/quality detectors, hardware safety systems |
| Agriculture / packhouse | Packing intake/dispatch queues | Crop/equipment sensors, local models, quality records |
| Restaurant | Counter queue, wait, service-zone transitions, potential missed service, POS/KDS imported delivery durations | Food accuracy/hygiene models, order API, KDS and consented ground truth; CRM for repeat retention |

Do not use a single COCO detector as a universal domain expert. New requirements must map to a validated metric/plugin and required sensors. Owner free text is stored as context, not executable AI instructions. A future natural-language requirement assistant should propose allowed typed rules and require owner approval, reject unobservable requirements, and never execute arbitrary prompt-generated code.

## Market evidence and positioning

Existing vendors validate the category rather than DigiDARA-specific willingness to pay. Solink connects video with POS and staffing data and offers camera-based drive-through monitoring; PreciTaste offers kitchen vision, counter flow and order accuracy; Vionvision offers restaurant footfall and wait-time analysis; Savi offers restaurant video analytics; India-focused Graeon Netra advertises CCTV-based restaurant operations. Tata Communications' Tata 1mg case study describes deploying analytics on existing CCTV and using traffic to plan staffing. Vendor outcomes are self-reported, not independently replicated here.

Sources: https://solink.com/lp/restaurant-ops-modernization/ ; https://solink.com/resources/qsr-drive-thru-ai/ ; https://precitaste.com/vision-ai/ ; https://www.vionvision.com/industries/restaurant ; https://getsavi.com/industries/restaurants ; https://www.graeon.ai/industries/restaurant ; https://www.tatacommunications.com/hubfs/TaCO-2024/case-studies/doc/empowering-retail-intelligence-how-tata-1mg-transformed-store-operations.pdf

Recommended positioning: edge-first, privacy-conscious service intelligence with existing cameras, owner-configured KPIs, English/Tamil/Hindi experience, India-friendly POS integration, and actionable BizDARA alerts. Start with 3–5 paid/consented restaurant pilots in Trichy/Coimbatore; target one or two clear owner outcomes before building specialist models. Suggested pricing hypotheses: ₹1,499–₹2,999 per site/month for basic workflow analytics (hardware, installation, GST and optional integrations separate); test willingness to pay, compute costs and support burden first. This is an unvalidated business hypothesis, not market pricing research.

## GitHub integration shortlist (research, not security certification)

| Repository | Purpose | License / adoption |
|---|---|---|
| https://github.com/Megvii-BaseDetection/YOLOX | Existing COCO inference and export | Apache-2.0; already bundled ONNX, corrected raw grid decode + aspect-preserving input + class NMS |
| https://github.com/FoundationVision/ByteTrack | Multi-object tracking | MIT; CamTrack uses its existing local ByteTrack-style implementation; evaluate upstream independently for better occlusion handling |
| https://github.com/microsoft/onnxruntime | Edge CPU/GPU inference | MIT; existing runtime |
| https://github.com/bluenviron/mediamtx | RTSP and media routing | MIT; existing compose config; pin validated version/digest before shipping |
| https://github.com/cvat-ai/cvat | Consent-based frame annotation | MIT Community core; serverless assets and FFmpeg dependencies have separate terms |
| https://github.com/voxel51/fiftyone | Dataset inspection, model evaluation | Apache-2.0; isolated development tooling |
| https://github.com/roboflow/rf-detr | Candidate fine-tuned detector/segmentation | Apache-2.0 for Nano, Small, Medium, Large and specified segmentation; other model variants have separate commercial terms. Dedicated output/preprocessing adapter required before use |

No new repositories/packages have been installed. Local installed model SHA-256 fingerprints (verify against trusted release provenance before distribution):

- `yolox_nano.onnx`: `c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d`
- `yolox_s.onnx`: `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`

 Review exact commit/tag, model-weight licence, transitive licences, advisories and checksum; generate SBOM, scan dependencies/container images, preserve notices, test isolated, pin version, then promote. Maintain rollback and repeat updates. Do not assume a permissive repo is security-audited. Do not grant external software access to production RTSP or secrets during evaluation.

## Requirements & deployment checklist

- Camera: authorised RTSP/ONVIF, suitable viewpoint, stable lighting, 5 FPS inference target, site-calibrated zones.
- Edge: reliable compute, disk bounds, watchdog/reconnect, pinned ONNX model checksums, TLS outbound, encrypted secrets, retry queue, monitoring.
- SaaS: MySQL migrations, JWT/RBAC, MFA, tenant/site scope, rate limiting, recording ACL, retention and audit. Review privacy, data minimisation, consent/signage, purposes and local legal requirements before rollout; no employee scoring or biometrics.
- Integrations: POS/KDS CSV implemented, actual Petpooja/restaurant POS integration needs authorised APIs and event semantics; order matching must be reviewable; CRM churn needs repeat-customer cohort data; WhatsApp/Razorpay need legitimate scoped credentials and sandbox/production verification. Existing configured environment secrets were not exported or reused for unnecessary cloud calls.
- Reliability: no fake data, stale state, labelled validation set, ≥85% precision and recall target for each promoted KPI (and acceptable false alert rate), multi-hour concurrent stream soak, network outage recovery, browser E2E, MySQL upgrade, security review; per-site validation and user acceptance before production.

## Verification this pass

- Original suite: 185 passed, 1 failed (outdated test omitted Gemini opt-in), 1 integration deselected.
- Final regression: 191 passed, 1 RTSP integration deselected, plus 1 newly added actual edge-worker replay-to-backend test passed separately (192 distinct passing tests). Focused tests include import/idempotency/isolation, raw detection decoding and sample video inference. Full production acceptance not claimed.
- Frontend production build passed; HLS lazy chunk size warning remains. SQLite Alembic up/down/up to revision `83131d927ac1` passed on isolated database. Do not run downgrade on customer data. MySQL service / live MediaMTX RTSP stream were not available during this pass.
- Available `samples/test.mp4` was decoded (150 frames at 640×360) and both ONNX weights executed after correcting preprocessing. One measured sequential CPU pass: Nano 75.74 FPS / 13.20 ms per frame / zero detections; Small 9.75 FPS / 102.60 ms per frame / two detections across 150 frames. The edge worker also read the file as a local replay, queued an observation, sent it through the authenticated ingest API, and the dashboard reported receiving observations. No labelled restaurant dataset or physical customer feed was available. These numbers measure single-model inference throughput, not end-to-end concurrent camera capacity or accuracy. State transition tests use explicit fixtures. No claim of restaurant ground-truth quality.
- Retired legacy owner-watch scheduler; legacy route is registry-disabled. Other legacy vertical endpoints still have simulated/manual analytics and are not promoted. The new monitor is EXPERIMENTAL. No cloud API calls or live alert deliveries made during tests.
- Existing edge clip capture blocked continuous tracking for several seconds. It now stores a snapshot and rolling pre-event footage for legacy events without a post-event capture pause; new service flow is metadata-only. A separate nonblocking post-event recorder is still needed to restore full 15-second clips.
- Protected event recordings behind tenant JWT; authenticated frontend media fetch; added rule and event validation. This is not a comprehensive pen test. A historic hardcoded database-password-like value was removed from a tracked script; rotate that credential if real and review git history/secret scan. No git commit/push or deployment performed.

## Run the pilot

1. Activate `.venv`. For a versioned DB, use existing configured environment and run `flask db upgrade` with `SKIP_CREATE_ALL=1`, `ENABLE_SCHEDULER=false`, `FLASK_APP=backend.wsgi:app` before starting services. Back up existing database first; if schema was created outside Alembic, reconcile schema (do not blindly stamp/drop).
2. Start backend and frontend using existing setup. Compose runs versioned migrations before starting Gunicorn; unversioned databases must be reconciled first. Use a real authorised RTSP feed. Keep test streams and credentials separate.
3. Register owner / connect camera / add zones; generate a site-scoped edge API key via existing UI, put it in ignored local agent config, choose bundled ONNX model. Start edge agent. Never copy keys into the repository or dashboard screenshots.
4. Open `/monitor`, define rule and threshold, confirm current telemetry freshness; review alerts against actual video or on-site observations. CSV import is optional. Use the same anonymous flow configuration in relevant business verticals.
