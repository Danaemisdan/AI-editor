#!/usr/bin/env python3
"""
CineCut Source Code Protector & Sealed AES-256-GCM Packager.
Produces completely unreadable buyer releases:
1. Strips plaintext DEFAULT_TEMPLATES / UNLOCKABLE_TEMPLATES out of `template_studio`
   so ZERO templates exist on disk until unlocked by the backend for a valid device + key.
2. Physically excludes Owner Admin (`admin_page`, `admin_server`, `admin_licensing` secrets)
   from buyer binaries, leaving zero admin login/keygen logic in client zips.
3. Compiles optimize=2 bytecode & encrypts ALL proprietary packages (`video_editor`,
   `fleet_manager`, `viral_scout`, `phone_poster`, plus `main_entry`) into one
   AES-256-GCM encrypted binary (`engine_core.bin`) with ZERO `.py` or `.pyc` module files.
"""

import compileall
import importlib.util
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DIST_PROTECTED = os.path.abspath("dist_protected")
PACKAGES_TO_PROTECT = ["video_editor", "fleet_manager", "viral_scout", "phone_poster"]
ASSETS_TO_COPY = ["assets", "public", "styles", "config.yaml", "requirements.txt"]


_BUYER_ADMIN_STUB = '''"""Inert buyer stub: Owner Admin excluded from client release."""
def enforce_owner_local_laptop(*a, **kw):
    raise PermissionError("Excluded from buyer distribution")
def validate_admin_token(*a, **kw): return False
def get_current_admin_code_for_banner(*a, **kw): return ""
def verify_and_rotate_admin_code(*a, **kw): return None
def admin_dashboard_snapshot(*a, **kw):
    return {"settings": {"app_version": "1.0.0", "github_repo": "Danaemisdan/AI-editor", "github_branch": "main", "release_urls": {}}, "accounts": [], "alerts": []}
def manual_rotate_admin_code(*a, **kw): raise PermissionError("Excluded")
def create_licensed_account(*a, **kw): raise PermissionError("Excluded")
def verify_and_bind_device(*a, **kw):
    return False, {"error": "Online license server required: configure license_server_url in desktop_app/config.json."}
def check_license_revocation_status(*a, **kw):
    return {"active": True, "revoked": False}
def record_license_usage(*a, **kw):
    return {"active": True, "revoked": False}
def admin_approve_or_block_device(*a, **kw): return False
def admin_toggle_revoke(*a, **kw): return False
def admin_update_account_templates(*a, **kw): return None
def admin_update_settings(*a, **kw): return {}
def _sync_unlocked_templates_into_studio(template_ids, license_key="", fingerprint="", template_defs=None):
    from .template_studio import seal_unlocked_templates_for_buyer
    if template_defs:
        return seal_unlocked_templates_for_buyer(template_defs, license_key, fingerprint)
    return []
'''

_BUYER_ADMIN_PAGE_STUB = '''def get_admin_panel_html(): return "Not Found"
'''

_SEALED_MAIN_STUB = '''#!/usr/bin/env python3
import os
import sys
_R = os.path.dirname(os.path.abspath(__file__))
if _R not in sys.path:
    sys.path.insert(0, _R)
import boot_vault
boot_vault.install_encrypted_import_hook(os.path.join(_R, "engine_core.bin"))
import main_entry
if __name__ == "__main__":
    main_entry.main()
'''


def _strip_builtin_templates_in_copy(ts_path: str) -> None:
    """Removes plaintext template definitions from buyer copy before encrypting into engine_core.bin."""
    txt = open(ts_path, "r", encoding="utf-8").read()
    txt = re.sub(
        r"DEFAULT_TEMPLATES:\s*List\[Dict\[str,\s*Any\]\]\s*=\s*\[\n.*?\n\]\n",
        "DEFAULT_TEMPLATES: List[Dict[str, Any]] = []\n",
        txt,
        count=1,
        flags=re.DOTALL,
    )
    txt = re.sub(
        r"UNLOCKABLE_TEMPLATES:\s*Dict\[str,\s*Dict\[str,\s*Any\]\]\s*=\s*\{.*?\}\n",
        "UNLOCKABLE_TEMPLATES: Dict[str, Dict[str, Any]] = {}\n",
        txt,
        count=1,
        flags=re.DOTALL,
    )
    with open(ts_path, "w", encoding="utf-8") as fp:
        fp.write(txt)


