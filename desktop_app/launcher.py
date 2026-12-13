#!/usr/bin/env python3
"""
Cross-Platform CineCut Studio App Launcher (macOS / Windows / Linux).
Captures hardware/laptop fingerprint for anti-leak licensing, configures bundled
offline AI models & static FFmpeg, starts the compiled backend, and opens the
clean 3-step CineCut Studio desktop window.
"""
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request
import uuid
import webbrowser
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_machine_fingerprint() -> dict:
    machine_id = ""
    try:
        if sys.platform == "darwin":
            out = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                text=True, stderr=subprocess.DEVNULL,
            )
            for line in out.splitlines():
                if "IOPlatformUUID" in line:
                    machine_id = line.split('"')[-2]
                    break
        elif sys.platform.startswith("win"):
            out = subprocess.check_output(
                ["reg", "query", r"HKLM\SOFTWARE\Microsoft\Cryptography", "/v", "MachineGuid"],
                text=True, stderr=subprocess.DEVNULL,
            )
            machine_id = out.strip().split()[-1]
        elif os.path.exists("/etc/machine-id"):
            with open("/etc/machine-id", "r", encoding="utf-8") as fp:
                machine_id = fp.read().strip()
    except Exception:
        pass

    raw = "|".join([
        machine_id or socket.gethostname(),
        platform.system(),
        platform.machine(),
        hex(uuid.getnode()),
        platform.node(),
    ])
    return {
        "fingerprint": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "hostname": platform.node(),
        "os_platform": f"{platform.system()} {platform.release()}",
        "cpu_arch": platform.machine(),
    }


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def ensure_deps() -> str:
    venv_dir = os.path.join(ROOT, ".venv")
    req_file = os.path.join(ROOT, "requirements.txt")
    req_hash_file = os.path.join(ROOT, "data", ".req_hash")
    py_exe = sys.executable

    cur_req_hash = ""
    if os.path.exists(req_file):
        cur_req_hash = hashlib.sha256(open(req_file, "rb").read()).hexdigest()

    vpy = os.path.join(venv_dir, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "python")
    active_py = vpy if os.path.exists(vpy) else py_exe

    if not os.path.exists(venv_dir) and os.path.exists(req_file):
        try:
            import fastapi  # noqa: F401
            import cv2  # noqa: F401
            import imageio_ffmpeg  # noqa: F401
            import gdown  # noqa: F401
            import requests  # noqa: F401
            import cryptography  # noqa: F401
            return py_exe
        except ImportError:
            print("[CineCut] First-time setup: creating isolated .venv and installing bundled AI stack...")
            subprocess.check_call([sys.executable, "-m", "venv", venv_dir])
            active_py = os.path.join(venv_dir, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "python")
            subprocess.check_call([active_py, "-m", "pip", "install", "--upgrade", "pip"])
            subprocess.check_call([active_py, "-m", "pip", "install", "-r", req_file])
            os.makedirs(os.path.dirname(req_hash_file), exist_ok=True)
            with open(req_hash_file, "w", encoding="utf-8") as fp:
                fp.write(cur_req_hash)
            return active_py

    if cur_req_hash and os.path.exists(venv_dir):
        prev_hash = open(req_hash_file, "r", encoding="utf-8").read().strip() if os.path.exists(req_hash_file) else ""
        if prev_hash != cur_req_hash:
            print("[CineCut Auto-Update] Syncing updated dependencies cleanly...")
            subprocess.check_call([active_py, "-m", "pip", "install", "-r", req_file])
            os.makedirs(os.path.dirname(req_hash_file), exist_ok=True)
            with open(req_hash_file, "w", encoding="utf-8") as fp:
                fp.write(cur_req_hash)
    return active_py


def wait_health(url: str, timeout: float = 55.0, proc: "subprocess.Popen | None" = None) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.45)
    return False


def _notify_crash_dialog(msg: str) -> None:
    try:
        if sys.platform == "darwin":
            safe = msg.replace('"', "'")[:280]
            subprocess.Popen(["osascript", "-e", f'display alert "CineCut Studio" message "{safe}" as critical'])
        elif sys.platform.startswith("win"):
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg[:400], "CineCut Studio", 0x10)
    except Exception:
        pass


