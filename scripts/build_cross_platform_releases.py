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
import sys
import tarfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from build_protected import build_protected_release

RELEASES_DIR = os.path.abspath(os.path.join("dist", "releases"))
DIST_PROTECTED = os.path.abspath("dist_protected")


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
    snaps_root = os.path.expanduser("~/.cache/huggingface/hub/models--bartowski--Llama-3.2-3B-Instruct-GGUF/snapshots")
    if not os.path.isdir(snaps_root):
        return ""
    for d in sorted(os.listdir(snaps_root), reverse=True):
        cands = glob.glob(os.path.join(snaps_root, d, "*.gguf"))
        if cands:
            p = os.path.realpath(cands[0])
            if os.path.isfile(p):
                return p
    return ""


def _resolve_mlx_files() -> list:
    snaps_root = os.path.expanduser("~/.cache/huggingface/hub/models--mlx-community--Llama-3.2-3B-Instruct-4bit/snapshots")
    if not os.path.isdir(snaps_root):
        return []
    snaps = sorted(d for d in os.listdir(snaps_root) if os.path.isdir(os.path.join(snaps_root, d)))
    if not snaps:
        return []
    snap_src = os.path.join(snaps_root, snaps[-1])
    out = []
    for fname in os.listdir(snap_src):
        if fname.endswith(".incomplete"):
            continue
        p = os.path.realpath(os.path.join(snap_src, fname))
        if os.path.isfile(p):
            out.append((p, fname))
    return out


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

    with open(os.path.join(stage_dir, "README_INSTALL.txt"), "w", encoding="utf-8") as fp:
        fp.write(
            "CineCut Studio Desktop App (All-AI Bundled Edition)\n"
            "===================================================\n"
            "Includes compiled engine + ALL Offline AI Models on every OS:\n"
            "  - Llama-3.2-3B-Instruct 3B LLM (MLX on macOS / GGUF on Windows & Linux)\n"
            "  - YuNet Face Detector + YOLOv8n Tracker\n"
            "  - EasyOCR Title Card Scanner + Faster-Whisper Multilingual ASR\n\n"
            "Quick Launch:\n"
            "  - macOS:   Double-click 'CineCut Studio.command'\n"
            "  - Windows: Double-click 'CineCut Studio.bat'\n"
            "  - Linux:   Run './CineCut-Studio.sh'\n"
        )


def _zip_dir(src_dir: str, zip_path: str, extra_files: list = None) -> None:
    """Streams staged dir + direct LLM snapshot files cleanly without duplicate copies or RAM spikes."""
    root_name = "CineCut-Studio"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as zf:
        for base, _, files in os.walk(src_dir):
            for fn in files:
                full = os.path.join(base, fn)
                rel = os.path.relpath(full, src_dir)
                ctype = zipfile.ZIP_STORED if fn.endswith((".gguf", ".safetensors", ".onnx", ".pt", ".pth", ".bin")) else zipfile.ZIP_DEFLATED
                zf.write(full, arcname=os.path.join(root_name, rel), compress_type=ctype)
        for src_p, arc_rel in (extra_files or []):
            ctype = zipfile.ZIP_STORED if src_p.endswith((".gguf", ".safetensors")) else zipfile.ZIP_DEFLATED
            zf.write(src_p, arcname=os.path.join(root_name, arc_rel), compress_type=ctype)


def _targz_dir(src_dir: str, tgz_path: str, extra_files: list = None) -> None:
    with tarfile.open(tgz_path, "w:gz", compresslevel=1) as tf:
        tf.add(src_dir, arcname="CineCut-Studio")
        for src_p, arc_rel in (extra_files or []):
            tf.add(src_p, arcname=os.path.join("CineCut-Studio", arc_rel))


