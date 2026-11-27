# CamTrack MSME-to-MNC Enterprise Upgrade Plan (Phases 7–9)

## Phase 7 (Current) — Peak Security Posture & Custom Business Rule Builder
- **Security Headers Middleware**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.
- **Live Security Posture Status (`GET /api/security/status`)**: Real-time verification of Fernet encryption, 32+ byte JWT key, SSRF cloud guard, DPDP privacy blur, and audit logging.
- **Custom Business Rule Builder (`CustomRule` model + `/api/custom-rules`)**: Lets any business define and track its own custom rules, KPI labels, and `₹` impact.

## Phase 8 — Peak Multi-Level Summarization & Camera Placement Coach
- **Executive / Weekly / Shift Summarizer**: Peak-detail summaries with trend deltas, top incidents, `₹` impact, and CSV/JSON export.
- **Camera Placement & Angle Coach**: Analyzes a live snapshot (glare, darkness, sharpness, resolution) and gives actionable mounting/angle advice for home and business cameras.

## Phase 9 — MNC RBAC Enforcement & Incident Case Management
- **Role-Based Access Control (RBAC)**: Enforce `owner` vs `manager` vs `installer` permissions across billing, agent keys, and camera deletion.
- **Incident Case Management**: Group events into tracked cases (`open` → `assigned` → `resolved`) with assignee notes and resolution SLA.
