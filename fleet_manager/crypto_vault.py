"""
CineCut Hardware-Bound Cryptographic Vault & Sealed Engine Loader.
Uses AES-256-GCM (AEAD) + PBKDF2-HMAC-SHA256 for:
1. Sealing buyer templates (`data/templates_vault.enc`) strictly to Motherboard UUID + License Key.
2. Sealing buyer license state (`data/activated_licenses.enc`) strictly to local Hardware UUID.
3. Sealing proprietary code modules (`engine_core.bin`) into memory-only AES-256-GCM archives
   so zero `.py` or `.pyc` module files exist in buyer downloads.
"""

import hashlib
import importlib.abc
import importlib.machinery
import io
import json
import marshal
import os
import platform
import secrets
import socket
import subprocess
import sys
import uuid
import zlib
from typing import Any, Dict, List, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_TPL_MAGIC = b"CCVT02"
_LIC_MAGIC = b"CCLC02"
_CODE_MAGIC = b"CCEC02"


def get_local_hardware_id() -> str:
    """Reads OS motherboard UUID + node identity for hardware pinning (fails deterministic per machine)."""
    env_fp = os.environ.get("CINECUT_HW_FINGERPRINT", "").strip()
    if env_fp:
        return env_fp
    mid = ""
    try:
        if sys.platform == "darwin":
            out = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                text=True, stderr=subprocess.DEVNULL,
            )
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    mid = line.split('"')[-2]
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
        mid or socket.gethostname(),
        platform.system(),
        platform.machine(),
        hex(uuid.getnode()),
        platform.node(),
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _derive_aead_key(secret_material: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", secret_material.encode("utf-8"), salt, 100_000, dklen=32)


def seal_json_for_device(payload: Any, license_key: str, fingerprint: str, path: str, magic: bytes = _TPL_MAGIC) -> None:
    """Encrypts JSON strictly to `(fingerprint + license_key)` via AES-256-GCM."""
    fp = (fingerprint or get_local_hardware_id()).strip()
    lk = (license_key or "LOCAL_DEVICE_ONLY").strip().upper()
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_aead_key(f"{fp}::{lk}::cinecut-hw-seal", salt)
    raw = zlib.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"), level=6)
    aad = f"{magic.decode()}:{fp}:{lk}".encode("utf-8")
    ct = AESGCM(key).encrypt(nonce, raw, aad)

    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(magic + salt + nonce + ct)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def unseal_json_for_device(license_key: str, fingerprint: str, path: str, magic: bytes = _TPL_MAGIC) -> Optional[Any]:
    """Decrypts AES-256-GCM sealed payload strictly on matching hardware UUID + license key."""
    if not os.path.exists(path):
        return None
    fp = (fingerprint or get_local_hardware_id()).strip()
    lk = (license_key or "LOCAL_DEVICE_ONLY").strip().upper()
    try:
        blob = open(path, "rb").read()
        if len(blob) < 6 + 16 + 12 + 16 or blob[:6] != magic:
            return None
        salt = blob[6:22]
        nonce = blob[22:34]
        ct = blob[34:]
        key = _derive_aead_key(f"{fp}::{lk}::cinecut-hw-seal", salt)
        aad = f"{magic.decode()}:{fp}:{lk}".encode("utf-8")
        pt = AESGCM(key).decrypt(nonce, ct, aad)
        return json.loads(zlib.decompress(pt).decode("utf-8"))
    except Exception:
        return None


def _reconstruct_engine_key(shards: Optional[List[bytes]] = None) -> bytes:
    """Derives the 32-byte AES-GCM key from non-contiguous bootstrap shards."""
    parts = shards or [
        bytes.fromhex("4e9f2c81a3d05b66"),
        bytes.fromhex("71e409bd228c64fa"),
        bytes.fromhex("9053ab1c7e42d188"),
        bytes.fromhex("c3f7120e69a4b5d0"),
    ]
    h = hashlib.sha256(b"|".join(parts) + b"::CineCutSealedCore").digest()
    return h


def build_encrypted_code_vault(src_dirs: List[str], out_vault_path: str, exclude_modules: Optional[set] = None) -> int:
    """
    Collects Python modules and seals the entire package tree into one cross-version
    AES-256-GCM binary (`engine_core.bin`) readable on Python 3.10–3.14 across all OSes.
    """
    import base64
    excluded = exclude_modules or set()
    entries: Dict[str, Dict[str, Any]] = {}
    for pkg in src_dirs:
        pkg_root = os.path.abspath(pkg)
        for base, _, files in os.walk(pkg_root):
            for fn in sorted(files):
                if not fn.endswith(".py"):
                    continue
                full = os.path.join(base, fn)
                rel = os.path.relpath(full, os.path.dirname(pkg_root))
                mod = rel[:-3].replace(os.sep, ".")
                is_pkg = mod.endswith(".__init__")
                if is_pkg:
                    mod = mod[:-9]
                if mod in excluded or any(mod.startswith(ex + ".") for ex in excluded):
                    continue
                src_bytes = open(full, "rb").read()
                compile(src_bytes.decode("utf-8"), f"<sealed:{mod}>", "exec", optimize=2)
                entries[mod] = {
                    "is_pkg": is_pkg,
                    "src_b64": base64.b64encode(zlib.compress(src_bytes, level=6)).decode("ascii"),
                }

    comp = zlib.compress(json.dumps(entries).encode("utf-8"), level=9)
    nonce = secrets.token_bytes(12)
    key = _reconstruct_engine_key()
    ct = AESGCM(key).encrypt(nonce, comp, _CODE_MAGIC)

    os.makedirs(os.path.dirname(os.path.abspath(out_vault_path)), exist_ok=True)
    with open(out_vault_path, "wb") as f:
        f.write(_CODE_MAGIC + nonce + ct)
    return len(entries)


class _SealedVaultFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self, entries: Dict[str, Dict[str, Any]]):
        self._entries = entries

    def find_spec(self, fullname: str, path: Any, target: Any = None):
        rec = self._entries.get(fullname)
        if not rec:
            return None
        return importlib.machinery.ModuleSpec(fullname, self, is_package=bool(rec["is_pkg"]))

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        import base64
        rec = self._entries[module.__name__]
        parts = module.__name__.split(".")
        base = os.path.dirname(os.path.abspath(__file__))
        if rec["is_pkg"]:
            module.__path__ = [os.path.join(base, *parts)]
            module.__file__ = os.path.join(base, *parts, "__init__.py")
        else:
            module.__file__ = os.path.join(base, *parts) + ".py"
        if "src_b64" in rec:
            src_txt = zlib.decompress(base64.b64decode(rec["src_b64"])).decode("utf-8")
            code_obj = compile(src_txt, f"<sealed:{module.__name__}>", "exec", optimize=2)
        else:
            code_obj = marshal.loads(rec["code"])
        exec(code_obj, module.__dict__)


def install_encrypted_import_hook(vault_path: str) -> bool:
    """Decrypts `engine_core.bin` exclusively in RAM and installs Python MetaPathFinder."""
    if not os.path.isfile(vault_path):
        return False
    blob = open(vault_path, "rb").read()
    if len(blob) < 6 + 12 + 16 or blob[:6] != _CODE_MAGIC:
        raise RuntimeError("Corrupted encrypted engine vault.")
    nonce = blob[6:18]
    ct = blob[18:]
    pt = AESGCM(_reconstruct_engine_key()).decrypt(nonce, ct, _CODE_MAGIC)
    raw = zlib.decompress(pt)
    if raw[:1] == b"{":
        entries = json.loads(raw.decode("utf-8"))
    else:
        entries = marshal.loads(raw)
    finder = _SealedVaultFinder(entries)
    sys.meta_path.insert(0, finder)
    return True
