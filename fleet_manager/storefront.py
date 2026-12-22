"""
CineCut Template Marketplace & Cross-Platform Licensing Engine.
Manages purchasable flagship video templates (Troll Movie Review + Serious Movie Recap),
instant license key issuance, exportable JSON template packs, and desktop installer downloads.
"""

import hashlib
import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional

from .template_studio import DEFAULT_TEMPLATES, UNLOCKABLE_TEMPLATES, list_templates, create_template
from .admin_licensing import (
    create_licensed_account,
    verify_and_bind_device,
    admin_dashboard_snapshot,
)

CATALOG_FILE = os.path.abspath(os.path.join("data", "store_catalog.json"))
ORDERS_FILE = os.path.abspath(os.path.join("data", "store_orders.json"))
LICENSES_FILE = os.path.abspath(os.path.join("data", "activated_licenses.json"))
LICENSES_VAULT_FILE = os.path.abspath(os.path.join("data", "activated_licenses.enc"))
RELEASES_DIR = os.path.abspath(os.path.join("dist", "releases"))


def save_buyer_license_record(act_data: Dict[str, Any], fingerprint: str = "") -> None:
    """Stores buyer license strictly inside hardware-bound AES-256-GCM vault (plaintext JSON only in dev)."""
    from .crypto_vault import get_local_hardware_id, seal_json_for_device, _LIC_MAGIC
    from .template_studio import _is_sealed_runtime
    fp = (fingerprint or get_local_hardware_id()).strip()
    seal_json_for_device(act_data, "LICENSE_STATE", fp, LICENSES_VAULT_FILE, magic=_LIC_MAGIC)
    if _is_sealed_runtime():
        if os.path.exists(LICENSES_FILE):
            try:
                os.remove(LICENSES_FILE)
            except OSError:
                pass
        return
    os.makedirs(os.path.dirname(LICENSES_FILE), exist_ok=True)
    with open(LICENSES_FILE, "w", encoding="utf-8") as lfp:
        json.dump(act_data, lfp, indent=2)


def load_buyer_license_record(fingerprint: str = "") -> Optional[Dict[str, Any]]:
    from .crypto_vault import get_local_hardware_id, unseal_json_for_device, _LIC_MAGIC
    from .template_studio import _is_sealed_runtime
    fp = (fingerprint or get_local_hardware_id()).strip()
    enc = unseal_json_for_device("LICENSE_STATE", fp, LICENSES_VAULT_FILE, magic=_LIC_MAGIC)
    if isinstance(enc, dict) and enc.get("license_key"):
        return enc
    if not _is_sealed_runtime() and os.path.exists(LICENSES_FILE):
        try:
            d = json.load(open(LICENSES_FILE, "r", encoding="utf-8"))
            if isinstance(d, dict) and d.get("license_key"):
                return d
        except Exception:
            pass
    return None


def clear_buyer_license_record() -> None:
    from .template_studio import TEMPLATES_VAULT_FILE
    for p in (LICENSES_VAULT_FILE, LICENSES_FILE, TEMPLATES_VAULT_FILE):
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass

