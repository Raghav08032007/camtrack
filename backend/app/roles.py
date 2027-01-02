"""Phase 12: one role policy for every endpoint, checked before the endpoint runs, closed by default.

Roles, lowest first: installer (sets up cameras), manager (runs the shop day to day), owner (the account).

- Anything that changes something needs a manager or the owner, unless it is listed in ``INSTALLER_WRITE``.
- ``OWNER_WRITE`` lists what only the owner may change: deleting branches, cameras or shop PCs, agent keys, team and
  branch access, API keys and webhooks, billing, retention, cloud AI and plate switches.
- Reading is open to every role within the shop, except ``READ_MANAGER`` (who gets alerts and where, the team, the
  audit log, staff records, cases) and ``READ_OWNER``.

The role is read from the database on every request, not from the login token, so a role change or a removed
account applies at once. Endpoints that do not use a login (edge agents, the public API, signed webhooks) are left
to their own checks. A test sweeps every endpoint against this policy (``tests/test_phase12_security.py``).
"""

from __future__ import annotations

from typing import Optional

from flask import jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request

from backend.app.account_email import must_confirm
from backend.app.extensions import db
from backend.app.models import User

RANK = {"installer": 1, "manager": 2, "owner": 3}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Signing in and out of trouble needs no login, so whatever old login token the browser still sends is not looked at:
# after a new password that token is refused everywhere else.
NO_LOGIN = frozenset({"auth.login", "auth.register", "mfa.verify", "account.options", "account.forgot_password",
                      "account.reset_password", "api.api_health", "api.api_feature_registry"})
# What a new owner reaches before confirming their email address (account_email.py)
BEFORE_CONFIRMING = frozenset({"auth.me", "account.confirm_email", "account.send_confirm_email"})

INSTALLER_WRITE = frozenset({
    "account.confirm_email", "account.send_confirm_email", "account.forgot_password", "account.reset_password",
    "auth.login", "auth.refresh", "auth.register",
    "mfa.setup", "mfa.enable", "mfa.disable", "mfa.verify",
    "api.create_camera", "api.test_camera", "api.test_raw_rtsp_url", "api.scan_camera_qr", "api.build_preset_rtsp_url",
    "api.import_nvr_channels", "api.create_zone", "api.delete_zone", "api.issue_site_pairing_code",
    "verticals.onvif_discover", "onboarding.add_camera_from_probe", "onboarding.create_command",
    "onboarding.send_test_alert", "live_view.live_start", "reports.camera_placement_coach",
    "assistant.post_chat",
})

OWNER_WRITE = frozenset({
    "api.delete_site", "api.delete_camera", "api.create_edge_agent", "api.delete_edge_agent",
    "api.replace_edge_agent", "api.set_cloud_ai_opt_in",
    "enterprise.set_org_user_branches",
    "integrations.integrations_create_key", "integrations.integrations_revoke_key",
    "integrations.integrations_create_webhook", "integrations.integrations_delete_webhook",
    "integrations.integrations_test_webhook",
    "billing.send_whatsapp_template", "subscriptions.subscribe", "subscriptions.verify_payment", "subscriptions.cancel",
    "clearcam.cc_set_retention", "vehicles.vehicle_settings", "smart_search.picture_settings", "partner.create_installer_qr",
    "privacy.delete_footage_route", "privacy.close_account_route",
    "pilot.enroll", "pilot.end",
})

READ_MANAGER = frozenset({
    "api.list_edge_agents", "api.get_alert_settings", "api.list_audit_logs", "ops.list_staff_roster",
    "ops.staff_shift_summary", "partner.list_installer_tokens", "billing.integrations_status",
    "enterprise.security_status", "enterprise.list_org_users", "enterprise.list_cases",
    "enterprise.case_investigation_summary", "alerts.list_deliveries", "alerts.list_channels", "accuracy.delivery",
    "advisor.get_profile", "privacy.summary", "pilot.scorecard", "smart_search.search_pictures",
    "smart_search.picture_status",
})

READ_OWNER = frozenset({"integrations.integrations_overview", "privacy.export_data", "subscriptions.get_subscription",
                        "pilot.report"})

WORDS = {2: "a manager or the owner", 3: "the owner"}


def needed_rank(endpoint: str, method: str) -> int:
    if method in WRITE_METHODS:
        if endpoint in OWNER_WRITE:
            return 3
        return 1 if endpoint in INSTALLER_WRITE else 2
    if endpoint in READ_OWNER:
        return 3
    return 2 if endpoint in READ_MANAGER else 1


def current_user() -> Optional[User]:
    """The signed-in user from the database (cached for this request), or None."""
    key = "camtrack.user"
    if key not in request.environ:
        user = None
        try:
            user = db.session.get(User, int(get_jwt_identity()))
        except (TypeError, ValueError, RuntimeError):
            user = None
        if user is not None and str(get_jwt().get("org_id")) != str(user.organization_id):
            user = None  # a token for one shop never acts in another
        request.environ[key] = user
    return request.environ[key]


def guard_request():
    """before_request: refuse anything above the signed-in user's role."""
    if not request.path.startswith("/api/") or request.method == "OPTIONS" or request.endpoint is None or request.endpoint in NO_LOGIN:
        return None
    try:
        verify_jwt_in_request(optional=True)
        identity = get_jwt_identity()
    except Exception:
        return None  # bad or expired token: the endpoint's own @jwt_required answers it
    if identity is None:
        return None  # not a login request (edge agent, public API key, signed webhook, public page)
    if get_jwt().get("mfa_pending"):
        return jsonify({"error": "Finish signing in with your authenticator code first.", "reason_code": "MFA_REQUIRED"}), 401
    user = current_user()
    if user is None:
        return jsonify({"error": "This account no longer exists. Sign in again.", "reason_code": "NO_ACCOUNT"}), 401
    role = user.role
    if int(get_jwt().get("sv") or 0) != user.session_version:
        return jsonify({"error": "The password was changed. Sign in again.", "reason_code": "SESSION_ENDED"}), 401
    if request.endpoint not in BEFORE_CONFIRMING and must_confirm(user):
        return jsonify({"error": "Confirm your email address first.", "reason_code": "EMAIL_NOT_CONFIRMED"}), 403
    have = RANK.get(role, 0)
    need = needed_rank(request.endpoint, request.method)
    if have >= need:
        return None
    return jsonify({"error": f"Only {WORDS.get(need, 'the owner')} can do this.", "reason_code": "ROLE_REQUIRED"}), 403