def build_protected_release(use_pyarmor: bool = False, sealed_buyer: bool = True):
    print("=" * 65)
    print("CINECUT SEALED AES-256-GCM RELEASE BUILDER")
    print("=" * 65)

    if os.path.exists(DIST_PROTECTED):
        shutil.rmtree(DIST_PROTECTED)
    os.makedirs(DIST_PROTECTED, exist_ok=True)

    seal_stage = os.path.abspath(os.path.join("temp", "_seal_build_src"))
    if os.path.exists(seal_stage):
        shutil.rmtree(seal_stage)
    os.makedirs(seal_stage, exist_ok=True)

    for pkg in PACKAGES_TO_PROTECT:
        shutil.copytree(os.path.abspath(pkg), os.path.join(seal_stage, pkg))
    shutil.copy2("main.py", os.path.join(seal_stage, "main_entry.py"))

    if sealed_buyer:
        # 1. Strip plaintext built-in templates completely from buyer binary
        ts_copy = os.path.join(seal_stage, "fleet_manager", "template_studio.py")
        if os.path.exists(ts_copy):
            _strip_builtin_templates_in_copy(ts_copy)
        # 2. Remove Owner Admin pages, servers, and DB/keygen logic completely
        for rel, stub in (
            ("admin_page.py", _BUYER_ADMIN_PAGE_STUB),
            ("admin_server.py", ""),
            ("admin_licensing.py", _BUYER_ADMIN_STUB),
        ):
            p = os.path.join(seal_stage, "fleet_manager", rel)
            if stub:
                with open(p, "w", encoding="utf-8") as fp:
                    fp.write(stub)
            elif os.path.exists(p):
                os.remove(p)

    # 3. Encrypt all proprietary Python modules + main_entry into AES-256-GCM `engine_core.bin`
    spec = importlib.util.spec_from_file_location("cinecut_crypto_vault", os.path.join(ROOT, "fleet_manager", "crypto_vault.py"))
    cv_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cv_mod)
    build_encrypted_code_vault = cv_mod.build_encrypted_code_vault
    _reconstruct_engine_key = cv_mod._reconstruct_engine_key
    _CODE_MAGIC = cv_mod._CODE_MAGIC

    pkg_paths = [os.path.join(seal_stage, p) for p in PACKAGES_TO_PROTECT]
    vault_out = os.path.join(DIST_PROTECTED, "engine_core.bin")
    count = build_encrypted_code_vault(pkg_paths, vault_out)
    # Also seal `main_entry` inside the same vault by reading entries directly via helper
    import io, marshal, zlib, secrets
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    blob = open(vault_out, "rb").read()
    entries = marshal.loads(zlib.decompress(AESGCM(_reconstruct_engine_key()).decrypt(blob[6:18], blob[18:], _CODE_MAGIC)))
    me_src = open(os.path.join(seal_stage, "main_entry.py"), "r", encoding="utf-8").read()
    entries["main_entry"] = {"is_pkg": False, "code": marshal.dumps(compile(me_src, "<sealed:main_entry>", "exec", optimize=2))}
    buf = io.BytesIO()
    marshal.dump(entries, buf)
    nonce = secrets.token_bytes(12)
    ct = AESGCM(_reconstruct_engine_key()).encrypt(nonce, zlib.compress(buf.getvalue(), level=9), _CODE_MAGIC)
    with open(vault_out, "wb") as f:
        f.write(_CODE_MAGIC + nonce + ct)
    count += 1
    shutil.rmtree(seal_stage, ignore_errors=True)
    print(f"[1/3] Sealed {count} proprietary modules into AES-256-GCM vault (engine_core.bin, ZERO .py/.pyc modules).")

    # 4. Write minimal compiled boot_vault.pyc + 6-line main.py shim
    shutil.copy2(os.path.join("fleet_manager", "crypto_vault.py"), os.path.join(DIST_PROTECTED, "boot_vault.py"))
    with open(os.path.join(DIST_PROTECTED, "main.py"), "w", encoding="utf-8") as fp:
        fp.write(_SEALED_MAIN_STUB)
    compileall.compile_file(os.path.join(DIST_PROTECTED, "boot_vault.py"), force=True, legacy=True, optimize=2)
    os.remove(os.path.join(DIST_PROTECTED, "boot_vault.py"))

    # 5. Copy static assets & configs ONLY (never data/editor_templates.json or logs/)
    print("[2/3] Copying static assets, styles, and configs (zero template JSONs or admin files)...")
    for item in ASSETS_TO_COPY:
        src = os.path.abspath(item)
        dst = os.path.join(DIST_PROTECTED, item)
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        elif os.path.isfile(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)

    os.makedirs(os.path.join(DIST_PROTECTED, "temp"), exist_ok=True)
    os.makedirs(os.path.join(DIST_PROTECTED, "output"), exist_ok=True)
    os.makedirs(os.path.join(DIST_PROTECTED, "data"), exist_ok=True)
    print(f"[3/3] SUCCESS: Sealed release ready at {DIST_PROTECTED}\n")


if __name__ == "__main__":
    build_protected_release(use_pyarmor=False, sealed_buyer="--unsealed" not in sys.argv)
