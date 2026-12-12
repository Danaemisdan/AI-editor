"""
Standalone Owner Admin Console Server (Completely Isolated from Buyer Studio App).
Run via: `python3 main.py admin --port 8002` or double-click `CineCut Owner Admin.command`.
"""
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse

from .admin_licensing import (
    admin_approve_or_block_device,
    admin_dashboard_snapshot,
    admin_toggle_revoke,
    admin_update_account_templates,
    admin_update_settings,
    create_licensed_account,
    get_current_admin_code_for_banner,
    manual_rotate_admin_code,
    validate_admin_token,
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
    tok = request.headers.get("x-admin-token") or ""
    if not validate_admin_token(tok):
        raise HTTPException(status_code=401, detail="Admin authentication required")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "cinecut_owner_admin"}


@app.get("/", response_class=HTMLResponse)
@app.get("/admin", response_class=HTMLResponse)
async def serve_owner_admin():
    get_current_admin_code_for_banner()
    return HTMLResponse(get_admin_panel_html())


@app.post("/api/admin/login")
async def login(request: Request):
    body = await request.json()
    res = verify_and_rotate_admin_code(str(body.get("code") or ""), client_ip=_client_ip(request))
    if not res:
        raise HTTPException(status_code=401, detail="Invalid 10-digit single-use passcode")
    return res


@app.get("/api/admin/dashboard")
async def dashboard(request: Request):
    _require_owner(request)
    return admin_dashboard_snapshot()


@app.post("/api/admin/rotate-code")
async def rotate_code(request: Request):
    _require_owner(request)
    return {"next_admin_code": manual_rotate_admin_code()}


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
    )
    return {"status": "ok", "settings": st}
