#!/usr/bin/env python3
"""
Slum Art Automation - Source Code Protector & Packager
Prepares an obfuscated, compiled release build for distribution without raw source code.
1. Compiles all proprietary Python modules (video_editor, fleet_manager, viral_scout, phone_poster) into bytecode (.pyc) or PyArmor encrypted binaries.
2. Strips raw .py files so recipient cannot read source code.
3. Preserves static assets, web dashboards, styles, sounds, and launcher script.
"""

import os
import shutil
import compileall
import sys

DIST_PROTECTED = os.path.abspath("dist_protected")
PACKAGES_TO_PROTECT = ["video_editor", "fleet_manager", "viral_scout", "phone_poster"]
ASSETS_TO_COPY = ["assets", "styles", "fleet_manager/static", "config.yaml", "requirements.txt"]

def build_protected_release(use_pyarmor: bool = False):
    print("=" * 65)
    print("SLUM ART PROTECTED RELEASE BUILDER")
    print("=" * 65)

    if os.path.exists(DIST_PROTECTED):
        shutil.rmtree(DIST_PROTECTED)
    os.makedirs(DIST_PROTECTED, exist_ok=True)

    if use_pyarmor:
        try:
            import pyarmor
            print("[1/3] Obfuscating with PyArmor (AES-256 Bytecode Encryption)...")
            os.system(f"pyarmor gen -O {DIST_PROTECTED} main.py {' '.join(PACKAGES_TO_PROTECT)}")
        except ImportError:
            print("[1/3] PyArmor not found. Falling back to compiled bytecode (.pyc) distribution...")
            use_pyarmor = False

    if not use_pyarmor:
        print("[1/3] Compiling source code to optimized Python bytecode (.pyc)...")
        # Copy packages to dist_protected
        for pkg in PACKAGES_TO_PROTECT:
            src_pkg = os.path.abspath(pkg)
            dst_pkg = os.path.join(DIST_PROTECTED, pkg)
            shutil.copytree(src_pkg, dst_pkg)

        # Copy main.py and fleet_cli.py
        shutil.copy2("main.py", os.path.join(DIST_PROTECTED, "main.py"))
        if os.path.exists("fleet_cli.py"):
            shutil.copy2("fleet_cli.py", os.path.join(DIST_PROTECTED, "fleet_cli.py"))

        # Compile all .py files to .pyc in place with optimize=2
        compileall.compile_dir(DIST_PROTECTED, force=True, legacy=True, optimize=2)

        # Remove all raw .py files inside protected packages
        print("[2/3] Stripping raw .py source files from release directory...")
        for root, dirs, files in os.walk(DIST_PROTECTED):
            # Don't delete top-level main.py if it's the launcher, or compile it too
            for file in files:
                if file.endswith(".py") and root != DIST_PROTECTED:
                    os.remove(os.path.join(root, file))

    # Copy static assets & templates
    print("[3/3] Copying static assets, web templates, styles, and configs...")
    for item in ASSETS_TO_COPY:
        src = os.path.abspath(item)
        dst = os.path.join(DIST_PROTECTED, item)
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        elif os.path.isfile(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)

    # Ensure runtime directories exist
    os.makedirs(os.path.join(DIST_PROTECTED, "temp"), exist_ok=True)
    os.makedirs(os.path.join(DIST_PROTECTED, "output"), exist_ok=True)
    os.makedirs(os.path.join(DIST_PROTECTED, "data"), exist_ok=True)

    print("\nSUCCESS: Protected release created at:")
    print(f"  {DIST_PROTECTED}")
    print("\nRecipient can run:")
    print("  cd dist_protected && python3 main.py web --port 8001")
    print("Proprietary modules contain ZERO readable source code.\n")

if __name__ == "__main__":
    pyarmor_flag = "--pyarmor" in sys.argv
    build_protected_release(use_pyarmor=pyarmor_flag)
