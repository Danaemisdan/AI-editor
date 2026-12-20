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
import subprocess
import threading
import time
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .template_studio import UNLOCKABLE_TEMPLATES, list_templates, _save_templates_file

logger = logging.getLogger("admin_licensing")

LICENSING_DB_FILE = os.path.abspath(os.path.join("data", "licensing_db.json"))
ADMIN_DIR = os.path.abspath("admin")
ADMIN_CODE_FILE = os.path.join(ADMIN_DIR, "admin_current_code.txt")
LOGS_ADMIN_CODE_FILE = os.path.abspath(os.path.join("logs", "admin_current_code.txt"))
OWNER_LOCK_FILE = os.path.join(ADMIN_DIR, "owner_laptop_lock.json")


def _get_owner_motherboard_id() -> str:
    """Reads ONLY immutable motherboard hardware UUID + OS/arch (ignores volatile MAC/DNS/hostname)."""
    import platform
    env_fp = os.environ.get("CINECUT_HW_FINGERPRINT", "").strip()
    if env_fp:
        return env_fp
    mid = ""
    try:
        import sys
        if sys.platform == "darwin":
            out = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                text=True, stderr=subprocess.DEVNULL,
            )
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    mid = line.split('"')[-2].strip()
                    break
        elif sys.platform.startswith("win"):
            out = subprocess.check_output(
                ["reg", "query", r"HKLM\SOFTWARE\Microsoft\Cryptography", "/v", "MachineGuid"],
                text=True, stderr=subprocess.DEVNULL,
            )
            mid = out.strip().split()[-1]
        elif os.path.exists("/etc/machine-id"):
            with open("/etc/machine-id", "r", encoding="utf-8") as fp:
                mid = fp.read().strip()
    except Exception:
        pass
    raw = "|".join([
        "cinecut-owner-mobo",
        mid or os.uname().nodename,
        platform.system(),
        platform.machine(),
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def enforce_owner_local_laptop(client_ip: str = "127.0.0.1") -> None:
    """Pins local Owner Admin strictly to loopback AND this laptop's motherboard hardware UUID."""
    ip_clean = (client_ip or "").strip().lower()
    if ip_clean not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise PermissionError("Local Owner Admin is restricted to 127.0.0.1 loopback only.")
    cur_hw = _get_owner_motherboard_id()
    os.makedirs(os.path.dirname(OWNER_LOCK_FILE), exist_ok=True)
    if not os.path.exists(OWNER_LOCK_FILE):
        with open(OWNER_LOCK_FILE, "w", encoding="utf-8") as fp:
            json.dump({"owner_mobo_hash": cur_hw, "pinned_at": int(time.time())}, fp, indent=2)
        try:
            os.chmod(OWNER_LOCK_FILE, 0o600)
        except OSError:
            pass
        return
    try:
        lock_doc = json.load(open(OWNER_LOCK_FILE, "r", encoding="utf-8"))
        pinned = lock_doc.get("owner_mobo_hash", "")
    except Exception:
        pinned = ""
    if not pinned:
        with open(OWNER_LOCK_FILE, "w", encoding="utf-8") as fp:
            json.dump({"owner_mobo_hash": cur_hw, "pinned_at": int(time.time())}, fp, indent=2)
        return
    if not secrets.compare_digest(pinned, cur_hw):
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
    for p in (ADMIN_CODE_FILE, LOGS_ADMIN_CODE_FILE):
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fp:
                fp.write(f"{code}\n")
            os.chmod(p, 0o600)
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
            if not os.path.exists(ADMIN_CODE_FILE) or not os.path.exists(LOGS_ADMIN_CODE_FILE):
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
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json", "User-Agent": "CineCut-Backend/1.0"})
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


def _d1_dir() -> str:
    return os.path.abspath("cloudflare_free_host")


def _d1_is_configured() -> bool:
    toml_p = os.path.join(_d1_dir(), "wrangler.toml")
    if not os.path.exists(toml_p):
        return False
    try:
        txt = open(toml_p, "r", encoding="utf-8").read()
        return ("database_id" in txt) and ("REPLACE_WITH_YOUR_D1_DATABASE_ID" not in txt)
    except Exception:
        return False


def _sql_s(val: Any) -> str:
    return "'" + str(val or "").replace("\x00", "").replace("'", "''") + "'"


def _run_d1_sql_batch(sql_stmt: str) -> Optional[List[List[Dict[str, Any]]]]:
    """Executes one or more semicolon-separated SQL statements against remote D1 in a single CLI call."""
    if not _d1_is_configured():
        return None
    d1_dir = _d1_dir()
    try:
        local_bin = os.path.join(d1_dir, "node_modules", ".bin", "wrangler.cmd" if os.name == "nt" else "wrangler")
        cmd = [local_bin] if os.path.exists(local_bin) else ["npx", "--yes", "wrangler"]
        cmd.extend(["d1", "execute", "cinecut_licensing", "--remote", "-y", "--command", sql_stmt.strip(), "--json"])
        out = subprocess.check_output(
            cmd,
            cwd=d1_dir,
            stderr=subprocess.DEVNULL,
            timeout=15,
            text=True,
        )
        json_start = out.find("[")
        if json_start == -1:
            json_start = out.find("{")
        if json_start > 0:
            out = out[json_start:]
        parsed = json.loads(out)
        if isinstance(parsed, list):
            return [list(item.get("results") or []) if isinstance(item, dict) else [] for item in parsed]
        if isinstance(parsed, dict):
            return [list(parsed.get("results") or [])]
        return []
    except Exception as exc:
        logger.debug(f"Cloudflare D1 sync skipped: {exc}")
        return None


def _run_d1_sql(sql_stmt: str) -> Optional[List[Dict[str, Any]]]:
    """Runs SQL directly against remote Cloudflare D1 using local authenticated Wrangler."""
    batches = _run_d1_sql_batch(sql_stmt)
    if batches is None:
        return None
    return batches[0] if batches else []


def _sync_account_to_d1(acc: Dict[str, Any]) -> bool:
    sql = (
        "INSERT INTO accounts (account_id, name, email, license_key, one_time_pin_10, unlocked_templates, max_devices, revoked, usage_seconds, render_count, notes, created_at) "
        f"VALUES ({_sql_s(acc['account_id'])}, {_sql_s(acc['name'])}, {_sql_s(acc['email'])}, {_sql_s(acc['license_key'])}, "
        f"{_sql_s(acc['one_time_pin_10'])}, {_sql_s(json.dumps(acc.get('unlocked_templates') or []))}, "
        f"{int(acc.get('max_devices', 1))}, {1 if acc.get('revoked') else 0}, "
        f"{int(acc.get('usage_seconds', 0))}, {int(acc.get('render_count', 0))}, {_sql_s(acc.get('notes', 'Local Admin'))}, {int(acc.get('created_at') or int(time.time()))}) "
        "ON CONFLICT(account_id) DO UPDATE SET "
        "name=excluded.name, email=excluded.email, one_time_pin_10=excluded.one_time_pin_10, "
        "unlocked_templates=excluded.unlocked_templates, max_devices=excluded.max_devices, revoked=excluded.revoked;"
    )
    return _run_d1_sql(sql) is not None


_D1_LOCK = threading.Lock()
_D1_STATE: Dict[str, Any] = {
    "last_sync_ts": 0.0,
    "cloud_synced": False,
    "syncing": False,
    "cloud_admin_code": "",
}


def _pull_d1_into_db(db: Dict[str, Any]) -> bool:
    """Pulls live accounts, devices, and alerts from Cloudflare D1 in one batched CLI call."""
    if not _d1_is_configured():
        return False
    batches = _run_d1_sql_batch(
        "SELECT * FROM accounts ORDER BY created_at DESC LIMIT 200; "
        "SELECT * FROM devices; "
        "SELECT * FROM alerts ORDER BY created_at DESC LIMIT 80; "
        "SELECT current_code FROM admin_auth WHERE id = 1;"
    )
    if not batches:
        return False
    accs_raw = batches[0] if len(batches) > 0 else []
    devs_raw = batches[1] if len(batches) > 1 else []
    alerts_raw = batches[2] if len(batches) > 2 else []
    auth_rows = batches[3] if len(batches) > 3 else []

    local_by_id = {a.get("account_id"): a for a in db.get("accounts", []) if a.get("account_id")}
    merged_accounts: List[Dict[str, Any]] = []
    seen_ids = set()
    for r in accs_raw:
        aid = r.get("account_id")
        if not aid:
            continue
        seen_ids.add(aid)
        try:
            ut = json.loads(r.get("unlocked_templates") or "[]")
        except Exception:
            ut = []
        devs = [
            {
                "fingerprint": d.get("fingerprint", ""),
                "hostname": d.get("hostname", ""),
                "os_platform": d.get("os_platform", ""),
                "cpu_arch": d.get("cpu_arch", ""),
                "first_ip": d.get("first_ip", ""),
                "last_ip": d.get("last_ip", ""),
                "first_seen": int(d.get("first_seen") or 0),
                "last_seen": int(d.get("last_seen") or 0),
                "status": d.get("status", "approved"),
            }
            for d in devs_raw if d.get("account_id") == aid
        ]
        merged_accounts.append({
            "account_id": aid,
            "name": r.get("name", ""),
            "email": r.get("email", ""),
            "license_key": r.get("license_key", ""),
            "one_time_pin_10": r.get("one_time_pin_10", ""),
            "unlocked_templates": ut,
            "max_devices": int(r.get("max_devices") or 1),
            "devices": devs,
            "revoked": bool(r.get("revoked")),
            "notes": r.get("notes", ""),
            "created_at": int(r.get("created_at") or 0),
            "last_seen_at": r.get("last_seen_at"),
            "last_ip": r.get("last_ip"),
            "usage_seconds": int(r.get("usage_seconds") or 0),
            "render_count": int(r.get("render_count") or 0),
        })
    for aid, loc in local_by_id.items():
        if aid not in seen_ids:
            merged_accounts.append(loc)

    db["accounts"] = merged_accounts
    if alerts_raw:
        db["alerts"] = [
            {
                "alert_id": a.get("alert_id", ""),
                "severity": a.get("severity", "info"),
                "type": a.get("type", ""),
                "account_id": a.get("account_id", ""),
                "account_name": a.get("account_name", ""),
                "email": a.get("email", ""),
                "license_key": a.get("license_key", ""),
                "old_ip": a.get("old_ip", "-"),
                "known_device": a.get("known_device", "-"),
                "new_ip": a.get("new_ip", ""),
                "new_hostname": a.get("new_hostname", ""),
                "new_os": a.get("new_os", ""),
                "new_fingerprint": a.get("new_fingerprint", ""),
                "created_at": int(a.get("created_at") or 0),
                "resolved": bool(a.get("resolved")),
            }
            for a in alerts_raw
        ]
    _save_db(db)
    cloud_code = str(auth_rows[0].get("current_code") or "") if auth_rows else ""
    if cloud_code:
        db["_cloud_admin_code"] = cloud_code
    with _D1_LOCK:
        _D1_STATE["last_sync_ts"] = time.time()
        _D1_STATE["cloud_synced"] = True
        if cloud_code:
            _D1_STATE["cloud_admin_code"] = cloud_code
    return True


def _trigger_background_d1_sync() -> None:
    if not _d1_is_configured():
        return
    with _D1_LOCK:
        if _D1_STATE["syncing"]:
            return
        _D1_STATE["syncing"] = True

    def _worker() -> None:
        try:
            db_fresh = _load_db()
            _pull_d1_into_db(db_fresh)
        except Exception as exc:
            logger.debug(f"Background D1 sync error: {exc}")
        finally:
            with _D1_LOCK:
                _D1_STATE["syncing"] = False

    threading.Thread(target=_worker, daemon=True, name="admin-d1-sync").start()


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
                _sync_account_to_d1(acc)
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
    _sync_account_to_d1(acc)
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


def admin_dashboard_snapshot(sync_cloud: bool = False) -> Dict[str, Any]:
    db = _load_db()
    if sync_cloud:
        cloud_synced = _pull_d1_into_db(db)
        cloud_syncing = False
    else:
        with _D1_LOCK:
            age = time.time() - float(_D1_STATE.get("last_sync_ts") or 0.0)
            cloud_synced = bool(_D1_STATE.get("cloud_synced"))
            cloud_syncing = bool(_D1_STATE.get("syncing"))
        if _d1_is_configured() and age > 20.0:
            _trigger_background_d1_sync()
            with _D1_LOCK:
                cloud_syncing = bool(_D1_STATE.get("syncing"))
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
    with _D1_LOCK:
        cached_cloud_code = str(_D1_STATE.get("cloud_admin_code") or "")
    return {
        "admin_auth": {
            "current_code": db["admin_auth"]["current_code"],
            "cloud_admin_code": db.get("_cloud_admin_code") or cached_cloud_code,
            "cloud_synced": cloud_synced,
            "cloud_syncing": cloud_syncing,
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
            _sync_account_to_d1(acc)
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
            new_st = "approved" if action == "approve" else "blocked"
            _run_d1_sql(
                f"UPDATE devices SET status = {_sql_s(new_st)} WHERE account_id = {_sql_s(account_id)} AND fingerprint = {_sql_s(fingerprint)}; "
                f"UPDATE alerts SET resolved = 1 WHERE account_id = {_sql_s(account_id)} AND new_fingerprint = {_sql_s(fingerprint)};"
            )
            return True
    return False


def admin_toggle_revoke(account_id: str, revoked: bool) -> bool:
    db = _load_db()
    for acc in db["accounts"]:
        if acc.get("account_id") == account_id:
            acc["revoked"] = bool(revoked)
            _save_db(db)
            _run_d1_sql(f"UPDATE accounts SET revoked = {1 if revoked else 0} WHERE account_id = {_sql_s(account_id)};")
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
    ru = st.get("release_urls") or {}
    _run_d1_sql(
        "UPDATE settings SET "
        f"github_repo = {_sql_s(st.get('github_repo', 'Danaemisdan/AI-editor'))}, "
        f"github_branch = {_sql_s(st.get('github_branch', 'main'))}, "
        f"private_templates_url = {_sql_s(st.get('private_templates_url', ''))}, "
        f"app_version = {_sql_s(st.get('app_version', '1.0.0'))}, "
        f"release_notes = {_sql_s(st.get('release_notes', ''))}, "
        f"notify_webhook_url = {_sql_s(st.get('notify_webhook_url', ''))}, "
        f"url_macos = {_sql_s(ru.get('macos', ''))}, "
        f"url_windows = {_sql_s(ru.get('windows', ''))}, "
        f"url_linux = {_sql_s(ru.get('linux', ''))} "
        "WHERE id = 1;"
    )
    return st
