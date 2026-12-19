#!/usr/bin/env python3
"""
Cross-Platform Release Packager for CineCut Studio (All-AI Offline Edition).
Packages compiled protected Python modules + desktop_app Electron/Python shell +
bundled offline AI weights on EVERY OS:
- macOS: YuNet ONNX, YOLOv8n, EasyOCR, Faster-Whisper, + Apple Silicon Llama-3.2-3B-Instruct-4bit (MLX)
- Windows & Linux: YuNet ONNX, YOLOv8n, EasyOCR, Faster-Whisper, + Cross-Platform Llama-3.2-3B-Instruct-IQ4_XS (GGUF)
Sequentially built to keep disk overhead minimal, with buyer Admin Panel completely disabled.
"""
import glob
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from build_protected import build_protected_release

RELEASES_DIR = os.path.abspath(os.path.join("dist", "releases"))
DIST_PROTECTED = os.path.abspath("dist_protected")


def _release_version() -> str:
    """Use the desktop config as the single release-version source."""
    import json
    with open(os.path.join(ROOT, "desktop_app", "config.json"), encoding="utf-8") as fp:
        return str(json.load(fp).get("version") or "1.0.0").lstrip("v")


def _stage_common_vision_whisper(stage_dir: str) -> None:
    models_dst = os.path.join(stage_dir, "assets", "models")
    os.makedirs(models_dst, exist_ok=True)

    easy_src = os.path.expanduser("~/.EasyOCR/model")
    if os.path.isdir(easy_src):
        shutil.copytree(easy_src, os.path.join(models_dst, "easyocr", "model"), dirs_exist_ok=True)

    hf_src = os.path.expanduser("~/.cache/huggingface/hub/models--Systran--faster-whisper-tiny")
    if os.path.isdir(hf_src):
        shutil.copytree(
            hf_src,
            os.path.join(models_dst, "hf_cache", "hub", "models--Systran--faster-whisper-tiny"),
            dirs_exist_ok=True,
        )


def _resolve_gguf_file() -> str:
    for repo_dir in ("models--Qwen--Qwen2.5-1.5B-Instruct-GGUF", "models--unsloth--Qwen3-0.6B-GGUF", "models--Qwen--Qwen2.5-0.5B-Instruct-GGUF", "models--bartowski--Llama-3.2-3B-Instruct-GGUF"):
        snaps_root = os.path.expanduser(f"~/.cache/huggingface/hub/{repo_dir}/snapshots")
        if not os.path.isdir(snaps_root):
            continue
        for d in sorted(os.listdir(snaps_root), reverse=True):
            cands = sorted(glob.glob(os.path.join(snaps_root, d, "*.gguf")))
            if cands:
                q4 = next((c for c in cands if "q4_k_m" in c.lower()), cands[0])
                p = os.path.realpath(q4)
                if os.path.isfile(p):
                    return p
    return ""


def _resolve_hima_files() -> list:
    from video_editor.hima_tts_engine import ensure_hima_model_downloaded, _HIMA_REQUIRED_FILES
    hdir = ensure_hima_model_downloaded()
    out = []
    for rel in _HIMA_REQUIRED_FILES:
        fp = os.path.join(hdir, rel)
        if os.path.isfile(fp):
            out.append((fp, f"assets/models/hima_te_int8/{rel}"))
    return out


def _resolve_mlx_files() -> list:
    for repo_dir in ("models--mlx-community--Qwen2.5-1.5B-Instruct-4bit", "models--mlx-community--Qwen3-0.6B-4bit", "models--mlx-community--Qwen2.5-0.5B-Instruct-4bit", "models--mlx-community--Llama-3.2-3B-Instruct-4bit"):
        snaps_root = os.path.expanduser(f"~/.cache/huggingface/hub/{repo_dir}/snapshots")
        if not os.path.isdir(snaps_root):
            continue
        snaps = sorted(d for d in os.listdir(snaps_root) if os.path.isdir(os.path.join(snaps_root, d)))
        if not snaps:
            continue
        snap_src = os.path.join(snaps_root, snaps[-1])
        out = []
        for fname in os.listdir(snap_src):
            if fname.endswith(".incomplete"):
                continue
            p = os.path.realpath(os.path.join(snap_src, fname))
            if os.path.isfile(p):
                out.append((p, fname))
        if out:
            return out
    return []


