#!/usr/bin/env python3
"""Clean cross-platform CI staging helpers (avoids YAML shell quoting pitfalls)."""
import json
import os
import subprocess
import sys
import zipfile


def stamp_commit(config_path: str, sha: str, version: str = "") -> None:
    if os.path.exists(config_path):
        data = json.load(open(config_path, "r", encoding="utf-8"))
        data["commit_sha"] = sha.strip()
        if version and version.strip():
            data["version"] = version.strip().lstrip("v")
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
        "__pycache__", "*.pdb", "ensurepip", "idlelib", "turtledemo", "pydoc_data",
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
    # Ensure VC++ runtime DLLs sit alongside pythonw.exe so fresh Windows 10/11 PCs never hit DLL load failures
    if sys.platform.startswith("win"):
        sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        for dll in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll", "msvcp140_1.dll", "concrt140.dll", "vcomp140.dll"):
            sd = os.path.join(sys32, dll)
            dd = os.path.join(dst_dir, dll)
            if os.path.isfile(sd) and not os.path.exists(dd):
                try:
                    shutil.copy2(sd, dd)
                except OSError:
                    pass
    # Keep pip & core packages intact so OTA updates can self-install; prune tests/headers/caches so Setup & MSIX fit <2 GiB cleanly
    sp = os.path.join(dst_dir, "Lib", "site-packages")
    for prune in (
        "torch/include",
        "torch/test",
        "torch/share",
        "matplotlib/mpl-data/sample_data",
        "scipy/tests",
        "sklearn/tests",
        "numpy/tests",
        "pandas/tests",
        "transformers/testing_utils.py",
    ):
        pp = os.path.join(sp, *prune.split("/"))
        if os.path.isdir(pp):
            shutil.rmtree(pp, ignore_errors=True)
        elif os.path.isfile(pp):
            try:
                os.remove(pp)
            except OSError:
                pass
    for base, dirs, files in os.walk(sp):
        for dn in list(dirs):
            if dn in ("__pycache__", "tests", "testing"):
                shutil.rmtree(os.path.join(base, dn), ignore_errors=True)
                dirs.remove(dn)