def open_app_window(target_url: str) -> None:
    candidates = []
    if sys.platform == "darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        ]
    elif sys.platform.startswith("win"):
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pfx = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        candidates = [
            os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(pfx, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
        ]
    else:
        for b in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(b)
            if found:
                candidates.append(found)

    for exe in candidates:
        if os.path.exists(exe):
            subprocess.Popen([exe, f"--app={target_url}", "--window-size=1360,880"])
            return
    webbrowser.open(target_url)


def _safe_replace_file(src_file: str, dst_file: str) -> None:
    """Replaces target file cleanly even on Windows if an existing file handle was recently open."""
    os.makedirs(os.path.dirname(os.path.abspath(dst_file)), exist_ok=True)
    if os.path.exists(dst_file):
        old_tmp = dst_file + ".old"
        try:
            if os.path.exists(old_tmp):
                os.remove(old_tmp)
        except OSError:
            pass
        try:
            os.replace(dst_file, old_tmp)
        except OSError:
            pass
    shutil.copy2(src_file, dst_file)
    try:
        if os.path.exists(dst_file + ".old"):
            os.remove(dst_file + ".old")
    except OSError:
        pass


def _apply_archive_update(dl_url: str, cfg: dict, cfg_path: str, tag_key: str, tag_val: str) -> None:
    """Downloads sealed zip/tar.gz update cleanly, replacing engine_core.bin & runtime files without touching buyer data/models."""
    os.makedirs(os.path.join(ROOT, "temp"), exist_ok=True)
    ext = ".tar.gz" if dl_url.endswith(".tar.gz") else ".zip"
    pkg_tmp = os.path.join(ROOT, "temp", f"update_{tag_val[:18]}{ext}")
    req = urllib.request.Request(dl_url, headers={"User-Agent": "CineCut-Studio-Updater/1.0"})
    with urllib.request.urlopen(req, timeout=45) as resp, open(pkg_tmp, "wb") as out_fp:
        shutil.copyfileobj(resp, out_fp)
    ext_dir = os.path.join(ROOT, "temp", f"update_stage_{tag_val[:18]}")
    shutil.rmtree(ext_dir, ignore_errors=True)
    if ext == ".tar.gz":
        with tarfile.open(pkg_tmp, "r:gz") as tf:
            tf.extractall(ext_dir)
    else:
        with zipfile.ZipFile(pkg_tmp, "r") as zf:
            zf.extractall(ext_dir)

    subdirs = [d for d in os.listdir(ext_dir) if os.path.isdir(os.path.join(ext_dir, d))]
    if os.path.isdir(os.path.join(ext_dir, "CineCut Studio.app", "Contents", "Resources")):
        src_root = os.path.join(ext_dir, "CineCut Studio.app", "Contents", "Resources")
    elif os.path.isdir(os.path.join(ext_dir, "CineCut-Studio", "_internal")):
        src_root = os.path.join(ext_dir, "CineCut-Studio", "_internal")
    elif os.path.isdir(os.path.join(ext_dir, "CineCut-Studio", ".runtime")):
        src_root = os.path.join(ext_dir, "CineCut-Studio", ".runtime")
    elif os.path.isdir(os.path.join(ext_dir, "CineCut-Studio")):
        src_root = os.path.join(ext_dir, "CineCut-Studio")
    elif len(subdirs) == 1 and (
        os.path.exists(os.path.join(ext_dir, subdirs[0], "engine_core.bin"))
        or os.path.exists(os.path.join(ext_dir, subdirs[0], "main.py"))
    ):
        src_root = os.path.join(ext_dir, subdirs[0])
    else:
        src_root = ext_dir

    # Replace sealed AES-256-GCM binary, bootstrap, UI/runtime dirs (preserve buyer data/, media/, assets/models/)
    for rel in ("engine_core.bin", "boot_vault.py", "boot_vault.pyc", "main.py", "desktop_app", "public", "styles", "config.yaml", "requirements.txt", "fleet_manager", "video_editor"):
        s = os.path.join(src_root, rel)
        d = os.path.join(ROOT, rel)
        if os.path.isdir(s):
            for base, _, files in os.walk(s):
                for fn in files:
                    sf = os.path.join(base, fn)
                    rel_sub = os.path.relpath(sf, s)
                    # Preserve user's local server/repo config overrides if config.json already configured
                    if rel == "desktop_app" and rel_sub == "config.json" and os.path.exists(d_sub := os.path.join(d, rel_sub)):
                        continue
                    _safe_replace_file(sf, os.path.join(d, rel_sub))
        elif os.path.isfile(s):
            _safe_replace_file(s, d)

    # Remove legacy version-pinned boot_vault.pyc if cross-version boot_vault.py is present
    if os.path.exists(os.path.join(ROOT, "boot_vault.py")) and os.path.exists(os.path.join(ROOT, "boot_vault.pyc")):
        try:
            os.remove(os.path.join(ROOT, "boot_vault.pyc"))
        except OSError:
            pass

    # Prune any old .old cleanup files safely
    for old_f in os.listdir(ROOT):
        if old_f.endswith(".old"):
            try:
                os.remove(os.path.join(ROOT, old_f))
            except OSError:
                pass

    cfg[tag_key] = tag_val
    with open(cfg_path, "w", encoding="utf-8") as fp:
        json.dump(cfg, fp, indent=2)
    shutil.rmtree(ext_dir, ignore_errors=True)
    try:
        os.remove(pkg_tmp)
    except OSError:
        pass
    print(f"[CineCut Auto-Update] Replaced runtime files cleanly ({tag_key}={tag_val})!")


def check_and_apply_auto_update() -> bool:
    """Checks sealed GitHub patches, full OS releases, & /api/app/latest on every app restart."""
    cfg_path = os.path.join(ROOT, "desktop_app", "config.json")
    if not os.path.exists(cfg_path):
        return False
    try:
        with open(cfg_path, "r", encoding="utf-8") as fp:
            cfg = json.load(fp)
    except Exception:
        return False

    srv_url = (os.environ.get("CINECUT_LICENSE_SERVER") or cfg.get("license_server_url") or "").strip().rstrip("/")
    local_ver = str(cfg.get("version") or "1.0.0").strip()
    local_sha = str(cfg.get("commit_sha") or "").strip()
    gh_repo = str(cfg.get("github_repo") or "").strip().strip("/")
    os_key = "macos" if sys.platform == "darwin" else ("windows" if sys.platform.startswith("win") else "linux")

    # 1. Query hosted manifest if online (fail-open if Admin server is down)
    meta = {}
    if srv_url.startswith(("http://", "https://")):
        try:
            with urllib.request.urlopen(f"{srv_url}/api/app/latest", timeout=3.5) as resp:
                meta = json.loads(resp.read().decode("utf-8"))
            if meta.get("github_repo"):
                gh_repo = str(meta["github_repo"]).strip().strip("/")
        except Exception:
            pass

    # 2. Automatic GitHub Release & Sealed Patch Sync (Mac, Windows & Linux!)
    if gh_repo and "/" in gh_repo:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "CineCut-Studio-Updater/1.0"}
        # 2A. Check versioned full releases (v1.0.1+)
        try:
            rel_req = urllib.request.Request(f"https://api.github.com/repos/{gh_repo}/releases/latest", headers=headers)
            with urllib.request.urlopen(rel_req, timeout=4.5) as resp:
                rel_data = json.loads(resp.read().decode("utf-8"))
            raw_tag = str(rel_data.get("tag_name") or "").strip()
            tag = raw_tag.lstrip("v")
            if raw_tag != "sealed-patch-latest" and tag and tag != local_ver.lstrip("v"):
                want = f"CineCut-Studio-{os_key}"
                dl_asset = next((a.get("browser_download_url") for a in (rel_data.get("assets") or []) if want.lower() in str(a.get("name") or "").lower()), None)
                if dl_asset:
                    _apply_archive_update(dl_asset, cfg, cfg_path, "version", tag)
                    return True
        except Exception:
            pass

        # 2B. Check <1MB sealed AES-256-GCM patch automatically published on `git push`
        try:
            p_req = urllib.request.Request(f"https://api.github.com/repos/{gh_repo}/releases/tags/sealed-patch-latest", headers=headers)
            with urllib.request.urlopen(p_req, timeout=4.5) as resp:
                p_data = json.loads(resp.read().decode("utf-8"))
            remote_sha = str(p_data.get("body") or p_data.get("target_commitish") or p_data.get("published_at") or "").strip()
            if remote_sha.startswith("commit:"):
                remote_sha = remote_sha.split("commit:", 1)[1].strip().splitlines()[0].strip()
            patch_asset = next(
                (a.get("browser_download_url") for a in (p_data.get("assets") or []) if "sealed-patch" in str(a.get("name") or "").lower()),
                None,
            )
            if patch_asset and remote_sha and remote_sha != local_sha:
                _apply_archive_update(patch_asset, cfg, cfg_path, "commit_sha", remote_sha)
                return True
        except Exception as exc:
            print(f"[CineCut Auto-Update] Patch check skipped: {exc}")

    # 3. Fallback to manual Release URL if configured in Admin
    remote_ver = str(meta.get("version") or "").strip()
    dl_url = str((meta.get("download_urls") or {}).get(os_key) or "").strip()
    if remote_ver and remote_ver != local_ver and dl_url.startswith(("http://", "https://")):
        try:
            _apply_archive_update(dl_url, cfg, cfg_path, "version", remote_ver)
            return True
        except Exception as exc:
            print(f"[CineCut Auto-Update] Fallback update skipped: {exc}")
    return False


