#!/usr/bin/env python3
"""Clean cross-platform CI staging helpers (avoids YAML shell quoting pitfalls)."""
import json
import os
import subprocess
import sys
import zipfile


def stamp_commit(config_path: str, sha: str) -> None:
    if os.path.exists(config_path):
        data = json.load(open(config_path, "r", encoding="utf-8"))
        data["commit_sha"] = sha.strip()
        with open(config_path, "w", encoding="utf-8") as fp:
            json.dump(data, fp, indent=2)


def install_win_embed_deps(py_exe: str, req_file: str) -> None:
    subprocess.check_call([py_exe, "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])
    # Install strict CPU-only PyTorch/torchvision first so PyPI CUDA wheels (~2.5 GB) are never pulled
    subprocess.check_call([
        py_exe, "-m", "pip", "install", "--no-cache-dir", "--no-warn-script-location",
        "--index-url", "https://download.pytorch.org/whl/cpu", "torch", "torchvision",
    ])
    llama_idx = ["--extra-index-url", "https://abetlen.github.io/llama-cpp-python/whl/cpu"]
    lines = [
        ln.split("#", 1)[0].strip()
        for ln in open(req_file, "r", encoding="utf-8").read().splitlines()
    ]
    core = [
        ln.split(";")[0].strip()
        for ln in lines
        if ln and "llama-cpp-python" not in ln and "mlx-lm" not in ln and not ln.lower().startswith("torch")
    ]
    if core:
        subprocess.check_call([
            py_exe, "-m", "pip", "install", "--no-cache-dir", "--no-warn-script-location",
            "--upgrade-strategy", "only-if-needed", *core,
        ])
    # Install prebuilt binary wheel of llama-cpp-python cleanly (skip source build if unavailable)
    res = subprocess.run([py_exe, "-m", "pip", "install", "--no-cache-dir", "--only-binary=:all:", *llama_idx, "llama-cpp-python"])
    if res.returncode != 0:
        print("[CI] Prebuilt llama-cpp-python wheel not matched; continuing cleanly with fallback director.")


def copy_win_runtime(dst_dir: str) -> None:
    import shutil
    src_root = sys.base_prefix
    os.makedirs(dst_dir, exist_ok=True)
    skip_top = {"Doc", "include", "libs", "tcl", "Tools"}
    skip_tree = shutil.ignore_patterns(
        "__pycache__", "*.pdb", "test", "tests", "ensurepip", "idlelib", "turtledemo", "pydoc_data",
    )
    for fn in os.listdir(src_root):
        s = os.path.join(src_root, fn)
        d = os.path.join(dst_dir, fn)
        if fn in skip_top:
            continue
        if os.path.isdir(s):
            shutil.copytree(s, d, dirs_exist_ok=True, ignore=skip_tree)
        elif os.path.isfile(s):
            shutil.copy2(s, d)
    # Strip heavy dev-only & unused dataset dirs inside site-packages to keep Setup.exe well below 2 GiB
    sp = os.path.join(dst_dir, "Lib", "site-packages")
    for prune in (
        "pip", "setuptools", "wheel",
        "torch/include", "torch/test", "torch/share", "torch/testing", "torch/csrc",
        "skimage/data", "matplotlib/mpl-data/sample_data",
    ):
        pp = os.path.join(sp, *prune.split("/"))
        if os.path.exists(pp):
            shutil.rmtree(pp, ignore_errors=True)


def make_win_zip(src_stage_dir: str, out_zip: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(out_zip)), exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
        for base, _, files in os.walk(src_stage_dir):
            for fn in files:
                full = os.path.join(base, fn)
                arc = os.path.relpath(full, src_stage_dir).replace("\\", "/")
                store = fn.endswith(".gguf")
                zinfo = zipfile.ZipInfo.from_file(full, arcname=arc)
                zinfo.compress_type = zipfile.ZIP_STORED if store else zipfile.ZIP_DEFLATED
                with open(full, "rb") as rf, zf.open(zinfo, "w") as wf:
                    while True:
                        chunk = rf.read(1024 * 1024)
                        if not chunk:
                            break
                        wf.write(chunk)


def write_inno_iss(out_iss: str, version: str = "1.0.1") -> None:
    txt = f"""[Setup]
AppName=CineCut Studio
AppVersion={version}
DefaultDirName={{localappdata}}\\Programs\\CineCut Studio
DefaultGroupName=CineCut Studio
OutputDir=dist\\releases
OutputBaseFilename=CineCut-Studio-Windows-Setup
SetupIconFile=assets\\icons\\AppIcon.ico
UninstallDisplayIcon={{app}}\\CineCut Studio.exe
PrivilegesRequired=lowest
Compression=lzma2/normal
SolidCompression=yes
[Files]
Source: "stage_win\\CineCut-Studio\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{{group}}\\CineCut Studio"; Filename: "{{app}}\\CineCut Studio.exe"; IconFilename: "{{app}}\\_internal\\assets\\icons\\AppIcon.ico"
Name: "{{autodesktop}}\\CineCut Studio"; Filename: "{{app}}\\CineCut Studio.exe"; IconFilename: "{{app}}\\_internal\\assets\\icons\\AppIcon.ico"
[Run]
Filename: "{{app}}\\CineCut Studio.exe"; Description: "Launch CineCut Studio"; Flags: nowait postinstall skipifsilent
"""
    with open(out_iss, "w", encoding="utf-8") as fp:
        fp.write(txt)


def write_linux_launcher(out_sh: str) -> None:
    txt = (
        "#!/usr/bin/env bash\n"
        "set -e\n"
        'cd "$(dirname "$(readlink -f "$0")")/.runtime"\n'
        "python3 desktop_app/launcher.py\n"
    )
    with open(out_sh, "w", encoding="utf-8") as fp:
        fp.write(txt)
    os.chmod(out_sh, 0o755)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "stamp":
        stamp_commit(sys.argv[2], sys.argv[3])
    elif cmd == "install-win":
        install_win_embed_deps(sys.argv[2], sys.argv[3])
    elif cmd == "copy-win-rt":
        copy_win_runtime(sys.argv[2])
    elif cmd == "win-zip":
        make_win_zip(sys.argv[2], sys.argv[3])
    elif cmd == "inno-iss":
        write_inno_iss(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "1.0.1")
    elif cmd == "lin-sh":
        write_linux_launcher(sys.argv[2])
