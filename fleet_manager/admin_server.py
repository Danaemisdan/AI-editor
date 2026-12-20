"""
Standalone Owner Admin Console Server (Completely Isolated from Buyer Studio App).
Run via: `python3 main.py admin --port 8002` or double-click `CineCut Owner Admin.command`.
"""
import asyncio
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse

from .admin_licensing import (
    admin_approve_or_block_device,
    admin_dashboard_snapshot,
    admin_toggle_revoke,
    admin_update_account_templates,
    admin_update_settings,
    check_license_revocation_status,
    create_licensed_account,
    enforce_owner_local_laptop,
    get_current_admin_code_for_banner,
    manual_rotate_admin_code,
    record_license_usage,
    validate_admin_token,
    verify_and_bind_device,
    verify_and_rotate_admin_code,
)
from .admin_page import get_admin_panel_html

app = FastAPI(title="CineCut Owner Admin", docs_url=None, redoc_url=None)


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for") or ""
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def _require_owner(request: Request) -> None:
    try:
        enforce_owner_local_laptop(_client_ip(request))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    tok = request.headers.get("x-admin-token") or ""
    if not validate_admin_token(tok):
        raise HTTPException(status_code=401, detail="Admin authentication required")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "cinecut_owner_admin"}


@app.get("/", response_class=HTMLResponse)
@app.get("/admin", response_class=HTMLResponse)
async def serve_owner_admin(request: Request):
    try:
        enforce_owner_local_laptop(_client_ip(request))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    get_current_admin_code_for_banner()
    return HTMLResponse(get_admin_panel_html())


@app.post("/api/admin/login")
async def login(request: Request):
    try:
        enforce_owner_local_laptop(_client_ip(request))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    body = await request.json()
    res = verify_and_rotate_admin_code(str(body.get("code") or ""), client_ip=_client_ip(request))
    if not res:
        raise HTTPException(status_code=401, detail="Invalid 10-digit single-use passcode")
    return res


@app.post("/api/license/verify")
async def owner_license_verify(request: Request):
    body = await request.json()
    ok, res = verify_and_bind_device(
        license_key_or_pin=str(body.get("license_key") or body.get("pin_10") or ""),
        fingerprint=str(body.get("fingerprint") or request.headers.get("x-device-fingerprint") or ""),
        client_ip=_client_ip(request),
        hostname=str(body.get("hostname") or "Desktop Client"),
        os_platform=str(body.get("os_platform") or "Desktop"),
        cpu_arch=str(body.get("cpu_arch") or "x64"),
        expected_name=str(body.get("name") or body.get("buyer_name") or ""),
    )
    if not ok:
        raise HTTPException(status_code=403, detail=res.get("error") or "License verification failed.")
    return {
        "status": "activated",
        "order_id": res["license_key"],
        "account_name": res.get("account_name"),
        "unlocked_templates": res.get("unlocked_templates") or [],
        "unlocked_template_defs": res.get("unlocked_template_defs") or [],
        "offline_token": res.get("offline_token"),
    }


@app.post("/api/license/check-status")
async def owner_check_status(request: Request):
    body = await request.json()
    res = check_license_revocation_status(
        str(body.get("license_key") or ""),
        str(body.get("fingerprint") or ""),
    )
    if not res.get("active", True):
        raise HTTPException(status_code=403, detail=res.get("reason") or "License revoked.")
    return res


@app.post("/api/license/heartbeat")
async def owner_heartbeat(request: Request):
    body = await request.json()
    res = record_license_usage(
        str(body.get("license_key") or ""),
        fingerprint=str(body.get("fingerprint") or ""),
        client_ip=_client_ip(request),
        delta_seconds=int(body.get("delta_seconds") or 60),
        rendered=bool(body.get("rendered", False)),
    )
    if not res.get("active", True):
        raise HTTPException(status_code=403, detail=res.get("reason") or "License revoked.")
    return res


@app.get("/api/app/latest")
async def owner_app_latest():
    snap = await asyncio.to_thread(admin_dashboard_snapshot, False)
    st = snap.get("settings") or {}
    ru = st.get("release_urls") or {}
    return {
        "version": st.get("app_version") or "1.0.0",
        "release_notes": st.get("release_notes") or "",
        "github_repo": st.get("github_repo") or "Danaemisdan/AI-editor",
        "github_branch": st.get("github_branch") or "main",
        "download_urls": ru,
    }


@app.get("/api/admin/dashboard")
async def dashboard(request: Request, sync: int = 0):
    _require_owner(request)
    return await asyncio.to_thread(admin_dashboard_snapshot, bool(sync))


@app.post("/api/admin/rotate-code")
async def rotate_code(request: Request):
    _require_owner(request)
    return {"next_admin_code": manual_rotate_admin_code()}


@app.get("/api/admin/moderation")
async def get_moderation_policy(request: Request):
    _require_owner(request)
    from video_editor.moderation import load_moderation_policy
    return load_moderation_policy()


@app.post("/api/admin/moderation")
async def update_moderation_policy(request: Request):
    _require_owner(request)
    from video_editor.moderation import save_moderation_policy
    body = await request.json()
    return save_moderation_policy(body if isinstance(body, dict) else {})


@app.post("/api/admin/accounts")
async def create_account(request: Request):
    _require_owner(request)
    body = await request.json()
    try:
        acc = create_licensed_account(
            name=str(body.get("name") or "").strip(),
            email=str(body.get("email") or ""),
            unlocked_templates=list(body.get("unlocked_templates") or ["tpl_movie_review_troll"]),
            max_devices=int(body.get("max_devices") or 1),
            custom_license_key=str(body.get("license_key") or ""),
        )
        return {"status": "success", "account": acc}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/admin/device-action")
async def device_action(request: Request):
    _require_owner(request)
    body = await request.json()
    ok = admin_approve_or_block_device(
        str(body.get("account_id") or ""),
        str(body.get("fingerprint") or ""),
        str(body.get("action") or "block"),
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Account/device not found")
    return {"status": "ok"}


@app.post("/api/admin/revoke")
async def toggle_revoke(request: Request):
    _require_owner(request)
    body = await request.json()
    ok = admin_toggle_revoke(str(body.get("account_id") or ""), bool(body.get("revoked", True)))
    if not ok:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"status": "ok"}


@app.post("/api/admin/account-templates")
async def update_account_templates(request: Request):
    _require_owner(request)
    body = await request.json()
    acc = admin_update_account_templates(
        str(body.get("account_id") or ""),
        list(body.get("unlocked_templates") or []),
        mode=str(body.get("mode") or "replace"),
    )
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"status": "success", "account": acc}


@app.post("/api/admin/settings")
async def update_settings(request: Request):
    _require_owner(request)
    body = await request.json()
    st = admin_update_settings(
        notify_webhook_url=body.get("notify_webhook_url"),
        release_urls=body.get("release_urls"),
        app_version=body.get("app_version"),
        release_notes=body.get("release_notes"),
        github_repo=body.get("github_repo"),
        github_branch=body.get("github_branch"),
        private_templates_url=body.get("private_templates_url"),
    )
    return {"status": "ok", "settings": st}