def install_win_llama_server(dest_dir: str) -> bool:
    """Downloads official prebuilt llama-server.exe + CPU runtime DLLs (SSE4.2..Zen4) cleanly."""
    import io
    import urllib.request
    os.makedirs(dest_dir, exist_ok=True)
    srv_exe = os.path.join(dest_dir, "llama-server.exe")
    if os.path.isfile(srv_exe) and os.path.getsize(srv_exe) > 4096:
        return True
    pinned_url = "https://github.com/ggml-org/llama.cpp/releases/download/b13360/llama-b13360-bin-win-cpu-x64.zip"
    dl_url = None
    try:
        headers = {"User-Agent": "CineCut-Studio-Builder"}
        gh_tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
        if gh_tok:
            headers["Authorization"] = f"Bearer {gh_tok}"
        req = urllib.request.Request("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=3", headers=headers)
        with urllib.request.urlopen(req, timeout=12) as r:
            rels = json.loads(r.read().decode("utf-8"))
        dl_url = next(
            (a.get("browser_download_url") for rel in rels for a in rel.get("assets", []) if a.get("name", "").endswith("-bin-win-cpu-x64.zip")),
            None,
        )
    except Exception:
        dl_url = None
    dl_url = dl_url or pinned_url
    try:
        with urllib.request.urlopen(urllib.request.Request(dl_url, headers={"User-Agent": "CineCut-Studio-Builder"}), timeout=120) as rz:
            zf = zipfile.ZipFile(io.BytesIO(rz.read()))
        for member in zf.namelist():
            bn = os.path.basename(member)
            if not bn:
                continue
            low = bn.lower()
            keep_dll = low.endswith(".dll")
            if low == "llama-server.exe" or keep_dll:
                out_p = os.path.join(dest_dir, bn)
                with zf.open(member) as src_f, open(out_p, "wb") as dst_f:
                    dst_f.write(src_f.read())
        return os.path.isfile(srv_exe) and os.path.getsize(srv_exe) > 4096
    except Exception as exc:
        print(f"[CI] Warning: could not bundle llama-server.exe: {exc}")
        return False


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
CloseApplications=force
RestartApplications=no
Compression=lzma2/normal
SolidCompression=yes
[Files]
Source: "stage_win\\CineCut-Studio\\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{{group}}\\CineCut Studio"; Filename: "{{app}}\\CineCut Studio.exe"; IconFilename: "{{app}}\\_internal\\assets\\icons\\AppIcon.ico"
Name: "{{autodesktop}}\\CineCut Studio"; Filename: "{{app}}\\CineCut Studio.exe"; IconFilename: "{{app}}\\_internal\\assets\\icons\\AppIcon.ico"
[Run]
Filename: "{{app}}\\CineCut Studio.exe"; Description: "Launch CineCut Studio"; Flags: nowait postinstall skipifsilent
[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  AppDir: String;
  PsCmd: String;
begin
  Result := '';
  AppDir := ExpandConstant('{{app}}');
  StringChangeEx(AppDir, '''', '''''', True);
  PsCmd := '-NoProfile -WindowStyle Hidden -Command "Get-CimInstance Win32_Process | Where-Object {{ $_.ExecutablePath -and $_.ExecutablePath.StartsWith(''' + AppDir + ''', [System.StringComparison]::OrdinalIgnoreCase) }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}"';
  Exec('powershell.exe', PsCmd, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(600);
end;
"""
    with open(out_iss, "w", encoding="utf-8") as fp:
        fp.write(txt)


def write_msix_manifest_and_assets(msix_root: str, app_dir: str, icon_src: str, version: str = "1.0.2") -> None:
    """Stages Windows Store / Microsoft Partner Center MSIX layout cleanly from staged app dir."""
    import shutil
    from PIL import Image

    os.makedirs(msix_root, exist_ok=True)
    # Copy app payload directly into MSIX package root
    for item in os.listdir(app_dir):
        s = os.path.join(app_dir, item)
        d = os.path.join(msix_root, item)
        if os.path.isdir(s):
            shutil.copytree(s, d, dirs_exist_ok=True)
        elif os.path.isfile(s):
            shutil.copy2(s, d)

    assets_dir = os.path.join(msix_root, "Assets")
    os.makedirs(assets_dir, exist_ok=True)
    im = Image.open(icon_src).convert("RGBA")
    for fname, (w, h) in (
        ("StoreLogo.png", (50, 50)),
        ("Square44x44Logo.png", (44, 44)),
        ("Square150x150Logo.png", (150, 150)),
    ):
        im.resize((w, h), Image.Resampling.LANCZOS).save(os.path.join(assets_dir, fname))

    wide = Image.new("RGBA", (310, 150), (9, 9, 11, 255))
    emblem = im.resize((104, 104), Image.Resampling.LANCZOS)
    wide.paste(emblem, ((310 - 104) // 2, (150 - 104) // 2), emblem)
    wide.save(os.path.join(assets_dir, "Wide310x150Logo.png"))

    parts = [p for p in str(version).lstrip("v").split(".") if p.isdigit()]
    while len(parts) < 4:
        parts.append("0")
    win_ver = ".".join(parts[:4])

    manifest = f"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
         xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
         xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
         IgnorableNamespaces="uap rescap">
  <Identity Name="CineCutStudio.Desktop" Publisher="CN=CineCutStudio" Version="{win_ver}" ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>CineCut Studio</DisplayName>
    <PublisherDisplayName>CineCut Studio</PublisherDisplayName>
    <Logo>Assets\\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.17763.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources>
    <Resource Language="en-us" />
  </Resources>
  <Applications>
    <Application Id="CineCutStudio" Executable="CineCut Studio.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="CineCut Studio"
                          Description="AI Movie Review &amp; Recap Studio"
                          BackgroundColor="#09090b"
                          Square150x150Logo="Assets\\Square150x150Logo.png"
                          Square44x44Logo="Assets\\Square44x44Logo.png">
        <uap:DefaultTile Wide310x150Logo="Assets\\Wide310x150Logo.png" />
      </uap:VisualElements>
    </Application>
  </Applications>
  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
"""
    with open(os.path.join(msix_root, "AppxManifest.xml"), "w", encoding="utf-8") as fp:
        fp.write(manifest)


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
        stamp_commit(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "")
    elif cmd == "install-win":
        install_win_embed_deps(sys.argv[2], sys.argv[3])
    elif cmd == "copy-win-rt":
        copy_win_runtime(sys.argv[2])
    elif cmd == "install-win-llama":
        ok = install_win_llama_server(sys.argv[2])
        if not ok:
            sys.exit(1)
    elif cmd == "win-zip":
        make_win_zip(sys.argv[2], sys.argv[3])
    elif cmd == "inno-iss":
        write_inno_iss(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "1.0.1")
    elif cmd == "msix-stage":
        write_msix_manifest_and_assets(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else "1.0.2")
    elif cmd == "lin-sh":
        write_linux_launcher(sys.argv[2])