def ensure_os_permissions() -> None:
    """Checks required folder/storage permissions at app startup and prompts OS dialogs clearly if needed."""
    marker = os.path.join(ROOT, "data", ".pc_perms_checked")
    if os.path.exists(marker):
        return
    try:
        os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
        print("[CineCut Permissions] Checking local folder access (Downloads, Desktop, Movies/Videos) & workspace storage...")
        home = os.path.expanduser("~")
        for sub in ("Downloads", "Desktop", "Movies", "Videos"):
            p = os.path.join(home, sub)
            if os.path.exists(p):
                try:
                    os.listdir(p)
                except PermissionError:
                    print(f"[CineCut Permissions] Action needed: grant folder permission for {p} when prompted by your OS.")
                    if sys.platform == "darwin":
                        subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders"])
        with open(marker, "w", encoding="utf-8") as fp:
            fp.write("checked")
    except Exception:
        pass


def _heal_boot_vault_if_corrupt(py_exe: str) -> None:
    """If a previous update left a stale Python-version-mismatched boot_vault.pyc, remove it and restore boot_vault.py."""
    bv_pyc = os.path.join(ROOT, "boot_vault.pyc")
    bv_py = os.path.join(ROOT, "boot_vault.py")
    if os.path.exists(bv_py) and os.path.exists(bv_pyc):
        try:
            os.remove(bv_pyc)
        except OSError:
            pass
    if os.path.exists(bv_py):
        return
    # Missing boot_vault.py (e.g. upgraded from legacy boot_vault.pyc build): pull boot_vault.py cleanly from sealed-patch-latest
    if os.path.exists(bv_pyc):
        probe = subprocess.run([py_exe, "-c", "import boot_vault"], cwd=ROOT, capture_output=True)
        if probe.returncode == 0:
            return
        try:
            os.remove(bv_pyc)
        except OSError:
            pass
    cfg_path = os.path.join(ROOT, "desktop_app", "config.json")
    try:
        cfg = json.load(open(cfg_path, "r", encoding="utf-8"))
        gh_repo = str(cfg.get("github_repo") or "Danaemisdan/AI-editor").strip().strip("/")
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "CineCut-Studio-Updater/1.0"}
        p_req = urllib.request.Request(f"https://api.github.com/repos/{gh_repo}/releases/tags/sealed-patch-latest", headers=headers)
        with urllib.request.urlopen(p_req, timeout=6.0) as resp:
            p_data = json.loads(resp.read().decode("utf-8"))
        patch_asset = next((a.get("browser_download_url") for a in (p_data.get("assets") or []) if "sealed-patch" in str(a.get("name") or "").lower()), None)
        if patch_asset:
            _apply_archive_update(patch_asset, cfg, cfg_path, "commit_sha", str(p_data.get("body") or "self_healed").replace("commit:", "").strip().splitlines()[0])
    except Exception as exc:
        print(f"[CineCut Self-Heal] Could not restore boot_vault.py: {exc}")