def _prepare_stage(stage_dir: str) -> None:
    if os.path.exists(stage_dir):
        shutil.rmtree(stage_dir)
    shutil.copytree(DIST_PROTECTED, stage_dir)

    for sub in ("temp", "output", "logs"):
        p = os.path.join(stage_dir, sub)
        if os.path.exists(p):
            shutil.rmtree(p)
        os.makedirs(p, exist_ok=True)

    data_dst = os.path.join(stage_dir, "data")
    os.makedirs(data_dst, exist_ok=True)
    for stale in ("editor_templates.json", "licensing_db.json", "store_orders.json", "activated_licenses.json", "activated_licenses.enc", "templates_vault.enc"):
        sp = os.path.join(data_dst, stale)
        if os.path.exists(sp):
            os.remove(sp)

    _stage_common_vision_whisper(stage_dir)

    desk_dst = os.path.join(stage_dir, "desktop_app")
    os.makedirs(desk_dst, exist_ok=True)
    for fname in ("package.json", "main.js", "hardware_id.js", "config.json", "splash.html", "launcher.py"):
        src_f = os.path.join("desktop_app", fname)
        if os.path.exists(src_f):
            shutil.copy2(src_f, os.path.join(desk_dst, fname))

    # Stamp current HEAD commit into staged config.json so fresh releases match latest patch SHA
    try:
        import json as _json
        head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        cfg_dst = os.path.join(desk_dst, "config.json")
        if head_sha and os.path.exists(cfg_dst):
            cfg_data = _json.load(open(cfg_dst, "r", encoding="utf-8"))
            cfg_data["commit_sha"] = head_sha
            with open(cfg_dst, "w", encoding="utf-8") as cf:
                _json.dump(cfg_data, cf, indent=2)
    except Exception:
        pass

    with open(os.path.join(stage_dir, "README_INSTALL.txt"), "w", encoding="utf-8") as fp:
        fp.write(
            "CineCut Studio Desktop App (All-AI Bundled Edition)\n"
            "===================================================\n"
            "Includes sealed engine + CineCut Lite AI across every OS:\n"
            "  - CineCut Lite AI (0.6B) Director Engine (offline)\n"
            "  - CineCut Face & Subject Tracker\n"
            "  - CineCut Title Card Scanner & Multilingual Voice AI\n\n"
            "Quick Launch:\n"
            "  - macOS:   Double-click 'CineCut Studio.command'\n"
            "  - Windows: Double-click 'CineCut Studio.bat'\n"
            "  - Linux:   Run './CineCut-Studio.sh'\n"
        )


def _zip_dir(src_dir: str, zip_path: str, extra_files: list = None, root_name: str = "CineCut-Studio", inner_sub: str = "") -> None:
    """Streams staged dir + direct LLM snapshot files cleanly without duplicate copies or RAM spikes."""
    def _join_arc(*parts):
        clean = [p.strip("/") for p in parts if p and p.strip("/")]
        return "/".join(clean)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
        for base, _, files in os.walk(src_dir):
            for fn in files:
                full = os.path.join(base, fn)
                rel = os.path.relpath(full, src_dir)
                arc = _join_arc(root_name, inner_sub, rel)
                ctype = zipfile.ZIP_STORED if fn.endswith((".gguf", ".safetensors", ".onnx", ".pt", ".pth", ".bin")) else zipfile.ZIP_DEFLATED
                zinfo = zipfile.ZipInfo.from_file(full, arcname=arc)
                zinfo.compress_type = ctype
                with open(full, "rb") as rf, zf.open(zinfo, "w") as wf:
                    shutil.copyfileobj(rf, wf, length=1024 * 1024)
        for src_p, arc_rel in (extra_files or []):
            arc = _join_arc(root_name, inner_sub, arc_rel)
            ctype = zipfile.ZIP_STORED if src_p.endswith((".gguf", ".safetensors")) else zipfile.ZIP_DEFLATED
            zinfo = zipfile.ZipInfo.from_file(src_p, arcname=arc)
            zinfo.compress_type = ctype
            with open(src_p, "rb") as rf, zf.open(zinfo, "w") as wf:
                shutil.copyfileobj(rf, wf, length=1024 * 1024)


def _targz_dir(src_dir: str, tgz_path: str, extra_files: list = None, inner_sub: str = ".runtime", top_files: list = None) -> None:
    with tarfile.open(tgz_path, "w:gz", compresslevel=1) as tf:
        runtime_arc = f"CineCut-Studio/{inner_sub}".rstrip("/")
        tf.add(src_dir, arcname=runtime_arc)
        for src_p, arc_rel in (extra_files or []):
            tf.add(src_p, arcname=f"{runtime_arc}/{arc_rel}")
        for src_p, top_rel in (top_files or []):
            tf.add(src_p, arcname=f"CineCut-Studio/{top_rel}")


