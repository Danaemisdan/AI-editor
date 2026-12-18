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
import re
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

BUNDLE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _user_data_dir() -> str:
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/CineCut Studio")
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "CineCut Studio")
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "CineCut Studio")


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


def _redirect_early_streams() -> None:
    """Under Windows pythonw.exe / GUI host, sys.stdout/stderr may be None before ROOT is ready."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        early_logs = os.path.join(_user_data_dir(), "logs")
        os.makedirs(early_logs, exist_ok=True)
        _boot_fp = open(os.path.join(early_logs, "launcher_boot.log"), "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _boot_fp
        if sys.stderr is None:
            sys.stderr = _boot_fp
    except OSError:
        pass


_redirect_early_streams()


def _install_win_no_console_guard() -> None:
    if not sys.platform.startswith("win"):
        return
    try:
        orig_init = subprocess.Popen.__init__
        if getattr(orig_init, "_cinecut_no_console", False):
            return

        def _silent_popen_init(self, *args, **kwargs):
            flags = int(kwargs.get("creationflags") or 0)
            if not (flags & (0x00000010 | 0x00000008)):
                kwargs["creationflags"] = flags | 0x08000000
            if kwargs.get("startupinfo") is None:
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0
                kwargs["startupinfo"] = si
            return orig_init(self, *args, **kwargs)

        _silent_popen_init._cinecut_no_console = True
        subprocess.Popen.__init__ = _silent_popen_init
    except Exception:
        pass


_install_win_no_console_guard()


def _dir_is_writable(path: str) -> bool:
    try:
        probe = os.path.join(path, ".cc_wtest")
        with open(probe, "w", encoding="utf-8") as fp:
            fp.write("1")
        os.remove(probe)
        return True
    except OSError:
        return False


def _find_bundle_resources(ud: str) -> str:
    """Resolves the live read-only app bundle directory even across macOS AppTranslocation restarts."""
    if os.path.basename(BUNDLE_ROOT) in ("Resources", "_internal", ".runtime") or ("CineCut Studio.app" in BUNDLE_ROOT) or ("/AppTranslocation/" in BUNDLE_ROOT):
        if os.path.exists(os.path.join(BUNDLE_ROOT, "assets")):
            try:
                with open(os.path.join(ud, "data", ".bundle_root"), "w", encoding="utf-8") as fp:
                    fp.write(BUNDLE_ROOT)
            except OSError:
                pass
            return BUNDLE_ROOT

    env_br = os.environ.get("CINECUT_BUNDLE_ROOT", "").strip()
    if env_br and os.path.exists(os.path.join(env_br, "assets")):
        return env_br

    marker = os.path.join(ud, "data", ".bundle_root")
    if os.path.exists(marker):
        try:
            saved = open(marker, "r", encoding="utf-8").read().strip()
            if saved and os.path.exists(os.path.join(saved, "assets")):
                return saved
        except OSError:
            pass

    for cand in (
        "/Applications/CineCut Studio.app/Contents/Resources",
        os.path.expanduser("~/Applications/CineCut Studio.app/Contents/Resources"),
        os.path.expanduser("~/Downloads/CineCut Studio.app/Contents/Resources"),
    ):
        if os.path.exists(os.path.join(cand, "assets")):
            return cand
    return ""


def _is_reparse_or_symlink(p: str) -> bool:
    if os.path.islink(p):
        return True
    if sys.platform.startswith("win") and os.path.lexists(p):
        try:
            st = os.lstat(p)
            return bool(getattr(st, "st_reparse_tag", 0) or (getattr(st, "st_file_attributes", 0) & 0x400))
        except OSError:
            return False
    return False


def _remove_reparse_or_link(dst: str) -> None:
    try:
        if not os.path.lexists(dst):
            return
        if os.path.islink(dst):
            os.unlink(dst)
            return
        if sys.platform.startswith("win") and _is_reparse_or_symlink(dst):
            subprocess.run(["cmd", "/c", "rmdir", dst], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            if os.path.lexists(dst):
                os.rmdir(dst)
    except OSError:
        pass


def _copy_dir_tree_safe(src_dir: str, dst_dir: str) -> None:
    """Materializes a real writable directory and copies bundled files into it (never NTFS junctions)."""
    if _is_reparse_or_symlink(dst_dir):
        _remove_reparse_or_link(dst_dir)
    if os.path.isfile(dst_dir):
        try:
            os.remove(dst_dir)
        except OSError:
            pass
    os.makedirs(dst_dir, exist_ok=True)
    if not src_dir or not os.path.isdir(src_dir):
        return
    for root_d, _, fns in os.walk(src_dir):
        rel_d = os.path.relpath(root_d, src_dir)
        tgt_d = dst_dir if rel_d == "." else os.path.join(dst_dir, rel_d)
        os.makedirs(tgt_d, exist_ok=True)
        for fn in fns:
            sf = os.path.join(root_d, fn)
            df = os.path.join(tgt_d, fn)
            if not os.path.exists(df):
                try:
                    shutil.copy2(sf, df)
                except OSError:
                    pass


def _link_or_copy_dir(src: str, dst: str, copy_fallback: bool = True) -> None:
    if not src or not os.path.exists(src):
        if not os.path.exists(dst):
            _remove_reparse_or_link(dst)
        return
    if os.path.islink(dst):
        try:
            if not os.path.exists(dst) or os.readlink(dst) != src:
                os.unlink(dst)
        except OSError:
            pass
    elif sys.platform.startswith("win") and os.path.lexists(dst):
        if _is_reparse_or_symlink(dst):
            _remove_reparse_or_link(dst)
    if not os.path.exists(dst):
        try:
            if sys.platform.startswith("win"):
                kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "creationflags": 0x08000000}
                res = subprocess.run(["cmd", "/c", "mklink", "/J", dst, src], **kw)
                if res.returncode != 0 or not os.path.exists(dst):
                    if copy_fallback:
                        shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                os.symlink(src, dst)
        except OSError:
            if copy_fallback:
                try:
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                except OSError:
                    pass


def _prepare_writable_workspace() -> str:
    """
    Runs all writable runtime state (data/, logs/, temp/, output/, .venv/, OTA patches)
    inside a guaranteed-writable per-user App Data directory when installed inside a read-only
    bundle (/Applications, macOS AppTranslocation from Chrome Downloads, or Program Files).
    """
    if os.path.exists(os.path.join(BUNDLE_ROOT, ".git")):
        return BUNDLE_ROOT
    if ("CineCut Studio.app" in BUNDLE_ROOT) or ("/AppTranslocation/" in BUNDLE_ROOT) or (not _dir_is_writable(BUNDLE_ROOT)):
        ud = _user_data_dir()
    else:
        ud = _user_data_dir() if os.path.basename(BUNDLE_ROOT) in ("Resources", "_internal", ".runtime") else BUNDLE_ROOT

    os.makedirs(ud, exist_ok=True)
    for sub in ("data", "logs", "temp", "output", "desktop_app", "dist"):
        sub_p = os.path.join(ud, sub)
        if _is_reparse_or_symlink(sub_p):
            _remove_reparse_or_link(sub_p)
        os.makedirs(sub_p, exist_ok=True)

    bundle_res = _find_bundle_resources(ud)

    # Seed runtime files & assets ONLY on first install or installer version bump (instant <2ms on normal launches)
    b_ver = ""
    u_ver = ""
    try:
        b_cfg_p = os.path.join(BUNDLE_ROOT, "desktop_app", "config.json")
        u_cfg_p = os.path.join(ud, "desktop_app", "config.json")
        if os.path.isfile(b_cfg_p):
            b_ver = str(json.load(open(b_cfg_p, "r", encoding="utf-8")).get("version") or "")
        if os.path.isfile(u_cfg_p):
            u_ver = str(json.load(open(u_cfg_p, "r", encoding="utf-8")).get("version") or "")
    except Exception:
        pass
    def _vtuple(v: str):
        return tuple(int(p) for p in re.findall(r"\d+", v or "0")[:4])
    ws_stamp = os.path.join(ud, "data", ".workspace_ver")
    prev_ws_ver = ""
    if os.path.isfile(ws_stamp):
        try:
            prev_ws_ver = open(ws_stamp, "r", encoding="utf-8").read().strip()
        except OSError:
            pass
    installer_upgraded = bool(b_ver and (not u_ver or _vtuple(b_ver) > _vtuple(u_ver)))
    needs_seed = installer_upgraded or not prev_ws_ver or (b_ver and prev_ws_ver != b_ver)

    ud_assets = os.path.join(ud, "assets")
    if _is_reparse_or_symlink(ud_assets):
        _remove_reparse_or_link(ud_assets)
    os.makedirs(ud_assets, exist_ok=True)
    if needs_seed or not os.path.isdir(os.path.join(ud, "public")) or not os.path.isdir(os.path.join(ud, "styles")):
        for wr_sub in ("music", "trolls", "sounds", "watermarks", "fonts", "icons"):
            wr_dst = os.path.join(ud_assets, wr_sub)
            src_sub = os.path.join(bundle_res, "assets", wr_sub) if bundle_res else ""
            _copy_dir_tree_safe(src_sub, wr_dst)
        if bundle_res:
            _link_or_copy_dir(os.path.join(bundle_res, "assets", "models"), os.path.join(ud_assets, "models"), copy_fallback=False)
            for dir_name in ("public", "styles"):
                _copy_dir_tree_safe(os.path.join(bundle_res, dir_name), os.path.join(ud, dir_name))
        else:
            for dir_name in ("public", "styles"):
                _copy_dir_tree_safe("", os.path.join(ud, dir_name))
        try:
            with open(ws_stamp, "w", encoding="utf-8") as wfp:
                wfp.write(b_ver or "seeded")
        except OSError:
            pass

    if os.path.abspath(ud) == os.path.abspath(BUNDLE_ROOT):
        return ud

    for frel in ("engine_core.bin", "boot_vault.py", "main.py", "config.yaml", "requirements.txt"):
        s = os.path.join(BUNDLE_ROOT, frel)
        d = os.path.join(ud, frel)
        if os.path.isfile(s) and (installer_upgraded or not os.path.exists(d)):
            try:
                shutil.copy2(s, d)
            except OSError:
                pass
    for df in ("config.json", "launcher.py", "splash.html", "hardware_id.js", "main.js", "package.json"):
        s = os.path.join(BUNDLE_ROOT, "desktop_app", df)
        d = os.path.join(ud, "desktop_app", df)
        if os.path.isfile(s) and (installer_upgraded or not os.path.exists(d)):
            try:
                shutil.copy2(s, d)
            except OSError:
                pass
    stale_pyc = os.path.join(ud, "boot_vault.pyc")
    if os.path.exists(os.path.join(ud, "boot_vault.py")) and os.path.exists(stale_pyc):
        try:
            os.remove(stale_pyc)
        except OSError:
            pass
    return ud


def _init_root_safe() -> str:
    """Prepares writable app workspace cleanly without silent pre-main aborts under Windows GUI host."""
    try:
        return _prepare_writable_workspace()
    except BaseException as exc:
        import traceback
        ud = _user_data_dir()
        try:
            os.makedirs(os.path.join(ud, "logs"), exist_ok=True)
            with open(os.path.join(ud, "logs", "crash.log"), "w", encoding="utf-8") as cf:
                cf.write(traceback.format_exc())
        except OSError:
            pass
        _notify_crash_dialog(f"Failed to initialize CineCut Studio workspace:\n{exc}\n\nLogs: {os.path.join(ud, 'logs')}")
        raise


ROOT = _init_root_safe()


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


def _install_requirements_robust(active_py: str, req_file: str) -> None:
    """Installs dependencies using CPU/prebuilt wheels first so Windows never fails requiring MSVC Build Tools."""
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    extra_idx = []
    if not (sys.platform == "darwin" and platform.machine() == "arm64"):
        extra_idx = [
            "--extra-index-url", "https://download.pytorch.org/whl/cpu",
            "--extra-index-url", "https://abetlen.github.io/llama-cpp-python/whl/cpu",
        ]
    try:
        subprocess.check_call([active_py, "-m", "pip", "install", *extra_idx, "-r", req_file])
        return
    except subprocess.CalledProcessError:
        # Fallback: install core packages individually without failing startup if optional GGUF wheel lacks a match
        lines = [
            ln.split("#", 1)[0].strip()
            for ln in open(req_file, "r", encoding="utf-8").read().splitlines()
        ]
        core = [ln.split(";")[0].strip() for ln in lines if ln and "llama-cpp-python" not in ln and "mlx-lm" not in ln]
        if core:
            subprocess.check_call([active_py, "-m", "pip", "install", *extra_idx, *core])
        try:
            subprocess.check_call([active_py, "-m", "pip", "install", "--only-binary=:all:", *extra_idx, "llama-cpp-python"])
        except Exception:
            pass


def ensure_deps() -> str:
    venv_dir = os.path.join(ROOT, ".venv")
    req_file = os.path.join(ROOT, "requirements.txt")
    req_hash_file = os.path.join(ROOT, "data", ".req_hash")
    py_exe = sys.executable

    cur_req_hash = ""
    if os.path.exists(req_file):
        cur_req_hash = hashlib.sha256(open(req_file, "rb").read()).hexdigest()

    vpy = os.path.join(venv_dir, "Scripts", "pythonw.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "python")
    vpy_console = os.path.join(venv_dir, "Scripts", "python.exe") if os.name == "nt" else vpy
    active_py = vpy if os.path.exists(vpy) else (vpy_console if os.path.exists(vpy_console) else py_exe)
    pip_py = vpy_console if os.path.exists(vpy_console) else py_exe

    host_bin = (os.environ.get("CINECUT_HOST_BINARY") or "").strip()
    if host_bin and os.path.isfile(host_bin):
        try:
            import importlib.util
            if all(importlib.util.find_spec(m) is not None for m in ("fastapi", "cv2", "imageio_ffmpeg", "gdown", "requests", "cryptography")):
                return host_bin
        except Exception:
            pass

    if "python_embed" in os.path.abspath(py_exe).lower():
        return py_exe
    if os.path.isdir(os.path.join(BUNDLE_ROOT, "python_embed")):
        return host_bin if (host_bin and os.path.isfile(host_bin)) else py_exe

    if not os.path.exists(venv_dir) and os.path.exists(req_file):
        try:
            import importlib.util
            if all(importlib.util.find_spec(m) is not None for m in ("fastapi", "cv2", "imageio_ffmpeg", "gdown", "requests", "cryptography")):
                return py_exe
        except Exception:
            pass
        if True:
            print("[CineCut] First-time setup: creating isolated .venv and installing bundled AI stack (this takes a few minutes once)...")
            py_builder = shutil.which("python3") or sys.executable
            subprocess.check_call([py_builder, "-m", "venv", venv_dir])
            pip_py = os.path.join(venv_dir, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv_dir, "bin", "python")
            active_py = vpy if os.path.exists(vpy) else pip_py
            subprocess.check_call([pip_py, "-m", "pip", "install", "--upgrade", "pip"])
            _install_requirements_robust(pip_py, req_file)
            os.makedirs(os.path.dirname(req_hash_file), exist_ok=True)
            with open(req_hash_file, "w", encoding="utf-8") as fp:
                fp.write(cur_req_hash)
            return host_bin if (host_bin and os.path.isfile(host_bin)) else active_py

    if cur_req_hash and os.path.exists(venv_dir):
        prev_hash = open(req_hash_file, "r", encoding="utf-8").read().strip() if os.path.exists(req_hash_file) else ""
        if prev_hash != cur_req_hash:
            print("[CineCut Auto-Update] Syncing updated dependencies cleanly...")
            _install_requirements_robust(pip_py, req_file)
            os.makedirs(os.path.dirname(req_hash_file), exist_ok=True)
            with open(req_hash_file, "w", encoding="utf-8") as fp:
                fp.write(cur_req_hash)
    return host_bin if (host_bin and os.path.isfile(host_bin)) else active_py


def wait_health(url: str, timeout: float = 120.0, proc: "subprocess.Popen | None" = None) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.12)
    return False


def open_app_window(target_url: str) -> None:
    """Fallback isolated app shell (separate user-data-dir, zero user extensions) only if WebView unavailable."""
    iso_dir = os.path.join(ROOT, "temp", "isolated_shell")
    os.makedirs(iso_dir, exist_ok=True)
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
        la = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            os.path.join(pf, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(la, r"Google\Chrome\Application\chrome.exe") if la else "",
            os.path.join(pfx, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.join(la, r"BraveSoftware\Brave-Browser\Application\brave.exe") if la else "",
        ]
        candidates = [c for c in candidates if c]
    else:
        for b in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(b)
            if found:
                candidates.append(found)

    for exe in candidates:
        if os.path.exists(exe):
            subprocess.Popen([
                exe,
                f"--app={target_url}",
                f"--user-data-dir={iso_dir}",
                "--disable-extensions",
                "--disable-default-apps",
                "--no-first-run",
                "--new-window",
                "--window-size=1360,880",
            ])
            return
    webbrowser.open(target_url)


def _has_edge_webview2_runtime() -> bool:
    """Checks Windows Registry so older PCs lacking WebView2 Runtime cleanly use isolated app-window fallback."""
    if not sys.platform.startswith("win"):
        return True
    try:
        import winreg
        guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        keys = (
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
            (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}"),
        )
        for root_key, subkey in keys:
            try:
                with winreg.OpenKey(root_key, subkey) as k:
                    pv, _ = winreg.QueryValueEx(k, "pv")
                    if pv and str(pv).strip() and str(pv).strip() != "0.0.0.0":
                        return True
            except OSError:
                continue
        return False
    except Exception:
        return True


def _run_desktop_window(port: int, srv: subprocess.Popen, log_fp, log_path: str, relaunch_flag: list) -> bool:
    """Opens CineCut Studio inside a true standalone native OS WebView window (no Chrome or extensions)."""
    if sys.platform.startswith("win") and not _has_edge_webview2_runtime():
        try:
            with open(os.path.join(ROOT, "logs", "window_err.log"), "w", encoding="utf-8") as wf:
                wf.write("Microsoft Edge WebView2 Runtime not detected; using standalone Edge/Chrome app window.\n")
        except OSError:
            pass
        return False
    target_url = f"http://127.0.0.1:{port}/studio"
    health_url = f"http://127.0.0.1:{port}/api/health"
    marker_file = os.path.join(ROOT, "data", ".relaunch_requested")
    if os.path.exists(marker_file):
        try:
            os.remove(marker_file)
        except OSError:
            pass
    try:
        import threading
        import webview
        splash_p = os.path.join(ROOT, "desktop_app", "splash.html")
        splash_html = open(splash_p, "r", encoding="utf-8").read() if os.path.exists(splash_p) else "<html><body style='background:#09090b'></body></html>"
        win = webview.create_window(
            "CineCut Studio",
            html=splash_html,
            width=1380,
            height=880,
            min_size=(960, 680),
            background_color="#09090b",
        )

        def _watch_relaunch(w):
            while srv.poll() is None:
                if os.path.exists(marker_file):
                    try:
                        os.remove(marker_file)
                    except OSError:
                        pass
                    relaunch_flag[0] = True
                    try:
                        w.destroy()
                    except Exception:
                        pass
                    return
                time.sleep(0.55)

        def _boot(w):
            threading.Thread(target=_watch_relaunch, args=(w,), daemon=True).start()
            # Run lightweight sealed OTA check concurrently ONLY if not already checked, while server boots
            if "--skip-update" not in sys.argv and not (os.path.exists(os.path.join(ROOT, ".git")) and os.environ.get("CINECUT_BUYER_APP") != "1"):
                def _bg_ota():
                    try:
                        if check_and_apply_auto_update():
                            try:
                                w.evaluate_js("window.setSplashMsg && window.setSplashMsg('Update applied — restarting CineCut Studio...');")
                            except Exception:
                                pass
                            relaunch_flag[0] = True
                            time.sleep(0.35)
                            try:
                                w.destroy()
                            except Exception:
                                pass
                    except Exception:
                        pass
                threading.Thread(target=_bg_ota, daemon=True).start()
            if wait_health(health_url, proc=srv):
                if not relaunch_flag[0]:
                    w.load_url(target_url)
            else:
                err_tail = ""
                try:
                    log_fp.flush()
                    err_tail = open(log_path, "r", encoding="utf-8", errors="ignore").read()[-300:]
                except Exception:
                    pass
                try:
                    w.destroy()
                except Exception:
                    pass
                _notify_crash_dialog(f"Failed to start CineCut Studio engine.\n\n{err_tail or 'See logs/app_launch.log'}")

        if sys.platform.startswith("win"):
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CineCut.Studio.App")
            except Exception:
                pass
        icon_ico = os.path.join(ROOT, "assets", "icons", "AppIcon.ico")
        icon_png = os.path.join(ROOT, "public", "apple-touch-icon.png")
        webview.settings["ALLOW_DOWNLOADS"] = True
        wv_cache = os.path.join(ROOT, "data", "webview_cache")
        os.makedirs(wv_cache, exist_ok=True)
        start_kw = {"private_mode": False, "storage_path": wv_cache}
        if sys.platform.startswith("win"):
            start_kw["gui"] = "edgechromium"
        else:
            app_icon = icon_png if os.path.exists(icon_png) else None
            if app_icon:
                start_kw["icon"] = app_icon
        webview.start(_boot, win, **start_kw)
        return True
    except BaseException as exc:
        try:
            with open(os.path.join(ROOT, "logs", "window_err.log"), "w", encoding="utf-8") as wf:
                wf.write(f"Native WebView fallback ({type(exc).__name__}): {exc}\n")
        except OSError:
            pass
        return False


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
                    # Preserve user's local server/repo overrides in config.json while syncing incoming release version
                    if rel == "desktop_app" and rel_sub == "config.json" and os.path.exists(d_sub := os.path.join(d, rel_sub)):
                        try:
                            inc_cfg = json.load(open(sf, "r", encoding="utf-8"))
                            if isinstance(inc_cfg, dict) and inc_cfg.get("version"):
                                cfg["version"] = str(inc_cfg["version"]).strip().lstrip("v")
                        except Exception:
                            pass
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
    if cfg.get("version"):
        os.environ["CINECUT_APP_VERSION"] = str(cfg["version"])
    shutil.rmtree(ext_dir, ignore_errors=True)
    try:
        os.remove(pkg_tmp)
    except OSError:
        pass
    print(f"[CineCut Auto-Update] Replaced runtime files cleanly ({tag_key}={tag_val})!")


def check_and_apply_auto_update() -> bool:
    """Checks sealed GitHub patches, full OS releases, & /api/app/latest on every app restart."""
    if os.path.exists(os.path.join(ROOT, ".git")) and os.environ.get("CINECUT_BUYER_APP") != "1":
        return False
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

    # 1. Skip blocking Cloudflare lookup during interactive boot; --update-only still queries manifest synchronously
    meta = {}
    if "--update-only" in sys.argv and srv_url.startswith(("http://", "https://")):
        try:
            app_req = urllib.request.Request(f"{srv_url}/api/app/latest", headers={"User-Agent": "CineCut-Desktop/1.0"})
            with urllib.request.urlopen(app_req, timeout=2.5) as resp:
                meta = json.loads(resp.read().decode("utf-8"))
            if meta.get("github_repo"):
                gh_repo = str(meta["github_repo"]).strip().strip("/")
        except Exception:
            pass

    # Clean up any stale interrupted update archives from temp/
    try:
        tdir = os.path.join(ROOT, "temp")
        if os.path.isdir(tdir):
            for fn in os.listdir(tdir):
                if fn.startswith(("update_", "update_stage_")):
                    tp = os.path.join(tdir, fn)
                    shutil.rmtree(tp, ignore_errors=True) if os.path.isdir(tp) else os.remove(tp)
    except OSError:
        pass

    # Always inspect fast sealed-patch-latest tag FIRST (<2s); avoid blocking on Cloudflare before window opens
    if gh_repo and "/" in gh_repo:
        remote_sha = ""
        patch_asset = f"https://github.com/{gh_repo}/releases/download/sealed-patch-latest/CineCut-Sealed-Patch.zip"
        web_headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
        try:
            tag_req = urllib.request.Request(f"https://github.com/{gh_repo}/releases/tag/sealed-patch-latest", headers=web_headers)
            with urllib.request.urlopen(tag_req, timeout=2.5) as resp:
                html_txt = resp.read().decode("utf-8", errors="ignore")
            m_sha = re.search(r"commit:([0-9a-f]{7,40})", html_txt)
            if m_sha:
                remote_sha = m_sha.group(1).strip()
        except Exception as web_exc:
            print(f"[CineCut Auto-Update] Direct tag check note: {web_exc}")

        if not remote_sha and "--update-only" in sys.argv:
            headers = {"Accept": "application/vnd.github+json", "User-Agent": "CineCut-Studio-Updater/1.0"}
            try:
                p_req = urllib.request.Request(f"https://api.github.com/repos/{gh_repo}/releases/tags/sealed-patch-latest", headers=headers)
                with urllib.request.urlopen(p_req, timeout=3.0) as resp:
                    p_data = json.loads(resp.read().decode("utf-8"))
                remote_sha = str(p_data.get("body") or p_data.get("target_commitish") or p_data.get("published_at") or "").strip()
                if remote_sha.startswith("commit:"):
                    remote_sha = remote_sha.split("commit:", 1)[1].strip().splitlines()[0].strip()
                api_asset = next(
                    (a.get("browser_download_url") for a in (p_data.get("assets") or []) if "sealed-patch" in str(a.get("name") or "").lower()),
                    None,
                )
                if api_asset:
                    patch_asset = api_asset
            except Exception as exc:
                print(f"[CineCut Auto-Update] Patch check skipped: {exc}")

        def _same_sha(a: str, b: str) -> bool:
            sa, sb = (a or "").strip().lower(), (b or "").strip().lower()
            if not sa or not sb:
                return False
            n = min(len(sa), len(sb), 12)
            return n >= 7 and sa[:n] == sb[:n]

        if patch_asset and remote_sha and not _same_sha(remote_sha, local_sha):
            try:
                _apply_archive_update(patch_asset, cfg, cfg_path, "commit_sha", remote_sha)
                os.environ["CINECUT_APP_COMMIT_SHA"] = str(remote_sha)
                return True
            except Exception as exc:
                print(f"[CineCut Auto-Update] Patch apply failed: {exc}")

    # Keep version string synced cleanly from hosted manifest metadata without re-downloading 2GB installers
    remote_ver = str(meta.get("version") or "").strip()
    if remote_ver and remote_ver != local_ver:
        try:
            cfg["version"] = remote_ver
            with open(cfg_path, "w", encoding="utf-8") as fp:
                json.dump(cfg, fp, indent=2)
        except Exception:
            pass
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
        probe = subprocess.run(_python_cmd(py_exe, "-c", "import boot_vault"), cwd=ROOT, capture_output=True)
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
        patch_asset = f"https://github.com/{gh_repo}/releases/download/sealed-patch-latest/CineCut-Sealed-Patch.zip"
        _apply_archive_update(patch_asset, cfg, cfg_path, "commit_sha", "self_healed")
    except Exception as exc:
        print(f"[CineCut Self-Heal] Could not restore boot_vault.py: {exc}")


_GUI_LOCK_SOCK = None


def _acquire_gui_instance_lock() -> bool:
    """Guarantees only one CineCut Studio GUI launcher window runs per user session."""
    global _GUI_LOCK_SOCK
    if "--update-only" in sys.argv:
        return True
    lock_port_file = os.path.join(ROOT, "data", ".gui_lock_port")
    wait_until = time.time() + (3.0 if ("--skip-update" in sys.argv or "--reexec" in sys.argv) else 0.0)
    while True:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            # Try fixed local control port derived cleanly from user workspace path (released automatically by OS on exit/crash)
            base_port = 49152 + (int(hashlib.sha256(ROOT.encode("utf-8")).hexdigest()[:4], 16) % 10000)
            s.bind(("127.0.0.1", base_port))
            s.listen(1)
            _GUI_LOCK_SOCK = s
            try:
                os.makedirs(os.path.dirname(lock_port_file), exist_ok=True)
                with open(lock_port_file, "w", encoding="utf-8") as fp:
                    fp.write(str(base_port))
            except OSError:
                pass
            return True
        except OSError:
            try:
                s.close()
            except Exception:
                pass
            if time.time() < wait_until:
                time.sleep(0.15)
                continue
            return False


def _release_gui_instance_lock() -> None:
    global _GUI_LOCK_SOCK
    if _GUI_LOCK_SOCK is not None:
        try:
            _GUI_LOCK_SOCK.close()
        except Exception:
            pass
        _GUI_LOCK_SOCK = None


def _win_embed_python() -> str:
    if not sys.platform.startswith("win"):
        return ""
    for base in (os.environ.get("CINECUT_BUNDLE_RESOURCES", ""), BUNDLE_ROOT, ROOT):
        if not base:
            continue
        for exe in ("pythonw.exe", "python.exe"):
            cand = os.path.join(base, "python_embed", exe)
            if os.path.isfile(cand):
                return cand
    return ""


def _python_cmd(py_exe: str, *args: str) -> list:
    """Runs child Python scripts cleanly (using pythonw.exe on Windows so child sys.executable never re-launches GUI host)."""
    if sys.platform.startswith("win"):
        wp = _win_embed_python()
        if wp and args and args[0] != os.path.join(ROOT, "desktop_app", "launcher.py"):
            return [wp, *args]
    host_bin = (os.environ.get("CINECUT_HOST_BINARY") or "").strip()
    if host_bin and os.path.isfile(host_bin) and os.path.abspath(py_exe).lower() == os.path.abspath(host_bin).lower():
        return [host_bin, "--py", *args]
    return [py_exe, *args]


def _relaunch_self(py_exe: str, extra_args: list) -> None:
    """Safely relaunches launcher across macOS, Linux, and Windows (avoiding Windows execv space-splitting bugs)."""
    _release_gui_instance_lock()
    script_p = os.path.join(ROOT, "desktop_app", "launcher.py")
    host_bin = (os.environ.get("CINECUT_HOST_BINARY") or "").strip()
    if host_bin and os.path.isfile(host_bin):
        if os.name == "nt":
            cmd = [host_bin, *extra_args]
            subprocess.Popen(cmd, cwd=ROOT, creationflags=0x08000000)
            os._exit(0)
        cmd = [host_bin, "--py", script_p, *extra_args]
        os.execv(cmd[0], cmd)
    cmd = _python_cmd(py_exe, script_p, *extra_args)
    if os.name == "nt":
        subprocess.Popen(cmd, cwd=ROOT, creationflags=0x08000000)
        os._exit(0)
    os.execv(cmd[0], cmd)


def main():
    os.chdir(ROOT)
    if not _acquire_gui_instance_lock():
        print("[CineCut] Another CineCut Studio window is already running; skipping duplicate launch.")
        return
    if "--update-only" in sys.argv:
        if "--skip-update" not in sys.argv:
            check_and_apply_auto_update()
        return
    ensure_os_permissions()
    hw = get_machine_fingerprint()
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["CINECUT_BUYER_APP"] = "1"
    env["CINECUT_MANAGED_BY_LAUNCHER"] = "1"
    env["CINECUT_HW_FINGERPRINT"] = hw["fingerprint"]
    env["CINECUT_HW_HOST"] = hw["hostname"]
    env["CINECUT_HW_OS"] = hw["os_platform"]
    try:
        cfg_now = json.load(open(os.path.join(ROOT, "desktop_app", "config.json"), "r", encoding="utf-8"))
        env["CINECUT_APP_VERSION"] = str(cfg_now.get("version") or "1.0.0")
        env["CINECUT_APP_COMMIT_SHA"] = str(cfg_now.get("commit_sha") or "")
    except Exception:
        pass

    port = free_port()
    py_exe = ensure_deps()
    host_cur = (os.environ.get("CINECUT_HOST_BINARY") or sys.executable).strip() or sys.executable
    if os.path.abspath(py_exe).lower() != os.path.abspath(host_cur).lower() and "--reexec" not in sys.argv:
        _relaunch_self(py_exe, ["--skip-update", "--reexec"])
    _heal_boot_vault_if_corrupt(py_exe)
    bin_dir = os.path.join(ROOT, "assets", "bin")
    exe_name = "ffmpeg.exe" if sys.platform.startswith("win") else "ffmpeg"
    dst_ff = os.path.join(bin_dir, exe_name)
    if os.path.isfile(dst_ff) and os.path.getsize(dst_ff) >= 100000:
        env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
    else:
        try:
            import imageio_ffmpeg
            ff_src = imageio_ffmpeg.get_ffmpeg_exe()
            if ff_src and os.path.isfile(ff_src):
                ff_dir = os.path.dirname(ff_src)
                if ff_dir:
                    env["PATH"] = ff_dir + os.pathsep + env.get("PATH", "")
                os.makedirs(bin_dir, exist_ok=True)
                shutil.copy2(ff_src, dst_ff)
                if not sys.platform.startswith("win"):
                    os.chmod(dst_ff, 0o755)
                env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
        except Exception:
            pass
    print(f"[CineCut] Launching AI engine on http://127.0.0.1:{port}/studio (Device: {hw['hostname']})")
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    log_path = os.path.join(ROOT, "logs", "app_launch.log")
    log_fp = open(log_path, "w", encoding="utf-8")
    kw = {"cwd": ROOT, "env": env, "stdout": log_fp, "stderr": subprocess.STDOUT}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000
    srv = subprocess.Popen(_python_cmd(py_exe, "main.py", "web", "--host", "127.0.0.1", "--port", str(port)), **kw)
    relaunch_flag = [False]
    marker_file = os.path.join(ROOT, "data", ".relaunch_requested")
    try:
        used_native = False
        if "--no-gui" not in sys.argv:
            used_native = _run_desktop_window(port, srv, log_fp, log_path, relaunch_flag)
        if not used_native:
            if wait_health(f"http://127.0.0.1:{port}/api/health", proc=srv):
                if "--no-gui" not in sys.argv:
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
            while srv.poll() is None:
                if os.path.exists(marker_file):
                    try:
                        os.remove(marker_file)
                    except OSError:
                        pass
                    relaunch_flag[0] = True
                    break
                time.sleep(0.55)
    except KeyboardInterrupt:
        pass
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=3)
        except Exception:
            try:
                srv.kill()
            except Exception:
                pass
        try:
            log_fp.close()
        except Exception:
            pass

    if relaunch_flag[0]:
        extra = ["--skip-update", "--reexec"]
        if "--no-gui" in sys.argv:
            extra.append("--no-gui")
        _relaunch_self(py_exe, extra)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except BaseException as exc:
        if isinstance(exc, SystemExit) and exc.code in (0, None):
            sys.exit(0)
        import traceback
        try:
            os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
            with open(os.path.join(ROOT, "logs", "crash.log"), "w", encoding="utf-8") as cf:
                cf.write(traceback.format_exc())
        except Exception:
            pass
        _notify_crash_dialog(f"CineCut Studio startup error:\n{exc}\n\nDetails saved in logs/crash.log")