def main():
    os.chdir(ROOT)
    ensure_os_permissions()
    if "--skip-update" not in sys.argv:
        updated = check_and_apply_auto_update()
        if "--update-only" in sys.argv:
            return
        if updated:
            os.execv(sys.executable, [sys.executable, "desktop_app/launcher.py", "--skip-update"])
    elif "--update-only" in sys.argv:
        return
    hw = get_machine_fingerprint()
    env = os.environ.copy()
    env["CINECUT_BUYER_APP"] = "1"
    env["CINECUT_HW_FINGERPRINT"] = hw["fingerprint"]
    env["CINECUT_HW_HOST"] = hw["hostname"]
    env["CINECUT_HW_OS"] = hw["os_platform"]

    port = free_port()
    py_exe = ensure_deps()
    _heal_boot_vault_if_corrupt(py_exe)
    print(f"[CineCut] Launching AI engine on http://127.0.0.1:{port}/studio (Device: {hw['hostname']})")
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    log_path = os.path.join(ROOT, "logs", "app_launch.log")
    log_fp = open(log_path, "w", encoding="utf-8")
    kw = {"cwd": ROOT, "env": env, "stdout": log_fp, "stderr": subprocess.STDOUT}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000
    srv = subprocess.Popen([py_exe, "main.py", "web", "--port", str(port)], **kw)
    try:
        if wait_health(f"http://127.0.0.1:{port}/api/health", proc=srv):
            open_app_window(f"http://127.0.0.1:{port}/studio")
        else:
            err_tail = ""
            try:
                log_fp.flush()
                err_tail = open(log_path, "r", encoding="utf-8", errors="ignore").read()[-300:]
            except Exception:
                pass
            print(f"[CineCut] Server failed to start. See {log_path}\n{err_tail}")
            _notify_crash_dialog(f"Failed to start CineCut Studio engine.\n\n{err_tail or 'See logs/app_launch.log'}")
            return
        srv.wait()
    except KeyboardInterrupt:
        pass
    finally:
        srv.terminate()
        try:
            log_fp.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
