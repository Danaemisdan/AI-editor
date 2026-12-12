"""
Production Software Licensing, Rotating 10-Digit Admin Code,
Account & Hardware Fingerprinting Engine.

Anti-Leak Architecture:
- Single-use 10-digit Admin passcode (`logs/admin_current_code.txt`, chmod 600) that
  immediately rotates to a fresh random 10-digit numeric code on EVERY login/use.
- User Accounts bound to License Key + per-user rotating 10-digit OTP + strict
  hardware/laptop fingerprint (`IOPlatformUUID` / `MachineGuid` / `/etc/machine-id` + OS/Hostname)
  and client IP address logging.
- Opening or activating a license on an unauthorized new device/laptop blocks execution
  by default, logs full laptop & IP telemetry, raises a high-priority Admin Alert, and can
  push webhook notifications to the owner.
"""

import hashlib
import hmac
import json
import logging
import os
import secrets
import time
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .template_studio import UNLOCKABLE_TEMPLATES, list_templates, _save_templates_file

logger = logging.getLogger("admin_licensing")

LICENSING_DB_FILE = os.path.abspath(os.path.join("data", "licensing_db.json"))
ADMIN_CODE_FILE = os.path.abspath(os.path.join("logs", "admin_current_code.txt"))
OWNER_LOCK_FILE = os.path.abspath(os.path.join("logs", "owner_laptop_lock.json"))


def enforce_owner_local_laptop(client_ip: str = "127.0.0.1") -> None:
    """Pins local Owner Admin strictly to loopback AND this laptop's motherboard hardware ID."""
    ip_clean = (client_ip or "").strip().lower()
    if ip_clean not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise PermissionError("Local Owner Admin is restricted to 127.0.0.1 loopback only.")
    from .crypto_vault import get_local_hardware_id
    cur_hw = get_local_hardware_id()
    os.makedirs(os.path.dirname(OWNER_LOCK_FILE), exist_ok=True)
    if not os.path.exists(OWNER_LOCK_FILE):
        with open(OWNER_LOCK_FILE, "w", encoding="utf-8") as fp:
            json.dump({"owner_hw_hash": cur_hw, "pinned_at": int(time.time())}, fp, indent=2)
        try:
            os.chmod(OWNER_LOCK_FILE, 0o600)
        except OSError:
            pass
        return
    try:
        pinned = json.load(open(OWNER_LOCK_FILE, "r", encoding="utf-8")).get("owner_hw_hash", "")
    except Exception:
        pinned = ""
    if pinned and not secrets.compare_digest(pinned, cur_hw):
        raise PermissionError("Owner Admin denied: this laptop does not match the creator's hardware lock.")


