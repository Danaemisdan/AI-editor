"""
Cross-platform OS Permission Checker & Prompter (macOS / Windows / Linux).
Verifies local storage folder access (Downloads, Desktop, Movies/Videos), workspace
read/write permissions, and media tooling readiness, triggering native OS folder
permission prompts when requested.
"""

import os
import platform
import shutil
import subprocess
import sys
from typing import Any, Dict, List


def _probe_dir_readable(path: str) -> str:
    """Returns 'granted', 'denied', or 'missing' by testing directory listing."""
    if not os.path.exists(path):
        return "missing"
    try:
        os.listdir(path)
        return "granted"
    except PermissionError:
        return "denied"
    except OSError:
        return "denied"


def _probe_dir_writable(path: str) -> str:
    try:
        os.makedirs(path, exist_ok=True)
        probe_file = os.path.join(path, ".cinecut_perm_test")
        with open(probe_file, "w", encoding="utf-8") as fp:
            fp.write("ok")
        os.remove(probe_file)
        return "granted"
    except PermissionError:
        return "denied"
    except OSError:
        return "denied"


def get_monitored_user_dirs() -> List[Dict[str, str]]:
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        candidates = [
            ("downloads", "Downloads Folder", os.path.join(home, "Downloads")),
            ("movies", "Movies Folder", os.path.join(home, "Movies")),
            ("desktop", "Desktop Folder", os.path.join(home, "Desktop")),
        ]
    elif sys.platform.startswith("win"):
        candidates = [
            ("downloads", "Downloads Folder", os.path.join(home, "Downloads")),
            ("videos", "Videos Folder", os.path.join(home, "Videos")),
            ("desktop", "Desktop Folder", os.path.join(home, "Desktop")),
        ]
    else:
        candidates = [
            ("downloads", "Downloads Folder", os.path.join(home, "Downloads")),
            ("videos", "Videos Folder", os.path.join(home, "Videos")),
            ("desktop", "Desktop Folder", os.path.join(home, "Desktop")),
        ]
    return [{"id": cid, "label": lbl, "path": p} for cid, lbl, p in candidates]


def check_pc_permissions(root_dir: str = ".") -> Dict[str, Any]:
    """Non-destructive check returning current status of local storage and media tools."""
    items: List[Dict[str, Any]] = []
    os_name = platform.system()

    temp_status = _probe_dir_writable(os.path.join(root_dir, "temp"))
    out_status = _probe_dir_writable(os.path.join(root_dir, "output"))
    items.append({
        "id": "workspace_storage",
        "label": "App Workspace Storage (temp/ & output/)",
        "description": "Required to save imported clips, renders, and previews.",
        "status": "granted" if (temp_status == "granted" and out_status == "granted") else "denied",
        "hint": "Ensure the CineCut Studio folder is in a user-writable directory." if (temp_status != "granted" or out_status != "granted") else "",
    })

    folder_statuses = []
    denied_folders = []
    for d in get_monitored_user_dirs():
        st = _probe_dir_readable(d["path"])
        if st != "missing":
            folder_statuses.append({"label": d["label"], "path": d["path"], "status": st})
            if st == "denied":
                denied_folders.append(d["label"])

    items.append({
        "id": "local_folders",
        "label": "Local Folders & Drag-and-Drop Access",
        "description": "Allows importing video files cleanly from Downloads, Desktop, and Movies/Videos.",
        "status": "denied" if denied_folders else "granted",
        "folders": folder_statuses,
        "hint": (
            f"macOS System Settings -> Privacy & Security -> Files and Folders -> allow {', '.join(denied_folders)}."
            if (sys.platform == "darwin" and denied_folders)
            else (f"Allow folder access for {', '.join(denied_folders)} in Windows Security / Folder Access." if denied_folders else "")
        ),
    })

    has_ffmpeg = bool(shutil.which("ffmpeg"))
    if not has_ffmpeg:
        try:
            import imageio_ffmpeg
            has_ffmpeg = bool(imageio_ffmpeg.get_ffmpeg_exe())
        except Exception:
            has_ffmpeg = False

    has_ytdlp = False
    try:
        import yt_dlp  # noqa: F401
        has_ytdlp = True
    except Exception:
        has_ytdlp = bool(shutil.which("yt-dlp"))

    items.append({
        "id": "media_engine",
        "label": "Media Downloader & Video Engine",
        "description": "Enables YouTube, Public Google Drive, and direct video link downloads + FFmpeg processing.",
        "status": "granted" if (has_ffmpeg and has_ytdlp) else "denied",
        "hint": "Missing ffmpeg or yt-dlp runtime." if not (has_ffmpeg and has_ytdlp) else "",
    })

    all_granted = all(i["status"] == "granted" for i in items)
    return {
        "os": f"{os_name} {platform.release()}",
        "all_granted": all_granted,
        "permissions": items,
    }


def request_pc_permissions(root_dir: str = ".", open_os_settings_if_denied: bool = True) -> Dict[str, Any]:
    """
    Explicitly exercises OS folder access so macOS/Windows prompts the user with native
    folder access dialogs when needed, and optionally opens OS privacy settings if denied.
    """
    res = check_pc_permissions(root_dir=root_dir)
    if not res["all_granted"] and open_os_settings_if_denied:
        try:
            if sys.platform == "darwin":
                # Open Files & Folders privacy pane if any folder was denied by TCC
                local_item = next((i for i in res["permissions"] if i["id"] == "local_folders"), None)
                if local_item and local_item["status"] == "denied":
                    subprocess.Popen(
                        ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
            elif sys.platform.startswith("win"):
                local_item = next((i for i in res["permissions"] if i["id"] == "local_folders"), None)
                if local_item and local_item["status"] == "denied":
                    subprocess.Popen(
                        ["cmd", "/c", "start", "ms-settings:privacy-broadfilesystemaccess"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
        except Exception:
            pass
    return res