def build_all_releases() -> None:
    os.makedirs(RELEASES_DIR, exist_ok=True)
    build_protected_release(use_pyarmor=False, sealed_buyer=True)

    stage = os.path.abspath(os.path.join("temp", "release_stage_one"))
    _prepare_stage(stage)
    if os.path.exists(DIST_PROTECTED):
        shutil.rmtree(DIST_PROTECTED, ignore_errors=True)

    # Clear old zip/tar before packaging sequentially so disk stays clean
    for old_name in ("CineCut-Studio-Windows.zip", "CineCut-Studio-Linux.tar.gz", "CineCut-Studio-macOS.zip"):
        old_p = os.path.join(RELEASES_DIR, old_name)
        if os.path.exists(old_p):
            os.remove(old_p)

    # Stream cross-platform Llama-3.2-3B GGUF directly into Windows & Linux bundles (0 duplicate stage copy!)
    gguf_src = _resolve_gguf_file()
    gguf_extra = [(gguf_src, f"assets/models/llama_3b_gguf/{os.path.basename(gguf_src)}")] if gguf_src else []

    # 2. Windows ZIP (Full AI: GGUF 3B LLM + YuNet + YOLOv8n + EasyOCR + Whisper)
    bat_path = os.path.join(stage, "CineCut Studio.bat")
    with open(bat_path, "w", encoding="utf-8") as fp:
        fp.write("@echo off\r\ncd /d \"%~dp0\"\r\npython desktop_app\\launcher.py\r\nif errorlevel 1 pause\r\n")
    win_zip = os.path.join(RELEASES_DIR, "CineCut-Studio-Windows.zip")
    _zip_dir(stage, win_zip, extra_files=gguf_extra)
    os.remove(bat_path)
    print(f"[PACKAGED] {win_zip} ({os.path.getsize(win_zip)/(1024*1024):.1f} MB)")

    # 3. Linux TAR.GZ (Full AI: GGUF 3B LLM + YuNet + YOLOv8n + EasyOCR + Whisper)
    sh_path = os.path.join(stage, "CineCut-Studio.sh")
    with open(sh_path, "w", encoding="utf-8") as fp:
        fp.write("#!/usr/bin/env bash\nset -e\ncd \"$(dirname \"$(readlink -f \"$0\")\")\"\npython3 desktop_app/launcher.py\n")
    os.chmod(sh_path, os.stat(sh_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    desk_path = os.path.join(stage, "CineCutStudio.desktop")
    with open(desk_path, "w", encoding="utf-8") as fp:
        fp.write(
            "[Desktop Entry]\nType=Application\nName=CineCut Studio\n"
            "Exec=bash -c 'cd \"$(dirname %k)\" && ./CineCut-Studio.sh'\n"
            "Categories=AudioVideo;Video;\nTerminal=false\n"
        )
    lin_tgz = os.path.join(RELEASES_DIR, "CineCut-Studio-Linux.tar.gz")
    _targz_dir(stage, lin_tgz, extra_files=gguf_extra)
    os.remove(sh_path)
    os.remove(desk_path)
    print(f"[PACKAGED] {lin_tgz} ({os.path.getsize(lin_tgz)/(1024*1024):.1f} MB)")

    # 4. macOS ZIP (Full AI: Apple Silicon MLX 3B LLM streamed directly + YuNet + YOLOv8n + EasyOCR + Whisper)
    mlx_extra = [(p, f"assets/models/llama_3b_mlx/{fn}") for p, fn in _resolve_mlx_files()]
    cmd_path = os.path.join(stage, "CineCut Studio.command")
    with open(cmd_path, "w", encoding="utf-8") as fp:
        fp.write("#!/bin/bash\ncd \"$(dirname \"$0\")\"\npython3 desktop_app/launcher.py\n")
    os.chmod(cmd_path, os.stat(cmd_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    mac_zip = os.path.join(RELEASES_DIR, "CineCut-Studio-macOS.zip")
    _zip_dir(stage, mac_zip, extra_files=mlx_extra)
    print(f"[PACKAGED] {mac_zip} ({os.path.getsize(mac_zip)/(1024*1024):.1f} MB)")

    shutil.rmtree(stage, ignore_errors=True)
    if os.path.exists(DIST_PROTECTED):
        shutil.rmtree(DIST_PROTECTED, ignore_errors=True)
    print("ALL RELEASES FINISHED IN:", RELEASES_DIR)


if __name__ == "__main__":
    build_all_releases()