def fetch_backend_template_catalog(db: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """Merges built-in / server templates + optional Private GitHub Repo JSON using server-only token."""
    catalog: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in UNLOCKABLE_TEMPLATES.items()}
    try:
        for t in list_templates():
            if isinstance(t, dict) and t.get("id"):
                catalog[t["id"]] = dict(t)
    except Exception:
        pass

    st = (db or {}).get("settings") or {}
    priv_url = str(st.get("private_templates_url") or "").strip()
    if priv_url.startswith(("http://", "https://")):
        hdrs = {"User-Agent": "CineCut-Backend-Vault/1.0", "Accept": "application/json"}
        tok = (os.environ.get("CINECUT_PRIVATE_TEMPLATES_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
        if tok:
            hdrs["Authorization"] = f"Bearer {tok}"
        try:
            req = urllib.request.Request(priv_url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=4.5) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            items = raw if isinstance(raw, list) else (raw.get("templates") or [])
            for t in items:
                if isinstance(t, dict) and t.get("id"):
                    catalog[t["id"]] = dict(t)
        except Exception as exc:
            logger.debug(f"Private templates fetch skipped: {exc}")
    return catalog


def _new_10_digit_code() -> str:
    return f"{secrets.randbelow(10_000_000_000):010d}"


def _write_admin_code_file(code: str) -> None:
    os.makedirs(os.path.dirname(ADMIN_CODE_FILE), exist_ok=True)
    with open(ADMIN_CODE_FILE, "w", encoding="utf-8") as fp:
        fp.write(f"{code}\n")
    try:
        os.chmod(ADMIN_CODE_FILE, 0o600)
    except Exception:
        pass
    logger.info(f"[ADMIN SECURITY] Active single-use 10-digit Admin Code updated in {ADMIN_CODE_FILE}: {code}")


def _default_db() -> Dict[str, Any]:
    initial_code = _new_10_digit_code()
    _write_admin_code_file(initial_code)
    return {
        "hmac_secret": secrets.token_hex(32),
        "admin_auth": {
            "current_code": initial_code,
            "rotated_at": int(time.time()),
            "rotations_count": 0,
            "sessions": {},
        },
        "settings": {
            "app_version": "1.0.0",
            "release_notes": "Initial CineCut Studio Desktop Release (All-AI Bundled)",
            "github_repo": "Danaemisdan/AI-editor",
            "github_branch": "main",
            "private_templates_url": "",
            "notify_webhook_url": "",
            "release_urls": {
                "macos": "",
                "windows": "",
                "linux": "",
            },
        },
        "accounts": [],
        "alerts": [],
    }


def _load_db() -> Dict[str, Any]:
    os.makedirs(os.path.dirname(LICENSING_DB_FILE), exist_ok=True)
    if not os.path.exists(LICENSING_DB_FILE):
        db = _default_db()
        _save_db(db)
        return db
    try:
        with open(LICENSING_DB_FILE, "r", encoding="utf-8") as fp:
            db = json.load(fp)
        if isinstance(db, dict) and "admin_auth" in db:
            # Ensure local code file exists for server owner
            code = db["admin_auth"].get("current_code")
            if not code or len(str(code)) != 10:
                code = _new_10_digit_code()
                db["admin_auth"]["current_code"] = code
                _save_db(db)
            if not os.path.exists(ADMIN_CODE_FILE):
                _write_admin_code_file(code)
            return db
    except Exception:
        pass
    db = _default_db()
    _save_db(db)
    return db


def _save_db(db: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(LICENSING_DB_FILE), exist_ok=True)
    with open(LICENSING_DB_FILE, "w", encoding="utf-8") as fp:
        json.dump(db, fp, indent=2, ensure_ascii=False)


def _send_webhook_alert(webhook_url: str, alert: Dict[str, Any]) -> None:
    url = (webhook_url or "").strip()
    if not url or not url.startswith(("http://", "https://")):
        return
    try:
        msg = (
            f"[CineCut Security Alert] {alert.get('type')}: "
            f"Account={alert.get('account_name')} ({alert.get('email')}) | "
            f"License={alert.get('license_key')} | "
            f"New Device={alert.get('new_hostname')} ({alert.get('new_os')}) | "
            f"IP={alert.get('new_ip')} | Fingerprint={str(alert.get('new_fingerprint'))[:14]}"
        )
        payload = json.dumps({"content": msg, "text": msg, "alert": alert}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=4)
    except Exception as e:
        logger.debug(f"Webhook delivery skipped/failed: {e}")


def get_current_admin_code_for_banner() -> str:
    db = _load_db()
    return str(db["admin_auth"]["current_code"])


def verify_and_rotate_admin_code(submitted_code: str, client_ip: str = "127.0.0.1") -> Optional[Dict[str, Any]]:
    """
    Checks submitted 10-digit code. If valid, IMMEDIATELY rotates the 10-digit code
    to a brand-new single-use code, issues a 12-hour Admin session token, and returns it.
    """
    db = _load_db()
    clean = "".join(c for c in str(submitted_code or "") if c.isdigit())
    expected = str(db["admin_auth"].get("current_code", ""))
    if not clean or len(clean) != 10 or not secrets.compare_digest(clean, expected):
        return None

    # Consume & rotate immediately on use
    next_code = _new_10_digit_code()
    while next_code == expected:
        next_code = _new_10_digit_code()

    now = int(time.time())
    token = secrets.token_urlsafe(32)
    sessions = {k: v for k, v in (db["admin_auth"].get("sessions") or {}).items() if v.get("exp", 0) > now}
    sessions[token] = {"ip": client_ip, "created_at": now, "exp": now + 12 * 3600}

    db["admin_auth"]["current_code"] = next_code
    db["admin_auth"]["rotated_at"] = now
    db["admin_auth"]["rotations_count"] = int(db["admin_auth"].get("rotations_count", 0)) + 1
    db["admin_auth"]["sessions"] = sessions
    _save_db(db)
    _write_admin_code_file(next_code)

    return {
        "token": token,
        "next_admin_code": next_code,
        "rotations_count": db["admin_auth"]["rotations_count"],
    }


def validate_admin_token(token: Optional[str]) -> bool:
    if not token:
        return False
    db = _load_db()
    now = int(time.time())
    rec = (db["admin_auth"].get("sessions") or {}).get(token)
    return bool(rec and rec.get("exp", 0) > now)


def manual_rotate_admin_code() -> str:
    db = _load_db()
    next_code = _new_10_digit_code()
    db["admin_auth"]["current_code"] = next_code
    db["admin_auth"]["rotated_at"] = int(time.time())
    db["admin_auth"]["rotations_count"] = int(db["admin_auth"].get("rotations_count", 0)) + 1
    _save_db(db)
    _write_admin_code_file(next_code)
    return next_code


def _make_license_key(email: str) -> str:
    seed = f"{uuid.uuid4().hex}:{email}:{time.time()}".encode("utf-8")
    h = hashlib.sha256(seed).hexdigest().upper()
    return f"CCUT-{h[:4]}-{h[4:8]}-{h[8:12]}"


def create_licensed_account(
    name: str,
    email: str = "",
    unlocked_templates: Optional[List[str]] = None,
    max_devices: int = 1,
    notes: str = "",
    custom_license_key: str = "",
) -> Dict[str, Any]:
    db = _load_db()
    clean_name = (name or "").strip()[:80]
    if not clean_name:
        raise ValueError("Customer name is required")
    email_clean = (email or "").strip().lower()
    explicit_email = bool(email_clean)
    if not explicit_email:
        slug = "".join(c for c in clean_name.lower() if c.isalnum())[:16] or "creator"
        email_clean = f"{slug}.{uuid.uuid4().hex[:6]}@buyer.cinecut"

    tpls = [t for t in (unlocked_templates or ["tpl_movie_review_troll"]) if t in UNLOCKABLE_TEMPLATES]
    if not tpls:
        tpls = ["tpl_movie_review_troll"]

    # Reuse existing account ONLY when an explicit real buyer email matches
    if explicit_email:
        for acc in db["accounts"]:
            if acc.get("email") == email_clean and not acc.get("revoked"):
                for tid in tpls:
                    if tid not in acc["unlocked_templates"]:
                        acc["unlocked_templates"].append(tid)
                acc["one_time_pin_10"] = _new_10_digit_code()
                acc["name"] = clean_name
                _save_db(db)
                return acc

    key_clean = (custom_license_key or "").strip().upper() or _make_license_key(email_clean)
    if any(str(a.get("license_key") or "").upper() == key_clean for a in db["accounts"]):
        key_clean = _make_license_key(f"{email_clean}:{uuid.uuid4().hex[:4]}")

    acc = {
        "account_id": f"ACC-{uuid.uuid4().hex[:8].upper()}",
        "name": clean_name,
        "email": email_clean[:120],
        "license_key": key_clean,
        "one_time_pin_10": _new_10_digit_code(),
        "unlocked_templates": tpls,
        "max_devices": max(1, int(max_devices or 1)),
        "devices": [],
        "revoked": False,
        "notes": (notes or "").strip()[:240],
        "created_at": int(time.time()),
        "last_seen_at": None,
        "last_ip": None,
        "usage_seconds": 0,
        "render_count": 0,
    }
    db["accounts"].insert(0, acc)
    _save_db(db)
    return acc


def sign_offline_token(db: Dict[str, Any], account: Dict[str, Any], fingerprint: str) -> str:
    payload = json.dumps({
        "license_key": account["license_key"],
        "fingerprint": fingerprint,
        "unlocked_templates": account["unlocked_templates"],
        "exp": int(time.time()) + 7 * 86400,
    }, sort_keys=True)
    sig = hmac.new(db["hmac_secret"].encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}::{sig}"


def verify_and_bind_device(
    license_key_or_pin: str,
    fingerprint: str,
    client_ip: str,
    hostname: str = "Unknown Laptop",
    os_platform: str = "Unknown OS",
    cpu_arch: str = "x64",
    expected_name: str = "",
) -> Tuple[bool, Dict[str, Any]]:
    """
    Verifies a customer's license key OR 10-digit rotating OTP against their
    hardware fingerprint & IP address. Blocks & notifies owner immediately if
    launched on an unrecognized device beyond max_devices.
    """
    db = _load_db()
    clean_in = (license_key_or_pin or "").strip()
    fp_clean = (fingerprint or "").strip() or hashlib.sha256(f"{hostname}:{os_platform}:{client_ip}".encode()).hexdigest()

    account = None
    used_pin = False
    for acc in db["accounts"]:
        if acc.get("license_key", "").upper() == clean_in.upper():
            account = acc
            break
        if acc.get("one_time_pin_10") and secrets.compare_digest(acc["one_time_pin_10"], clean_in):
            account = acc
            used_pin = True
            break

    if not account:
        return False, {"error": "Invalid license key or 10-digit activation code."}
    if account.get("revoked"):
        return False, {"error": "License has been revoked by administrator."}
    exp_clean = (expected_name or "").strip().lower()
    if exp_clean and str(account.get("name") or "").strip().lower() != exp_clean:
        return False, {"error": "Name does not match this License Key / PIN."}

    # Rotate 10-digit per-user code every time used
    if used_pin:
        account["one_time_pin_10"] = _new_10_digit_code()

    now = int(time.time())
    devices: List[Dict[str, Any]] = account.setdefault("devices", [])
    approved = [d for d in devices if d.get("status") == "approved"]
    existing_dev = next((d for d in devices if d.get("fingerprint") == fp_clean), None)

    if existing_dev:
        if existing_dev.get("status") == "blocked":
            _save_db(db)
            return False, {"error": "This laptop/device is blocked by owner."}
        old_ip = existing_dev.get("last_ip")
        existing_dev["last_ip"] = client_ip
        existing_dev["last_seen"] = now
        existing_dev["hostname"] = hostname or existing_dev.get("hostname")
        account["last_seen_at"] = now
        account["last_ip"] = client_ip
        if old_ip and old_ip != client_ip:
            alert = {
                "alert_id": f"ALT-{uuid.uuid4().hex[:8].upper()}",
                "severity": "info",
                "type": "NEW_IP_DETECTED",
                "account_id": account["account_id"],
                "account_name": account["name"],
                "email": account["email"],
                "license_key": account["license_key"],
                "old_ip": old_ip,
                "new_ip": client_ip,
                "new_hostname": hostname,
                "new_os": f"{os_platform} ({cpu_arch})",
                "new_fingerprint": fp_clean,
                "created_at": now,
                "resolved": False,
            }
            db["alerts"].insert(0, alert)
            _send_webhook_alert(db["settings"].get("notify_webhook_url", ""), alert)
        _save_db(db)
        unlocked_ids = account.get("unlocked_templates") or []
        cat = fetch_backend_template_catalog(db)
        defs = [cat[tid] for tid in unlocked_ids if tid in cat]
        _sync_unlocked_templates_into_studio(unlocked_ids, license_key=account["license_key"], fingerprint=fp_clean, template_defs=defs)
        return True, {
            "account_name": account["name"],
            "email": account["email"],
            "license_key": account["license_key"],
            "unlocked_templates": unlocked_ids,
            "unlocked_template_defs": defs,
            "offline_token": sign_offline_token(db, account, fp_clean),
        }

    # New unrecognized laptop!
    if len(approved) < int(account.get("max_devices", 1)):
        # First device binding cleanly allowed
        devices.append({
            "fingerprint": fp_clean,
            "hostname": hostname,
            "os_platform": os_platform,
            "cpu_arch": cpu_arch,
            "first_ip": client_ip,
            "last_ip": client_ip,
            "first_seen": now,
            "last_seen": now,
            "status": "approved",
        })
        account["last_seen_at"] = now
        account["last_ip"] = client_ip
        alert = {
            "alert_id": f"ALT-{uuid.uuid4().hex[:8].upper()}",
            "severity": "info",
            "type": "FIRST_DEVICE_REGISTERED",
            "account_id": account["account_id"],
            "account_name": account["name"],
            "email": account["email"],
            "license_key": account["license_key"],
            "old_ip": "-",
            "new_ip": client_ip,
            "new_hostname": hostname,
            "new_os": f"{os_platform} ({cpu_arch})",
            "new_fingerprint": fp_clean,
            "created_at": now,
            "resolved": True,
        }
        db["alerts"].insert(0, alert)
        _save_db(db)
        unlocked_ids = account.get("unlocked_templates") or []
        cat = fetch_backend_template_catalog(db)
        defs = [cat[tid] for tid in unlocked_ids if tid in cat]
        _sync_unlocked_templates_into_studio(unlocked_ids, license_key=account["license_key"], fingerprint=fp_clean, template_defs=defs)
        return True, {
            "account_name": account["name"],
            "email": account["email"],
            "license_key": account["license_key"],
            "unlocked_templates": unlocked_ids,
            "unlocked_template_defs": defs,
            "offline_token": sign_offline_token(db, account, fp_clean),
        }

    # Exceeds max_devices -> Possible license leak / opened on a new device! Block & Alert Owner!
    devices.append({
        "fingerprint": fp_clean,
        "hostname": hostname,
        "os_platform": os_platform,
        "cpu_arch": cpu_arch,
        "first_ip": client_ip,
        "last_ip": client_ip,
        "first_seen": now,
        "last_seen": now,
        "status": "pending_blocked",
    })
    known = approved[0]
    alert = {
        "alert_id": f"ALT-{uuid.uuid4().hex[:8].upper()}",
        "severity": "critical",
        "type": "NEW_DEVICE_LEAK_BLOCKED",
        "account_id": account["account_id"],
        "account_name": account["name"],
        "email": account["email"],
        "license_key": account["license_key"],
        "old_ip": known.get("last_ip", "-"),
        "known_device": f"{known.get('hostname')} ({known.get('os_platform')})",
        "new_ip": client_ip,
        "new_hostname": hostname,
        "new_os": f"{os_platform} ({cpu_arch})",
        "new_fingerprint": fp_clean,
        "created_at": now,
        "resolved": False,
    }
    db["alerts"].insert(0, alert)
    _save_db(db)
    _send_webhook_alert(db["settings"].get("notify_webhook_url", ""), alert)
    return False, {
        "error": (
            f"New laptop detected ({hostname}, IP {client_ip}). Access blocked to prevent license sharing "
            "— owner has been notified in the Admin Panel."
        ),
        "alert_id": alert["alert_id"],
    }


def _sync_unlocked_templates_into_studio(
    template_ids: List[str],
    license_key: str = "",
    fingerprint: str = "",
    template_defs: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    """Seals backend-delivered templates to hardware AES-256-GCM vault (or syncs dev JSON)."""
    from .template_studio import _is_sealed_runtime, seal_unlocked_templates_for_buyer
    defs = [dict(d) for d in (template_defs or []) if isinstance(d, dict) and d.get("id")]
    if not defs:
        for tid in (template_ids or []):
            if tid in UNLOCKABLE_TEMPLATES:
                defs.append(dict(UNLOCKABLE_TEMPLATES[tid]))
    if _is_sealed_runtime() or (license_key and fingerprint):
        names = seal_unlocked_templates_for_buyer(defs, license_key or "LOCAL_DEV", fingerprint)
        if _is_sealed_runtime():
            return names
    current = list_templates()
    existing_ids = {t.get("id") for t in current}
    names: List[str] = []
    dirty = False
    for tpl_def in defs:
        tid = tpl_def["id"]
        names.append(tpl_def.get("name", tid))
        if tid not in existing_ids:
            current.append(dict(tpl_def))
            existing_ids.add(tid)
            dirty = True
    if dirty:
        _save_templates_file(current)
    return names


def admin_dashboard_snapshot() -> Dict[str, Any]:
    db = _load_db()
    all_tpls: Dict[str, Dict[str, Any]] = {}
    for k, v in UNLOCKABLE_TEMPLATES.items():
        all_tpls[k] = {
            "id": k,
            "name": v.get("name", k),
            "template_type": v.get("template_type", "movie_review"),
            "language": v.get("language", "te"),
            "description": v.get("description", ""),
        }
    for t in list_templates():
        tid = t.get("id")
        if tid:
            all_tpls.setdefault(tid, {
                "id": tid,
                "name": t.get("name", tid),
                "template_type": t.get("template_type", "custom"),
                "language": t.get("language", "te"),
                "description": t.get("description", ""),
            })
    return {
        "admin_auth": {
            "current_code": db["admin_auth"]["current_code"],
            "rotated_at": db["admin_auth"].get("rotated_at"),
            "rotations_count": db["admin_auth"].get("rotations_count", 0),
        },
        "settings": db.get("settings", {}),
        "accounts": db.get("accounts", []),
        "alerts": db.get("alerts", [])[:80],
        "available_templates": list(all_tpls.values()),
    }


def admin_update_account_templates(
    account_id: str,
    unlocked_templates: List[str],
    mode: str = "replace",
) -> Optional[Dict[str, Any]]:
    """Assigns, grants (+add), or removes unlocked template IDs on an existing buyer account."""
    db = _load_db()
    clean_ids = [str(tid).strip() for tid in (unlocked_templates or []) if str(tid).strip()]
    m = (mode or "replace").strip().lower()
    for acc in db["accounts"]:
        if acc.get("account_id") == account_id:
            existing = list(acc.get("unlocked_templates") or [])
            if m == "add":
                for tid in clean_ids:
                    if tid not in existing:
                        existing.append(tid)
                acc["unlocked_templates"] = existing
            elif m == "remove":
                rem = set(clean_ids)
                acc["unlocked_templates"] = [t for t in existing if t not in rem]
            else:
                acc["unlocked_templates"] = clean_ids
            _save_db(db)
            return acc
    return None


def record_license_usage(
    license_key: str,
    fingerprint: str = "",
    client_ip: str = "",
    delta_seconds: int = 0,
    rendered: bool = False,
) -> Dict[str, Any]:
    """Logs active app usage duration & render count while verifying revocation/block status."""
    key_clean = (license_key or "").strip().upper()
    if not key_clean:
        return {"active": False, "revoked": True, "reason": "Missing license key."}
    db = _load_db()
    now = int(time.time())
    for acc in db["accounts"]:
        if str(acc.get("license_key") or "").upper() == key_clean:
            if acc.get("revoked"):
                return {"active": False, "revoked": True, "reason": "License revoked or suspended by administrator."}
            if fingerprint:
                for dev in acc.get("devices", []):
                    if dev.get("fingerprint") == fingerprint and dev.get("status") == "blocked":
                        return {"active": False, "revoked": True, "device_blocked": True, "reason": "This device has been blocked by administrator."}
            acc["last_seen_at"] = now
            if client_ip:
                acc["last_ip"] = client_ip
            if delta_seconds > 0:
                acc["usage_seconds"] = int(acc.get("usage_seconds") or 0) + min(int(delta_seconds), 600)
            if rendered:
                acc["render_count"] = int(acc.get("render_count") or 0) + 1
            if fingerprint:
                for dev in acc.get("devices", []):
                    if dev.get("fingerprint") == fingerprint:
                        dev["last_seen"] = now
                        if client_ip:
                            dev["last_ip"] = client_ip
            _save_db(db)
            unlocked_ids = acc.get("unlocked_templates", [])
            cat = fetch_backend_template_catalog(db)
            defs = [cat[tid] for tid in unlocked_ids if tid in cat]
            return {
                "active": True,
                "revoked": False,
                "usage_seconds": acc.get("usage_seconds", 0),
                "render_count": acc.get("render_count", 0),
                "unlocked_templates": unlocked_ids,
                "unlocked_template_defs": defs,
            }
    return {"active": True, "revoked": False}


def check_license_revocation_status(license_key: str, fingerprint: str = "") -> Dict[str, Any]:
    """Checks live revocation & device-block state for fail-open/revocation enforcement."""
    key_clean = (license_key or "").strip().upper()
    if not key_clean:
        return {"active": False, "revoked": True, "device_blocked": False, "reason": "Missing license key."}
    db = _load_db()
    for acc in db["accounts"]:
        if str(acc.get("license_key") or "").upper() == key_clean:
            if acc.get("revoked"):
                return {
                    "active": False,
                    "revoked": True,
                    "device_blocked": False,
                    "reason": "License revoked or suspended by administrator.",
                }
            if fingerprint:
                for dev in acc.get("devices", []):
                    if dev.get("fingerprint") == fingerprint and dev.get("status") == "blocked":
                        return {
                            "active": False,
                            "revoked": True,
                            "device_blocked": True,
                            "reason": "This device has been blocked by administrator.",
                        }
            unlocked_ids = acc.get("unlocked_templates", [])
            cat = fetch_backend_template_catalog(db)
            defs = [cat[tid] for tid in unlocked_ids if tid in cat]
            return {
                "active": True,
                "revoked": False,
                "device_blocked": False,
                "unlocked_templates": unlocked_ids,
                "unlocked_template_defs": defs,
            }
    return {"active": True, "revoked": False, "device_blocked": False, "reason": "Offline/standalone key"}


def admin_approve_or_block_device(account_id: str, fingerprint: str, action: str) -> bool:
    db = _load_db()
    for acc in db["accounts"]:
        if acc.get("account_id") == account_id:
            for dev in acc.get("devices", []):
                if dev.get("fingerprint") == fingerprint:
                    dev["status"] = "approved" if action == "approve" else "blocked"
                    if action == "approve":
                        approved_cnt = sum(1 for d in acc["devices"] if d.get("status") == "approved")
                        acc["max_devices"] = max(acc.get("max_devices", 1), approved_cnt)
            for alt in db["alerts"]:
                if alt.get("account_id") == account_id and alt.get("new_fingerprint") == fingerprint:
                    alt["resolved"] = True
            _save_db(db)
            return True
    return False


def admin_toggle_revoke(account_id: str, revoked: bool) -> bool:
    db = _load_db()
    for acc in db["accounts"]:
        if acc.get("account_id") == account_id:
            acc["revoked"] = bool(revoked)
            _save_db(db)
            return True
    return False


def admin_update_settings(
    notify_webhook_url: Optional[str] = None,
    release_urls: Optional[Dict[str, str]] = None,
    app_version: Optional[str] = None,
    release_notes: Optional[str] = None,
    github_repo: Optional[str] = None,
    github_branch: Optional[str] = None,
    private_templates_url: Optional[str] = None,
) -> Dict[str, Any]:
    db = _load_db()
    st = db.setdefault("settings", {})
    if notify_webhook_url is not None:
        st["notify_webhook_url"] = notify_webhook_url.strip()
    if app_version is not None and app_version.strip():
        st["app_version"] = app_version.strip()[:24]
    if release_notes is not None:
        st["release_notes"] = release_notes.strip()[:300]
    if github_repo is not None:
        st["github_repo"] = github_repo.strip().strip("/").removeprefix("https://github.com/").removesuffix(".git")
    if github_branch is not None and github_branch.strip():
        st["github_branch"] = github_branch.strip()[:80]
    if private_templates_url is not None:
        st["private_templates_url"] = private_templates_url.strip()
    if isinstance(release_urls, dict):
        ru = st.setdefault("release_urls", {})
        for k in ("macos", "windows", "linux"):
            if k in release_urls:
                ru[k] = str(release_urls[k] or "").strip()
    _save_db(db)
    return st