def _build_windows_exe(out_exe: str) -> None:
    if not os.path.exists("assets/icons/AppIcon.ico") and os.path.exists("public/apple-touch-icon.png"):
        from PIL import Image
        os.makedirs("assets/icons", exist_ok=True)
        Image.open("public/apple-touch-icon.png").convert("RGBA").save(
            "assets/icons/AppIcon.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        )
    res_o = os.path.abspath(os.path.join("temp", "win_icon.o"))
    rc_dir = os.path.abspath("scripts")
    subprocess.run(["x86_64-w64-mingw32-windres", f"--include-dir={rc_dir}", "scripts/win_icon.rc", "-O", "coff", "-o", res_o], check=True)
    subprocess.run(
        ["x86_64-w64-mingw32-gcc", "-O2", "-Wall", "-municode", "-mwindows", "scripts/win_launcher.c", res_o, "-lole32", "-lshell32", "-luser32", "-o", out_exe],
        check=True,
    )
    if os.path.exists(res_o):
        os.remove(res_o)


def _build_macos_app_bundle(stage_resources: str, app_dir: str, mlx_extra: list) -> None:
    if os.path.exists(app_dir):
        shutil.rmtree(app_dir)
    contents = os.path.join(app_dir, "Contents")
    macos_dir = os.path.join(contents, "MacOS")
    res_dir = os.path.join(contents, "Resources")
    os.makedirs(macos_dir, exist_ok=True)
    shutil.copytree(stage_resources, res_dir, dirs_exist_ok=True)

    # Embed MLX 3B weights directly into Contents/Resources/assets/models/llama_3b_mlx/
    for src_p, arc_rel in mlx_extra:
        dst_p = os.path.join(res_dir, arc_rel)
        os.makedirs(os.path.dirname(dst_p), exist_ok=True)
        shutil.copy2(src_p, dst_p)

    # Copy crisp monochrome AppIcon.icns
    icns_src = os.path.abspath("assets/icons/AppIcon.icns")
    if os.path.exists(icns_src):
        shutil.copy2(icns_src, os.path.join(res_dir, "AppIcon.icns"))

    # Compile Universal macOS Mach-O launcher binary (Apple Silicon arm64 + Intel x86_64)
    bin_out = os.path.join(macos_dir, "CineCut Studio")
    subprocess.run(
        ["clang", "-O2", "-arch", "arm64", "-arch", "x86_64", "scripts/mac_launcher.c", "-o", bin_out],
        check=True,
    )
    os.chmod(bin_out, 0o755)

    # Write Apple Info.plist
    plist_txt = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>CineCut Studio</string>
  <key>CFBundleDisplayName</key><string>CineCut Studio</string>
  <key>CFBundleIdentifier</key><string>com.cinecut.studio</string>
  <key>CFBundleVersion</key><string>__VERSION__</string>
  <key>CFBundleShortVersionString</key><string>__VERSION__</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>CineCut Studio</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>NSDownloadsFolderUsageDescription</key><string>CineCut Studio needs Downloads access to save rendered videos and import clips you select.</string>
  <key>NSDocumentsFolderUsageDescription</key><string>CineCut Studio needs Documents access when you select videos from Documents.</string>
  <key>NSDesktopFolderUsageDescription</key><string>CineCut Studio needs Desktop access when you select clips from your Desktop.</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSUIElement</key><false/>
</dict>
</plist>
""".replace("__VERSION__", _release_version())
    with open(os.path.join(contents, "Info.plist"), "w", encoding="utf-8") as fp:
        fp.write(plist_txt)

    ent_p = os.path.abspath(os.path.join("temp", "entitlements.plist"))
    with open(ent_p, "w", encoding="utf-8") as efp:
        efp.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>\n'
            '  <key>com.apple.security.cs.allow-jit</key><true/>\n'
            '  <key>com.apple.security.cs.allow-unsigned-executable-memory</key><true/>\n'
            '  <key>com.apple.security.cs.disable-library-validation</key><true/>\n'
            '  <key>com.apple.security.network.client</key><true/>\n'
            '  <key>com.apple.security.network.server</key><true/>\n'
            '  <key>com.apple.security.files.user-selected.read-write</key><true/>\n'
            '</dict></plist>\n'
        )
    sign_id = os.environ.get("APPLE_SIGN_IDENTITY", "").strip()
    if not sign_id:
        try:
            ids_out = subprocess.check_output(["security", "find-identity", "-v", "-p", "codesigning"], text=True)
            for ln in ids_out.splitlines():
                if "Developer ID Application:" in ln and '"' in ln:
                    sign_id = ln.split('"')[1]
                    break
        except Exception:
            pass
    if sign_id:
        print(f"[macOS Sign] Signing app with '{sign_id}' (hardened runtime)...")
        subprocess.run(["codesign", "--force", "--deep", "--options", "runtime", "--entitlements", ent_p, "--timestamp", "--sign", sign_id, app_dir], check=True)
    else:
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", app_dir], check=True)
    if os.path.exists(ent_p):
        os.remove(ent_p)
    return sign_id


def build_all_releases(mac_only: bool = False) -> None:
    os.makedirs(RELEASES_DIR, exist_ok=True)
    build_protected_release(use_pyarmor=False, sealed_buyer=True)

    stage = os.path.abspath(os.path.join("temp", "release_stage_one"))
    _prepare_stage(stage)
    try:
        import json as _json
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        cfg_p = os.path.join(stage, "desktop_app", "config.json")
        if os.path.isfile(cfg_p):
            cfg_d = _json.load(open(cfg_p, "r", encoding="utf-8"))
            cfg_d["commit_sha"] = sha
            cfg_d["version"] = _release_version()
            with open(cfg_p, "w", encoding="utf-8") as cfp:
                _json.dump(cfg_d, cfp, indent=2)
    except Exception:
        pass
    if os.path.exists(DIST_PROTECTED):
        shutil.rmtree(DIST_PROTECTED, ignore_errors=True)

    clear_list = ("CineCut-Studio-macOS.zip", "CineCut-Studio-macOS.dmg") if mac_only else ("CineCut-Studio-Windows.zip", "CineCut-Studio-Linux.tar.gz", "CineCut-Studio-macOS.zip", "CineCut-Studio-macOS.dmg")
    for old_name in clear_list:
        old_p = os.path.join(RELEASES_DIR, old_name)
        if os.path.exists(old_p):
            os.remove(old_p)

    gguf_extra = []
    if not mac_only:
        # 1. Windows ZIP: ONLY `CineCut Studio.exe` (with embedded icon) + `_internal/` runtime folder!
        gguf_src = _resolve_gguf_file()
        gguf_extra = [(gguf_src, f"assets/models/cinecut_ai_gguf/{os.path.basename(gguf_src)}")] if gguf_src else []
        win_exe = os.path.abspath(os.path.join("temp", "CineCut Studio.exe"))
        _build_windows_exe(win_exe)
        win_zip = os.path.join(RELEASES_DIR, "CineCut-Studio-Windows.zip")
        _zip_dir(stage, win_zip, extra_files=gguf_extra, root_name="CineCut-Studio", inner_sub="_internal")
        with zipfile.ZipFile(win_zip, "a", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
            zf.write(win_exe, arcname="CineCut-Studio/CineCut Studio.exe")
        os.remove(win_exe)
        print(f"[PACKAGED] {win_zip} ({os.path.getsize(win_zip)/(1024*1024):.1f} MB)")

        # 2. Linux TAR.GZ: clean top-level `CineCut Studio` + `.desktop` launcher + hidden `.runtime/`
        lin_launcher = os.path.abspath(os.path.join("temp", "CineCut Studio"))
        with open(lin_launcher, "w", encoding="utf-8") as fp:
            fp.write("#!/usr/bin/env bash\nset -e\ncd \"$(dirname \"$(readlink -f \"$0\")\")/.runtime\"\npython3 desktop_app/launcher.py\n")
        os.chmod(lin_launcher, os.stat(lin_launcher).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        desk_path = os.path.abspath(os.path.join("temp", "CineCutStudio.desktop"))
        with open(desk_path, "w", encoding="utf-8") as fp:
            fp.write(
                "[Desktop Entry]\nType=Application\nName=CineCut Studio\n"
                "Exec=bash -c 'cd \"$(dirname %k)\" && ./\"CineCut Studio\"'\n"
                "Icon=cinecut\nCategories=AudioVideo;Video;\nTerminal=false\n"
            )
        lin_tgz = os.path.join(RELEASES_DIR, "CineCut-Studio-Linux.tar.gz")
        top_lin = [(lin_launcher, "CineCut Studio"), (desk_path, "CineCutStudio.desktop")]
        if os.path.exists("public/apple-touch-icon.png"):
            top_lin.append((os.path.abspath("public/apple-touch-icon.png"), ".icon.png"))
        _targz_dir(stage, lin_tgz, extra_files=gguf_extra, inner_sub=".runtime", top_files=top_lin)
        os.remove(lin_launcher)
        os.remove(desk_path)
        print(f"[PACKAGED] {lin_tgz} ({os.path.getsize(lin_tgz)/(1024*1024):.1f} MB)")

    # 3. macOS ZIP + DMG: Pure native `CineCut Studio.app` (signed with Developer ID + auto-notarized if keychain profile ready)
    mlx_extra = [(p, f"assets/models/cinecut_ai_mlx/{fn}") for p, fn in _resolve_mlx_files()] + _resolve_hima_files()
    mac_app = os.path.abspath(os.path.join("temp", "CineCut Studio.app"))
    sign_id = _build_macos_app_bundle(stage, mac_app, mlx_extra)
    if mac_only:
        shutil.rmtree(stage, ignore_errors=True)
    mac_zip = os.path.join(RELEASES_DIR, "CineCut-Studio-macOS.zip")
    mac_dmg = os.path.join(RELEASES_DIR, "CineCut-Studio-macOS.dmg")
    if os.path.exists(mac_dmg):
        os.remove(mac_dmg)

    notary_profile = os.environ.get("APPLE_NOTARY_PROFILE", "cinecut-notary").strip()
    has_notary = False
    if notary_profile:
        chk = subprocess.run(["xcrun", "notarytool", "history", "--keychain-profile", notary_profile], capture_output=True, text=True)
        has_notary = (chk.returncode == 0)

    if has_notary:
        print(f"[macOS Notarize] Creating DMG & submitting to Apple Notary ({notary_profile})...")
        dmg_stage = os.path.abspath(os.path.join("temp", "_dmg_stage"))
        shutil.rmtree(dmg_stage, ignore_errors=True)
        os.makedirs(dmg_stage, exist_ok=True)
        shutil.copytree(mac_app, os.path.join(dmg_stage, "CineCut Studio.app"), symlinks=True)
        os.symlink("/Applications", os.path.join(dmg_stage, "Applications"))
        subprocess.run([
            "hdiutil", "create", "-volname", "CineCut Studio", "-srcfolder", dmg_stage,
            "-ov", "-format", "UDZO", mac_dmg,
        ], check=True)
        shutil.rmtree(dmg_stage, ignore_errors=True)
        if sign_id:
            subprocess.run(["codesign", "--force", "--timestamp", "--sign", sign_id, mac_dmg], check=True)
        subprocess.run(["xcrun", "notarytool", "submit", mac_dmg, "--keychain-profile", notary_profile, "--wait"], check=True)
        subprocess.run(["xcrun", "stapler", "staple", mac_dmg], check=True)
        # Extract stapled .app from notarized DMG so .zip also ships with a verified ticket
        mnt = os.path.abspath(os.path.join("temp", "_dmg_mnt"))
        shutil.rmtree(mnt, ignore_errors=True)
        subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", mnt, mac_dmg], check=True)
        try:
            shutil.rmtree(mac_app, ignore_errors=True)
            shutil.copytree(os.path.join(mnt, "CineCut Studio.app"), mac_app, symlinks=True)
        finally:
            subprocess.run(["hdiutil", "detach", mnt, "-quiet"], check=False)
        subprocess.run(["xcrun", "stapler", "staple", mac_app], check=False)
        print(f"[PACKAGED & NOTARIZED] {mac_dmg} ({os.path.getsize(mac_dmg)/(1024*1024):.1f} MB)")

    subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", mac_app, mac_zip], check=True)
    shutil.rmtree(mac_app, ignore_errors=True)
    print(f"[PACKAGED] {mac_zip} ({os.path.getsize(mac_zip)/(1024*1024):.1f} MB)")

    shutil.rmtree(stage, ignore_errors=True)
    if os.path.exists(DIST_PROTECTED):
        shutil.rmtree(DIST_PROTECTED, ignore_errors=True)
    print("ALL RELEASES FINISHED IN:", RELEASES_DIR)


if __name__ == "__main__":
    build_all_releases(mac_only=("--mac-only" in sys.argv))
