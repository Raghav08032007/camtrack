"""OpenAPI 3.0 specification and Swagger UI docs endpoint (zero extra dependencies)."""

from flask import Blueprint, Response, current_app, jsonify

openapi_bp = Blueprint("openapi", __name__, url_prefix="/api")


def _build_openapi_spec() -> dict:
    paths: dict = {}
    for rule in current_app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue
        if rule.rule in ("/api/openapi.json", "/api/docs"):
            continue
        # Convert Flask <int:id> -> OpenAPI {id}
        oa_path = rule.rule
        for part in oa_path.split("/"):
            if part.startswith("<") and part.endswith(">"):
                inner = part[1:-1]
                param_name = inner.split(":")[-1]
                oa_path = oa_path.replace(part, f"{{{param_name}}}")

        methods = [m for m in rule.methods if m not in ("HEAD", "OPTIONS")]
        view_fn = current_app.view_functions.get(rule.endpoint)
        summary = (view_fn.__doc__ or "").strip().splitlines()[0] if (view_fn and view_fn.__doc__) else rule.endpoint
        tag = rule.endpoint.split(".")[0] if "." in rule.endpoint else "api"

        path_item = paths.setdefault(oa_path, {})
        for method in methods:
            path_item[method.lower()] = {
                "tags": [tag],
                "summary": summary,
                "responses": {"200": {"description": "OK"}},
            }

    return {
        "openapi": "3.0.3",
        "info": {
            "title": "CamTrack CCTV CRM API",
            "version": "1.0.0",
            "description": "Multi-tenant CCTV Analytics SaaS API (Auth, MFA, Cameras, Zones, Events, Reports, Copilot, Verticals, Enterprise).",
        },
        "components": {
            "securitySchemes": {
                "BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
            }
        },
        "security": [{"BearerAuth": []}],
        "paths": dict(sorted(paths.items())),
    }


@openapi_bp.get("/openapi.json")
def openapi_json():
    """Return auto-generated OpenAPI 3.0 JSON specification."""
    return jsonify(_build_openapi_spec())


@openapi_bp.get("/docs")
def swagger_ui():
    """Render Swagger UI for the CamTrack API."""
    html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>CamTrack API Docs</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.onload = () => {
      SwaggerUIBundle({ url: "/api/openapi.json", dom_id: "#swagger-ui" });
    };
  </script>
</body>
</html>"""
    return Response(html, mimetype="text/html")