DEFAULT_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "pack_troll_review",
        "slug": "troll-movie-review-pro",
        "badge": "TEMPLATE 01",
        "name": "Troll Movie Review Pro (60s Dialogue Only)",
        "tagline": "AI frame-by-frame review cutter with trailer cutaways, neural BG removal & meme vault.",
        "description": (
            "Drop your raw movie review + trailer link and let CineCut AI condense the best lines into a tight 60-second "
            "short with neural face/bust cutout or chroma key, emotion-matched Telugu/Hindi memes, and clean dialogue-only mix."
        ),
        "template_ids": ["tpl_movie_review_troll"],
        "price_usd": 19,
        "price_inr": 799,
        "languages": ["Telugu", "Hindi", "Tamil", "English"],
        "aspect_ratios": ["9:16", "1:1", "16:9"],
        "highlights": [
            "Hook -> Intro -> Trailer Cutaways + Meme Vault -> Outro workflow",
            "AI Face/Bust Background Removal + Auto Chroma Key",
            "Dialogue-Only Clean Audio (Zero unwanted BGM clash)",
            "Native & Romanized Telugu/Hindi/Tamil/English burned captions",
        ],
        "is_bundle": False,
        "status": "available",
    },
    {
        "id": "pack_serious_recap",
        "slug": "serious-movie-recap-studio",
        "badge": "TEMPLATE 02",
        "name": "Serious Movie Recap Studio (Part 1/2 + Cliffhanger)",
        "tagline": "Full-movie subtitle & visual analyzer, OCR title matcher, AI narrator & Subscribe bell cliffhanger.",
        "description": (
            "Feed any full-length movie and generate a 4-5 minute strictly serious story recap ending on a Part 1 cliffhanger. "
            "Automatically locates the movie title card via OCR, tracks moving characters, cuts between two speakers, speaks fast native Telugu/Hindi/English VO, and blurs into an animated Subscribe + Bell popup."
        ),
        "template_ids": ["tpl_movie_recap_telugu"],
        "price_usd": 29,
        "price_inr": 1199,
        "languages": ["Telugu", "Hindi", "Tamil", "English"],
        "aspect_ratios": ["9:16", "16:9"],
        "highlights": [
            "OCR Movie Title Screen finder synced to title announcement",
            "Frame-by-frame CineCut Vision moving character pan & 2-speaker cuts",
            "Fast realistic CineCut Neural Voiceover + synchronized Indic captions",
            "Progressive blur Cliffhanger with animated Subscribe & Ringing Bell UI",
        ],
        "is_bundle": False,
        "status": "available",
    },
    {
        "id": "pack_qwen_svg_studio",
        "slug": "qwen-svg-ai-motion-graphics",
        "badge": "TEMPLATE 03",
        "name": "Qwen-SVG AI Motion Graphics",
        "tagline": "1.5B SVG Harness synthesizing animated vector scenes, title posters, C-DCT CodeAudio & direct MP4 export.",
        "description": (
            "Generate pure XML-validated vector motion scenes, film posters, frosted glass title cards, "
            "and cyber bumpers powered by our Qwen2.5-1.5B SVG Harness with 6 visual aesthetics."
        ),
        "template_ids": ["tpl_qwen_svg_studio"],
        "price_usd": 19,
        "price_inr": 799,
        "languages": ["Telugu", "Hindi", "Tamil", "English"],
        "aspect_ratios": ["9:16", "1:1", "16:9"],
        "highlights": [
            "6 built-in vector aesthetics (Realistic Gradient, Noir, Frosted Glass, Anime Cel, Swiss, Cyber Neon)",
            "Unified Vision + Motion SMIL + Typography + C-DCT CodeAudio in pure SVG",
            "Live interactive stage + source inspector + one-click MP4 export",
        ],
        "is_bundle": False,
        "status": "available",
    },
    {
        "id": "pack_visualize_studio",
        "slug": "visualize-3d-explainer-studio",
        "badge": "TEMPLATE 04",
        "name": "Visualize Interactive 3D & Explainer Studio",
        "tagline": "Step-by-step interactive 3D physical CAD & Braun/Rams explanatory videos for any topic.",
        "description": (
            "Explore 7 built-in 3D CAD cutaways (Turbofan, Raptor, EUV, Mechazilla, eVTOL, Rubin NVL72, Roadster) "
            "or synthesize custom Engine C diagrams from any prompt and export synchronized MP4 lessons."
        ),
        "template_ids": ["tpl_visualize_studio"],
        "price_usd": 19,
        "price_inr": 799,
        "languages": ["English", "Telugu", "Hindi", "Tamil"],
        "aspect_ratios": ["16:9", "9:16", "1:1"],
        "highlights": [
            "7 interactive 3D WebGL CAD engineering lessons included offline",
            "Custom topic Engine C tactile diagram synthesizer powered by Wikipedia + LLM",
            "Automated step-by-step MP4 video capture in dark or light drafting themes",
        ],
        "is_bundle": False,
        "status": "available",
    },
    {
        "id": "pack_creator_bundle",
        "slug": "cinecut-creator-bundle",
        "badge": "ALL-ACCESS BUNDLE",
        "name": "CineCut Pro All-Template Bundle",
        "tagline": "Unlock Troll Movie Review Pro + Serious Movie Recap Studio + Qwen-SVG + Visualize 3D Studio.",
        "description": (
            "Includes full commercial template packs for all flagship workflows plus future seasonal template drops and "
            "offline desktop rendering for macOS, Windows, and Linux."
        ),
        "template_ids": ["tpl_movie_review_troll", "tpl_movie_recap_telugu", "tpl_qwen_svg_studio", "tpl_visualize_studio"],
        "price_usd": 39,
        "price_inr": 1499,
        "languages": ["Telugu", "Hindi", "Tamil", "English"],
        "aspect_ratios": ["9:16", "1:1", "16:9"],
        "highlights": [
            "Both Troll Review (60s) & Serious Movie Recap (4-5m Part 1/2) packs",
            "Offline Cross-Platform App license (macOS, Windows, Linux)",
            "Multi-language Kohinoor Telugu & Devanagari subtitle engine",
            "Instant JSON template export & 1-click desktop import",
        ],
        "is_bundle": True,
        "status": "available",
    },
]


