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
    py_exe = sys.executable
    if not os.path.exists(venv_dir) and os.path.exists(req_file):
        try:
            import fastapi  # noqa: F401
            import cv2  # noqa: F401
            import imageio_ffmpeg  # noqa: F401
            return py_exe
        except ImportError:
            print("[CineCut] First-time setup: creating isolated .venv and installing bundled AI stack...")
            subprocess.check_call([sys.executable, "-m", "venv", venv_dir])
            vpy = os.path.join(venv_dir, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "python")
            subprocess.check_call([vpy, "-m", "pip", "install", "--upgrade", "pip"])
            subprocess.check_call([vpy, "-m", "pip", "install", "-r", req_file])
            return vpy
    vpy = os.path.join(venv_dir, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "python")
    return vpy if os.path.exists(vpy) else py_exe


def wait_health(url: str, timeout: float = 55.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.45)
    return False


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


def _apply_archive_update(dl_url: str, cfg: dict, cfg_path: str, tag_key: str, tag_val: str) -> None:
    """Downloads zip/tar.gz update archive cleanly without touching buyer license/media folders."""
    os.makedirs(os.path.join(ROOT, "temp"), exist_ok=True)
    ext = ".tar.gz" if dl_url.endswith(".tar.gz") else ".zip"
    pkg_tmp = os.path.join(ROOT, "temp", f"update_{tag_val[:18]}{ext}")
    req = urllib.request.Request(dl_url, headers={"User-Agent": "CineCut-Studio-Updater/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp, open(pkg_tmp, "wb") as out_fp:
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
    if os.path.isdir(os.path.join(ext_dir, "CineCut-Studio")):
        src_root = os.path.join(ext_dir, "CineCut-Studio")
    elif len(subdirs) == 1 and os.path.exists(os.path.join(ext_dir, subdirs[0], "main.py")):
        src_root = os.path.join(ext_dir, subdirs[0])
    else:
        src_root = ext_dir

    for rel in ("fleet_manager", "video_editor", "desktop_app", "main.py"):
        s = os.path.join(src_root, rel)
        d = os.path.join(ROOT, rel)
        if os.path.isdir(s):
            shutil.copytree(s, d, dirs_exist_ok=True)
        elif os.path.isfile(s):
            shutil.copy2(s, d)
    cfg[tag_key] = tag_val
    with open(cfg_path, "w", encoding="utf-8") as fp:
        json.dump(cfg, fp, indent=2)
    shutil.rmtree(ext_dir, ignore_errors=True)
    try:
        os.remove(pkg_tmp)
    except OSError:
        pass
    print(f"[CineCut Auto-Update] Applied update ({tag_key}={tag_val}) cleanly!")


def check_and_apply_auto_update() -> None:
    """Checks GitHub pushes/releases & /api/app/latest on every app restart."""
    cfg_path = os.path.join(ROOT, "desktop_app", "config.json")
    if not os.path.exists(cfg_path):
        return
    try:
        with open(cfg_path, "r", encoding="utf-8") as fp:
            cfg = json.load(fp)
    except Exception:
        return

    srv_url = (os.environ.get("CINECUT_LICENSE_SERVER") or cfg.get("license_server_url") or "").strip().rstrip("/")
    local_ver = str(cfg.get("version") or "1.0.0").strip()
    local_sha = str(cfg.get("commit_sha") or "").strip()
    gh_repo = str(cfg.get("github_repo") or "").strip().strip("/")
    gh_branch = str(cfg.get("github_branch") or "main").strip() or "main"
    os_key = "macos" if sys.platform == "darwin" else ("windows" if sys.platform.startswith("win") else "linux")

    # 1. Query hosted manifest if online (fail-open if Admin server is down)
    meta = {}
    if srv_url.startswith(("http://", "https://")):
        try:
            with urllib.request.urlopen(f"{srv_url}/api/app/latest", timeout=3.5) as resp:
                meta = json.loads(resp.read().decode("utf-8"))
            if meta.get("github_repo"):
                gh_repo = str(meta["github_repo"]).strip().strip("/")
            if meta.get("github_branch"):
                gh_branch = str(meta["github_branch"]).strip()
        except Exception:
            pass

    # 2. Automatic GitHub Sync (works on GitHub Releases OR direct `git push` even if Admin is down!)
    if gh_repo and "/" in gh_repo:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "CineCut-Studio-Updater/1.0"}
        try:
            rel_req = urllib.request.Request(f"https://api.github.com/repos/{gh_repo}/releases/latest", headers=headers)
            with urllib.request.urlopen(rel_req, timeout=4.5) as resp:
                rel_data = json.loads(resp.read().decode("utf-8"))
            tag = str(rel_data.get("tag_name") or "").lstrip("v").strip()
            if tag and tag != local_ver.lstrip("v"):
                want = f"CineCut-Studio-{os_key}"
                dl_asset = next((a.get("browser_download_url") for a in (rel_data.get("assets") or []) if want.lower() in str(a.get("name") or "").lower()), None)
                dl_url = dl_asset or rel_data.get("zipball_url")
                if dl_url:
                    _apply_archive_update(dl_url, cfg, cfg_path, "version", tag)
                    return
        except Exception:
            pass

        try:
            sha_req = urllib.request.Request(f"https://api.github.com/repos/{gh_repo}/commits/{gh_branch}", headers=headers)
            with urllib.request.urlopen(sha_req, timeout=4.5) as resp:
                c_data = json.loads(resp.read().decode("utf-8"))
            remote_sha = str(c_data.get("sha") or "").strip()
            if remote_sha and remote_sha != local_sha:
                zip_url = f"https://api.github.com/repos/{gh_repo}/zipball/{gh_branch}"
                _apply_archive_update(zip_url, cfg, cfg_path, "commit_sha", remote_sha)
                return
        except Exception as exc:
            print(f"[CineCut Auto-Update] GitHub check skipped: {exc}")

    # 3. Fallback to manual Release URL if configured in Admin
    remote_ver = str(meta.get("version") or "").strip()
    dl_url = str((meta.get("download_urls") or {}).get(os_key) or "").strip()
    if remote_ver and remote_ver != local_ver and dl_url.startswith(("http://", "https://")):
        try:
            _apply_archive_update(dl_url, cfg, cfg_path, "version", remote_ver)
        except Exception as exc:
            print(f"[CineCut Auto-Update] Fallback update skipped: {exc}")


def main():
    os.chdir(ROOT)
    check_and_apply_auto_update()
    if "--update-only" in sys.argv:
        return
    hw = get_machine_fingerprint()
    env = os.environ.copy()
    env["CINECUT_BUYER_APP"] = "1"
    env["CINECUT_HW_FINGERPRINT"] = hw["fingerprint"]
    env["CINECUT_HW_HOST"] = hw["hostname"]
    env["CINECUT_HW_OS"] = hw["os_platform"]

    port = free_port()
    py_exe = ensure_deps()
    print(f"[CineCut] Launching AI engine on http://127.0.0.1:{port}/studio (Device: {hw['hostname']})")
    srv = subprocess.Popen([py_exe, "main.py", "web", "--port", str(port)], cwd=ROOT, env=env)
    try:
        if wait_health(f"http://127.0.0.1:{port}/api/health"):
            open_app_window(f"http://127.0.0.1:{port}/studio")
        else:
            print("[CineCut] Server startup timed out. Check logs.")
        srv.wait()
    except KeyboardInterrupt:
        pass
    finally:
        srv.terminate()


if __name__ == "__main__":
    main()