def _ensure_catalog() -> List[Dict[str, Any]]:
    os.makedirs(os.path.dirname(CATALOG_FILE), exist_ok=True)
    if not os.path.exists(CATALOG_FILE):
        with open(CATALOG_FILE, "w", encoding="utf-8") as fp:
            json.dump(DEFAULT_CATALOG, fp, indent=2, ensure_ascii=False)
        return [dict(x) for x in DEFAULT_CATALOG]
    try:
        with open(CATALOG_FILE, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        if isinstance(data, list) and data:
            return data
    except Exception:
        pass
    return [dict(x) for x in DEFAULT_CATALOG]


def list_store_products() -> List[Dict[str, Any]]:
    return _ensure_catalog()


def _load_orders() -> List[Dict[str, Any]]:
    os.makedirs(os.path.dirname(ORDERS_FILE), exist_ok=True)
    if not os.path.exists(ORDERS_FILE):
        return []
    try:
        with open(ORDERS_FILE, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_orders(orders: List[Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(ORDERS_FILE), exist_ok=True)
    with open(ORDERS_FILE, "w", encoding="utf-8") as fp:
        json.dump(orders, fp, indent=2, ensure_ascii=False)


def _generate_license_key(order_id: str, email: str) -> str:
    digest = hashlib.sha256(f"{order_id}:{email}:slumart-cinecut".encode("utf-8")).hexdigest().upper()
    return f"CCUT-{digest[:4]}-{digest[4:8]}-{digest[8:12]}"


def create_store_order(
    product_ids: List[str],
    buyer_name: str,
    buyer_email: str,
    currency: str = "USD",
) -> Dict[str, Any]:
    catalog = {p["id"]: p for p in _ensure_catalog()}
    chosen = [catalog[pid] for pid in product_ids if pid in catalog]
    if not chosen:
        raise ValueError("No valid template pack selected.")

    cur = "INR" if str(currency or "USD").upper() == "INR" else "USD"
    price_key = "price_inr" if cur == "INR" else "price_usd"
    total_amount = sum(int(p[price_key]) for p in chosen)

    unlocked_tpl_ids: List[str] = []
    for p in chosen:
        for tid in p.get("template_ids", []):
            if tid not in unlocked_tpl_ids:
                unlocked_tpl_ids.append(tid)

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    email_clean = (buyer_email or "creator@cinecut.studio").strip().lower()
    license_key = _generate_license_key(order_id, email_clean)

    order = {
        "order_id": order_id,
        "license_key": license_key,
        "buyer_name": (buyer_name or "Creator").strip()[:80],
        "buyer_email": email_clean[:120],
        "product_ids": [p["id"] for p in chosen],
        "product_names": [p["name"] for p in chosen],
        "template_ids": unlocked_tpl_ids,
        "currency": cur,
        "total_amount": total_amount,
        "status": "paid",
        "created_at": int(time.time()),
    }

    # Sync licensed account into Admin Licensing Registry (hardware fingerprint + rotating 10-digit OTP)
    acc = create_licensed_account(
        name=order["buyer_name"],
        email=order["buyer_email"],
        unlocked_templates=unlocked_tpl_ids,
        max_devices=1,
        notes=f"Store Order {order_id}",
    )
    order["license_key"] = acc["license_key"]
    order["one_time_pin_10"] = acc.get("one_time_pin_10")

    orders = _load_orders()
    orders.insert(0, order)
    _save_orders(orders)
    return order


def get_order_by_license(license_key: str) -> Optional[Dict[str, Any]]:
    key_clean = (license_key or "").strip().upper()
    if not key_clean:
        return None
    for ord_rec in _load_orders():
        if str(ord_rec.get("license_key", "")).upper() == key_clean:
            return ord_rec
    return None


def export_template_pack_payload(license_key: str) -> Optional[Dict[str, Any]]:
    order = get_order_by_license(license_key)
    all_tpls = {**UNLOCKABLE_TEMPLATES, **{t["id"]: t for t in list_templates()}}
    if order:
        tids = order.get("template_ids", [])
        return {
            "pack_format": "cinecut_template_pack_v1",
            "license_key": order["license_key"],
            "order_id": order["order_id"],
            "issued_to": order["buyer_email"],
            "templates": [all_tpls[tid] for tid in tids if tid in all_tpls],
        }
    snap = admin_dashboard_snapshot()
    for acc in snap.get("accounts", []):
        if str(acc.get("license_key", "")).upper() == (license_key or "").strip().upper():
            return {
                "pack_format": "cinecut_template_pack_v1",
                "license_key": acc["license_key"],
                "order_id": acc["account_id"],
                "issued_to": acc["email"],
                "templates": [all_tpls[tid] for tid in acc.get("unlocked_templates", []) if tid in all_tpls],
            }
    return None


def activate_license_in_studio(
    license_key: str,
    fingerprint: str = "",
    client_ip: str = "127.0.0.1",
    hostname: str = "Local Client",
    os_platform: str = "Web/Desktop",
    cpu_arch: str = "x64",
    expected_name: str = "",
) -> Dict[str, Any]:
    ok, res = verify_and_bind_device(
        license_key_or_pin=license_key,
        fingerprint=fingerprint,
        client_ip=client_ip,
        hostname=hostname,
        os_platform=os_platform,
        cpu_arch=cpu_arch,
        expected_name=expected_name,
    )
    if not ok:
        raise ValueError(res.get("error") or "License verification failed.")

    all_tpls = {**UNLOCKABLE_TEMPLATES, **{t["id"]: t for t in list_templates()}}
    imported_names = [all_tpls[tid]["name"] for tid in res.get("unlocked_templates", []) if tid in all_tpls]

    act_data = {
        "license_key": res["license_key"],
        "account_name": res.get("account_name"),
        "fingerprint": fingerprint,
        "offline_token": res.get("offline_token"),
        "activated_at": int(time.time()),
    }
    save_buyer_license_record(act_data, fingerprint=fingerprint)
    return {
        "status": "activated",
        "order_id": res["license_key"],
        "templates": imported_names,
        "unlocked_template_defs": res.get("unlocked_template_defs") or [],
        "offline_token": res.get("offline_token"),
    }


def get_release_manifest() -> List[Dict[str, Any]]:
    os.makedirs(RELEASES_DIR, exist_ok=True)
    specs = [
        {
            "platform": "macos",
            "label": "macOS (Apple Silicon & Intel)",
            "filename": "CineCut-Studio-macOS.zip",
            "requirements": "macOS 12+ • Python 3.10+ & FFmpeg",
        },
        {
            "platform": "windows",
            "label": "Windows 10 / 11 (x64)",
            "filename": "CineCut-Studio-Windows-Setup.exe",
            "requirements": "Windows 10/11 64-bit • Self-Contained Installer",
        },
        {
            "platform": "linux",
            "label": "Linux (x64 App Bundle)",
            "filename": "CineCut-Studio-Linux.tar.gz",
            "requirements": "Ubuntu / Debian / Fedora • Python 3.10+ & FFmpeg",
        },
    ]
    snap = admin_dashboard_snapshot()
    st = snap.get("settings") or {}
    remote_urls = st.get("release_urls") or {}
    gh_repo = str(st.get("github_repo") or "Danaemisdan/AI-editor").strip().strip("/")
    out: List[Dict[str, Any]] = []
    for s in specs:
        fpath = os.path.join(RELEASES_DIR, s["filename"])
        exists = os.path.isfile(fpath)
        remote = str(remote_urls.get(s["platform"]) or "").strip()
        gh_dl = f"https://github.com/{gh_repo}/releases/latest/download/{s['filename']}" if gh_repo else ""
        size_mb = round(os.path.getsize(fpath) / (1024 * 1024), 2) if exists else 0.0
        dl_url = remote if remote else (f"/api/store/download-app/{s['platform']}" if exists else (gh_dl or f"/api/store/download-app/{s['platform']}"))
        out.append({
            **s,
            "available": bool(exists or remote or gh_dl),
            "size_mb": size_mb,
            "download_url": dl_url,
        })
    return out
