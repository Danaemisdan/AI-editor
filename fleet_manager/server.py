"""
Slum Art Master Control Center Server v10.0
Apple iMovie-Grade NLE Timeline Studio with Local AI Co-Pilot:
- Auto-Captions with Faster-Whisper & Live Transcript Editor
- Multiple Viral Font Styles (Impact, Arial Black, Montserrat, Bebas Neue, Helvetica, Futura)
- OpenCV Smart Caption Placement (Top vs Bottom based on visual action/video content)
- Interactive Timeline with Clip Inspector: Trim Start/End, Split at Playhead, Duration Sliders, Reorder
- Image Duration Adjustments (0.5s - 15s) & Ken Burns Motion Pan/Zoom
- Live Hover-to-Play Clip Pool & Desktop Drag & Drop Import
- Multi-Track Timeline: V1 (Footages & Photos), A1 (Music with Auto-Ducking), O1 (Overlays & Subtitles)
- Local AI Hook Director (Llama-3.2-3B) & 9:16 Vertical Video Renderer
- 1,000+ Distributed Android Device Fleet Controller with Phone Heads-Up Notification Alerts
"""

import os
import sys
import time
from datetime import datetime
import uuid
import json
import shutil
import re
import asyncio
import threading
import logging
import subprocess
import socket
from typing import Dict, Any, Optional, List
import urllib.request
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from PIL import Image

def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.1)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "192.168.1.22"

from .device_registry import DeviceRegistry
from .tunnel_manager import TunnelManager
from video_editor import VideoEditorPipeline, StyleLearner, HardwareOptimizer
from video_editor.multi_clip_composer import MultiClipComposer
from video_editor.music_scout import MusicScout
from video_editor.music_catalog import get_annotated_catalog, find_catalog_track, download_catalog_track, ONLINE_MUSIC_CATALOG
from video_editor.sfx_catalog import get_sfx_catalog, find_sfx_item, SFX_CATALOG
from video_editor.subtitle_generator import SubtitleGenerator, PRESETS
from video_editor.audio_transcriber import AudioTranscriber
from video_editor.llm_director import LLMDirector
import cv2

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("ControlCenter")

app = FastAPI(title="Slum Art Autonomous Production Hub", version="10.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

registry = DeviceRegistry()
tunnel_manager = TunnelManager(local_port=8001)
llm_director = LLMDirector(defer_load=True)
MEDIA_DIR = os.path.abspath("output")
TEMP_DIR = os.path.abspath("temp")
STYLES_DIR = os.path.abspath("styles")
MUSIC_DIR = os.path.abspath("assets/music")
SOUNDS_DIR = os.path.abspath("assets/sounds")
WATERMARK_DIR = os.path.abspath("assets/watermarks")
THUMBS_DIR = os.path.abspath("temp/thumbs")
DIST_DIR = os.path.abspath("dist")
DATA_DIR = os.path.abspath("data")
STATIC_DIR = os.path.abspath("fleet_manager/static")
APK_PATH = os.path.abspath("dist/SlumArtFleetAgent.apk")

def _safe_makedirs(path: str) -> None:
    """Safely ensures writable directory even if legacy symlinks or Windows NTFS junctions exist at target."""
    if os.path.isdir(path) and not os.path.islink(path):
        try:
            st = os.lstat(path)
            if not (getattr(st, "st_reparse_tag", 0) or (getattr(st, "st_file_attributes", 0) & 0x400)):
                return
        except OSError:
            return
    # If path is a symlink or Windows NTFS junction, remove pointer cleanly without touching target files
    try:
        if os.path.islink(path):
            os.unlink(path)
        elif os.path.lexists(path):
            if sys.platform.startswith("win"):
                subprocess.run(["cmd", "/c", "rmdir", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
            elif os.path.isfile(path):
                os.remove(path)
    except OSError:
        pass
    try:
        os.makedirs(path, exist_ok=True)
    except FileExistsError:
        # Handle live NTFS junctions where os.makedirs raises WinError 183 despite target existing
        if os.path.isdir(path):
            return
        raise


for _d in (MEDIA_DIR, TEMP_DIR, STYLES_DIR, MUSIC_DIR, SOUNDS_DIR, WATERMARK_DIR, THUMBS_DIR, DIST_DIR, DATA_DIR):
    _safe_makedirs(_d)

@app.on_event("startup")
async def on_server_startup():
    def _warm_local_ai():
        try:
            from video_editor.low_spec_optimizer import HardwareOptimizer
            HardwareOptimizer.apply_runtime_memory_caps()
        except Exception as e:
            logger.warning(f"Deferred local AI optimization note: {e}")

    def auto_boot_tunnel():
        if os.environ.get("CINECUT_BUYER_APP") == "1":
            return
        try:
            lan_ip = get_lan_ip()
            logger.info(f"Auto-starting Cloudflare Tunnel on server startup for lan_ip={lan_ip}...")
            tunnel_manager.start_tunnel(lan_ip=lan_ip)
        except Exception as e:
            logger.warning(f"Error auto-starting tunnel: {e}")
    threading.Thread(target=_warm_local_ai, daemon=True).start()
    if os.environ.get("CINECUT_BUYER_APP") != "1":
        threading.Thread(target=auto_boot_tunnel, daemon=True).start()

fleet_activity_logs: List[Dict[str, Any]] = []
_activity_log_lock = asyncio.Lock()
_activity_log_counter = 0

async def add_fleet_activity_log(device_id: str, model: str, level: str, message: str, task_id: Optional[str] = None):
    global _activity_log_counter
    async with _activity_log_lock:
        _activity_log_counter += 1
        now_str = datetime.now().strftime("%H:%M:%S")
        entry = {
            "id": _activity_log_counter,
            "time": now_str,
            "device_id": device_id,
            "model": model,
            "level": level,
            "message": message,
            "task_id": task_id
        }
        fleet_activity_logs.append(entry)
        if len(fleet_activity_logs) > 200:
            fleet_activity_logs.pop(0)

def get_or_create_thumbnail(file_path: str, filename: str) -> Optional[str]:
    thumb_name = filename + ".jpg"
    thumb_path = os.path.join(THUMBS_DIR, thumb_name)
    if not os.path.exists(thumb_path) and os.path.exists(file_path):
        try:
            from video_editor.runtime_paths import run_ffmpeg
            cmd = ["ffmpeg", "-y", "-ss", "00:00:01", "-i", file_path, "-vframes", "1", "-vf", "scale=480:-1", thumb_path]
            run_ffmpeg(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except Exception:
            return None
    return f"/media/thumb/{thumb_name}" if os.path.exists(thumb_path) else None

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
ALL_MEDIA_EXT = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS

VIDEO_INFO_CACHE: Dict[str, Any] = {}

def get_media_info(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {"duration": 3.0, "width": 1080, "height": 1920, "media_type": "video"}
    ext = os.path.splitext(path)[1].lower()
    mtime = os.path.getmtime(path)
    if path in VIDEO_INFO_CACHE and VIDEO_INFO_CACHE[path].get("mtime") == mtime:
        return VIDEO_INFO_CACHE[path]["info"]

    if ext in IMAGE_EXTENSIONS:
        try:
            with Image.open(path) as img:
                w, h = img.size
            info = {"duration": 3.0, "width": w, "height": h, "media_type": "image"}
            VIDEO_INFO_CACHE[path] = {"mtime": mtime, "info": info}
            return info
        except Exception:
            return {"duration": 3.0, "width": 1080, "height": 1920, "media_type": "image"}

    from video_editor.runtime_paths import probe_media
    pm = probe_media(path, timeout_sec=15.0)
    info = {
        "duration": round(float(pm.get("duration") or 0.0), 2),
        "width": int(pm.get("width") or 1080),
        "height": int(pm.get("height") or 1920),
        "media_type": "video",
    }
    if info["duration"] > 0.0:
        VIDEO_INFO_CACHE[path] = {"mtime": mtime, "info": info}
    return info

# ==========================================
# ASSETS & MEDIA POOL ENDPOINTS (FOLDER-AWARE)
# ==========================================

FOLDERS_FILE = os.path.join(TEMP_DIR, "folders.json")

def load_folders_data():
    default_data = {
        "folders": ["Footage", "Photos", "YouTube & Web", "Exported Renders"],
        "file_folders": {}
    }
    if os.path.exists(FOLDERS_FILE):
        try:
            with open(FOLDERS_FILE, "r") as fp:
                data = json.load(fp)
                if "folders" not in data or not isinstance(data["folders"], list):
                    data["folders"] = default_data["folders"]
                if "file_folders" not in data or not isinstance(data["file_folders"], dict):
                    data["file_folders"] = {}
                return data
        except Exception:
            return default_data
    return default_data

def save_folders_data(data):
    try:
        with open(FOLDERS_FILE, "w") as fp:
            json.dump(data, fp, indent=2)
    except Exception as e:
        logger.error(f"Error saving folders: {e}")

@app.get("/api/editor/raw-files")
async def get_raw_files():
    folders_data = load_folders_data()
    folders = folders_data["folders"]
    file_folders = folders_data["file_folders"]

    files = []
    seen = set()
    for directory in [TEMP_DIR, MEDIA_DIR]:
        if os.path.exists(directory):
            for f in sorted(os.listdir(directory)):
                ext = os.path.splitext(f)[1].lower()
                is_export = (directory == MEDIA_DIR or f.endswith("_viral.mp4"))
                f_lower = f.lower()
                if (ext in ALL_MEDIA_EXT and 
                    not f.startswith("norm_") and 
                    not f.startswith("temp_") and 
                    not f.startswith("conv_") and 
                    not f.startswith("thumb_") and 
                    not f.startswith("action_thumb_") and 
                    not f_lower.startswith("slum_art_") and
                    not f_lower.startswith("badge") and
                    not f_lower.startswith("watermark") and
                    not f.startswith("clean_") and 
                    not f.endswith(".mkv.part")):
                    if f not in seen:
                        seen.add(f)
                        p = os.path.join(directory, f)
                        info = get_media_info(p)
                        size_kb = os.path.getsize(p) // 1024

                        # Determine folder:
                        if f in file_folders and file_folders[f] in folders:
                            folder = file_folders[f]
                        elif is_export:
                            folder = "Exported Renders"
                        elif f.startswith("yt_"):
                            folder = "YouTube & Web"
                        elif info["media_type"] == "image":
                            folder = "Photos"
                        else:
                            folder = "Footage"

                        clip_role = "body"

                        files.append({
                            "name": f,
                            "media_type": info["media_type"],
                            "size_kb": size_kb,
                            "duration": info["duration"],
                            "width": info["width"],
                            "height": info["height"],
                            "url": f"/media/{f}",
                            "thumb_url": get_or_create_thumbnail(p, f) if info["media_type"] == "video" else f"/media/{f}",
                            "location": "temp" if directory == TEMP_DIR else "output",
                            "folder": folder,
                            "role": clip_role
                        })
    return {"files": files, "folders": folders}

class CreateFolderRequest(BaseModel):
    name: str

@app.post("/api/editor/folders/create")
async def create_folder_endpoint(req: CreateFolderRequest):
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Folder name cannot be empty")
    data = load_folders_data()
    if name not in data["folders"]:
        data["folders"].append(name)
        save_folders_data(data)
    return {"status": "success", "folders": data["folders"]}

class MoveFolderRequest(BaseModel):
    filename: str
    folder: str

@app.post("/api/editor/folders/move")
async def move_folder_endpoint(req: MoveFolderRequest):
    data = load_folders_data()
    if req.folder not in data["folders"]:
        data["folders"].append(req.folder)
    data["file_folders"][req.filename] = req.folder
    save_folders_data(data)
    return {"status": "success", "filename": req.filename, "folder": req.folder}

class DeleteFolderRequest(BaseModel):
    name: str

@app.post("/api/editor/folders/delete")
async def delete_folder_endpoint(req: DeleteFolderRequest):
    name = req.name.strip()
    system_folders = {"Footage", "Photos", "YouTube & Web", "Exported Renders"}
    if name in system_folders:
        raise HTTPException(status_code=400, detail=f"Cannot delete system folder '{name}'")
    data = load_folders_data()
    if name in data["folders"]:
        data["folders"].remove(name)
    # Clear folder assignment for any files in this deleted folder
    for fn, fld in list(data["file_folders"].items()):
        if fld == name:
            del data["file_folders"][fn]
    save_folders_data(data)
    return {"status": "success", "folders": data["folders"]}

class DeleteFileRequest(BaseModel):
    filename: str

@app.post("/api/editor/delete-file")
async def delete_file_endpoint(req: DeleteFileRequest):
    deleted = False
    base_name = os.path.splitext(req.filename)[0]
    for directory in [TEMP_DIR, MEDIA_DIR]:
        if not os.path.exists(directory):
            continue
        for f in list(os.listdir(directory)):
            if f == req.filename or f.startswith(f"{base_name}_") or f.startswith(f"{base_name}."):
                p = os.path.join(directory, f)
                try:
                    if os.path.isdir(p):
                        shutil.rmtree(p)
                    else:
                        os.remove(p)
                    deleted = True
                except Exception as e:
                    logger.error(f"Error removing {p}: {e}")
    # Also clean from folders mapping
    data = load_folders_data()
    if req.filename in data["file_folders"]:
        del data["file_folders"][req.filename]
        save_folders_data(data)
    if deleted:
        return {"status": "deleted", "filename": req.filename}
    raise HTTPException(status_code=404, detail="File not found")

class ClearFilesRequest(BaseModel):
    folder: Optional[str] = None

@app.post("/api/editor/clear-files")
async def clear_files_endpoint(req: Optional[ClearFilesRequest] = None):
    target_folder = req.folder if req else None
    folders_data = load_folders_data()
    deleted_count = 0
    for directory in [TEMP_DIR, MEDIA_DIR]:
        if not os.path.exists(directory):
            continue
        for f in list(os.listdir(directory)):
            ext = os.path.splitext(f)[1].lower()
            if ext in ALL_MEDIA_EXT or f.endswith((".json", ".ass", ".txt", ".mkv")):
                p = os.path.join(directory, f)
                should_del = True
                if target_folder and target_folder != "all":
                    file_folder = folders_data["file_folders"].get(f)
                    if not file_folder:
                        if directory == MEDIA_DIR or f.endswith("_viral.mp4"):
                            file_folder = "Exported Renders"
                        elif f.startswith("yt_"):
                            file_folder = "YouTube & Web"
                        elif ext in IMAGE_EXTENSIONS:
                            file_folder = "Photos"
                        else:
                            file_folder = "Footage"
                    if file_folder != target_folder:
                        should_del = False
                if should_del:
                    try:
                        if os.path.isdir(p):
                            shutil.rmtree(p)
                        else:
                            os.remove(p)
                        deleted_count += 1
                        if f in folders_data["file_folders"]:
                            del folders_data["file_folders"][f]
                    except Exception:
                        pass
    save_folders_data(folders_data)
    return {"status": "cleared", "deleted_count": deleted_count}

class ClipYouTubeRequest(BaseModel):
    url_or_query: str
    start_sec: Optional[float] = 0.0
    duration_sec: Optional[float] = 5.0

@app.post("/api/editor/clip-youtube")
async def clip_youtube_endpoint(req: ClipYouTubeRequest):
    target = req.url_or_query.strip()
    if not target:
        raise HTTPException(status_code=400, detail="YouTube URL or search query required")
    start_t = max(0.0, float(req.start_sec or 0.0))
    dur_t = max(2.0, min(20.0, float(req.duration_sec or 5.0)))
    end_t = start_t + dur_t
    ts_id = int(time.time())

    raw_prefix = os.path.join(TEMP_DIR, f"yt_raw_{ts_id}")
    eff_out_name = f"yt_{ts_id}_clipped.mp4"
    eff_out = os.path.join(TEMP_DIR, eff_out_name)

    is_url = target.startswith("http://") or target.startswith("https://")
    query = target if is_url else f"ytsearch1:{target}"

    def _run_yt_dl():
        import yt_dlp
        opts = {
            "format": "ba*+bv*/b",
            "download_sections": yt_dlp.utils.download_range_func(None, [(float(start_t), float(end_t))]),
            "outtmpl": f"{raw_prefix}.%(ext)s",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([query])
            return ""
        except Exception as dl_e:
            return str(dl_e)

    dl_err = await asyncio.to_thread(_run_yt_dl)

    downloaded_file = None
    for f in os.listdir(TEMP_DIR):
        if f.startswith(f"yt_raw_{ts_id}."):
            downloaded_file = os.path.join(TEMP_DIR, f)
            break

    if not downloaded_file or not os.path.exists(downloaded_file):
        raise HTTPException(status_code=500, detail=f"YouTube download failed: {dl_err[:200]}")

    vf_effect = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=saturation=1.2:contrast=1.05,format=yuv420p"
    cmd_ffmpeg = [
        "ffmpeg", "-y", "-i", downloaded_file,
        "-t", str(dur_t),
        "-vf", vf_effect,
        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        eff_out
    ]
    await asyncio.to_thread(subprocess.run, cmd_ffmpeg, capture_output=True)

    try:
        os.remove(downloaded_file)
    except Exception:
        pass

    data = load_folders_data()
    data["file_folders"][eff_out_name] = "YouTube & Web"
    save_folders_data(data)

    info = get_media_info(eff_out)
    return {
        "status": "success",
        "name": eff_out_name,
        "url": f"/media/{eff_out_name}",
        "duration": info["duration"],
        "media_type": "video",
        "folder": "YouTube & Web"
    }

class AiAutoEditRequest(BaseModel):
    timeline_clips: List[Dict[str, Any]]
    target_duration: Optional[float] = 30.0
    pacing_mode: Optional[str] = "hyper_viral"
    style_name: Optional[str] = "viral_hyper"
    include_bin_media: Optional[bool] = True
    music_track: Optional[str] = "viral_hype_beat.mp3"
    caption_preset: Optional[str] = "hormozi"
    video_mood: Optional[str] = "Hype & Energetic"
    custom_mood_prompt: Optional[str] = None
    music_preference: Optional[str] = "auto_match"
    language: Optional[str] = "en"
    script_style: Optional[str] = "native"

@app.post("/api/editor/ai-auto-edit")
async def ai_auto_edit_endpoint(req: AiAutoEditRequest):
    # Collect available media from media bins (strictly excluding synthetic badges/watermarks)
    available_files = []
    if req.include_bin_media:
        seen = set()
        for directory in [TEMP_DIR, MEDIA_DIR]:
            if os.path.exists(directory):
                for f in sorted(os.listdir(directory)):
                    ext = os.path.splitext(f)[1].lower()
                    f_lower = f.lower()
                    if (ext in ALL_MEDIA_EXT and 
                        not f.startswith("norm_") and 
                        not f.startswith("temp_") and 
                        not f.startswith("conv_") and 
                        not f.startswith("stitched_") and 
                        not f.startswith("thumb_") and 
                        not f.startswith("action_thumb_") and 
                        not f_lower.startswith("slum_art_") and
                        not f_lower.startswith("badge") and
                        not f_lower.startswith("watermark") and
                        not f.endswith(".mkv.part")):
                        if f not in seen:
                            seen.add(f)
                            p = os.path.join(directory, f)
                            info = get_media_info(p)
                            available_files.append({
                                "name": f,
                                "filename": f,
                                "media_type": info["media_type"],
                                "duration": info.get("duration", 3.0)
                            })

    plan = await asyncio.to_thread(
        llm_director.plan_auto_edit,
        req.timeline_clips,
        req.target_duration or 30.0,
        req.pacing_mode or "hyper_viral",
        available_files,
        req.music_track,
        req.video_mood or "Hype & Energetic",
        req.custom_mood_prompt,
        req.music_preference or "auto_match",
        req.language or "en",
        req.script_style or "native",
    )

    edited_clips = plan.get("edited_clips", req.timeline_clips)
    total_dur = plan.get("total_duration", sum(c["duration"] for c in edited_clips))
    chosen_music = plan.get("music_track") or "none"

    return {
        "status": "success",
        "edited_clips": edited_clips,
        "total_duration": total_dur,
        "music_track": chosen_music,
        "music_duration": total_dur,
        "blur_in_duration": 0.45,
        "video_mood": plan.get("video_mood", req.video_mood or "Hype & Energetic"),
        "has_intro_splash": bool(plan.get("has_intro_splash", False)),
        "intro_splash_duration": float(plan.get("intro_splash_duration", 0.0) or 0.0),
        "has_outro_splash": bool(plan.get("has_outro_splash", False)),
        "outro_splash_duration": float(plan.get("outro_splash_duration", 0.0) or 0.0),
        "title_card": plan.get("title_card"),
        "end_credits": plan.get("end_credits"),
        "caption_lines": plan.get("caption_lines", []),
        "recommended_caption_mode": plan.get("recommended_caption_mode", "speech_only"),
        "recommended_caption_preset": plan.get("recommended_caption_preset", req.caption_preset or "hormozi"),
        "recommended_watermark": plan.get("recommended_watermark", "none"),
        "enable_watermark": bool(plan.get("enable_watermark", False)),
        "hook_text": plan.get("hook_text", "Watch this street art transformation."),
        "reasoning": plan.get("reasoning", f"Paced to {total_dur:.0f}s with curiosity hook and dynamic motion."),
        "retention_score": plan.get("retention_score", 96),
        "caption": plan.get("caption", "Watch this street art piece transform!"),
        "hashtags": plan.get("hashtags", ["#streetart", "#slumart", "#viral", "#timelapse"]),
        "sfx_cues": plan.get("sfx_cues", [])
    }

@app.post("/api/editor/upload-multiple")
async def upload_multiple_videos(
    files: List[UploadFile] = File(...),
    folder: Optional[str] = Form(None)
):
    saved = []
    folders_data = load_folders_data()
    target_folder = folder.strip() if folder and folder.strip() and folder.strip() != "all" else None
    if target_folder and target_folder not in folders_data["folders"]:
        folders_data["folders"].append(target_folder)

    for f in files:
        if not f.filename:
            continue
        clean_fn = os.path.basename(f.filename).replace(" ", "_")
        if not clean_fn or clean_fn.startswith(".") or clean_fn == ".DS_Store":
            continue
        ext = os.path.splitext(clean_fn)[1].lower()
        if ext not in ALL_MEDIA_EXT:
            continue
        file_path = os.path.join(TEMP_DIR, clean_fn)
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(f.file, buffer, length=4 * 1024 * 1024)
        info = get_media_info(file_path)

        eff_folder = target_folder
        if not eff_folder:
            eff_folder = "Photos" if info["media_type"] == "image" else "Footage"

        folders_data["file_folders"][clean_fn] = eff_folder

        saved.append({
            "name": clean_fn,
            "media_type": info["media_type"],
            "size_kb": os.path.getsize(file_path) // 1024,
            "duration": info["duration"],
            "width": info["width"],
            "height": info["height"],
            "url": f"/media/{clean_fn}",
            "folder": eff_folder
        })

    save_folders_data(folders_data)
    return {"status": "success", "uploaded": saved}

# ==========================================
# AUTO-CAPTIONS & AI DIRECTOR ENDPOINTS
# ==========================================

class TranscribeCaptionsRequest(BaseModel):
    filename: Optional[str] = None
    timeline_clips: Optional[List[Dict[str, Any]]] = None
    language: Optional[str] = None
    script_style: Optional[str] = "native"

@app.post("/api/editor/transcribe-captions")
async def transcribe_captions_endpoint(req: TranscribeCaptionsRequest):
    transcriber = AudioTranscriber(model_size="base")
    words = []
    full_text_list = []
    has_speech_overall = False

    # 1. Multi-clip timeline transcription: scan all clips that contain dialogue
    if req.timeline_clips and len(req.timeline_clips) > 0:
        current_offset = 0.0
        primary_placement_video = None
        for c in req.timeline_clips:
            fn = c.get("filename", "")
            ext = os.path.splitext(fn)[1].lower()
            clip_dur = float(c.get("duration") or 3.0)
            start_trim = float(c.get("start_trim") or 0.0)

            if ext in VIDEO_EXTENSIONS:
                p = os.path.join(TEMP_DIR, fn)
                if not os.path.exists(p):
                    p = os.path.join(MEDIA_DIR, fn)
                if os.path.exists(p):
                    if not primary_placement_video:
                        primary_placement_video = p
                    try:
                        clip_data = await asyncio.to_thread(transcriber.transcribe_with_words, p, req.language)
                        if clip_data.get("has_speech") and clip_data.get("words"):
                            has_speech_overall = True
                            if clip_data.get("full_text"):
                                full_text_list.append(clip_data["full_text"])
                            for w in clip_data["words"]:
                                ws = float(w.get("start", 0.0))
                                we = float(w.get("end", 0.0))
                                # Only include words spoken within the active trim range
                                if we >= start_trim and ws <= start_trim + clip_dur:
                                    adj_s = round(current_offset + max(0.0, ws - start_trim), 2)
                                    adj_e = round(current_offset + min(clip_dur, we - start_trim), 2)
                                    if adj_e > adj_s:
                                        words.append({
                                            "word": str(w.get("word", "")),
                                            "start": adj_s,
                                            "end": adj_e,
                                            "probability": float(w.get("probability", 1.0))
                                        })
                    except Exception as e:
                        logger.warning(f"Error transcribing clip {fn}: {e}")
            current_offset += clip_dur

        placement_target = primary_placement_video
    else:
        # Single target file
        target_fn = req.filename or "sample_test.mp4"
        p = os.path.join(TEMP_DIR, target_fn)
        if not os.path.exists(p):
            p = os.path.join(MEDIA_DIR, target_fn)
        if not os.path.exists(p):
            raise HTTPException(status_code=404, detail=f"Video file not found: {target_fn}")
        placement_target = p

        try:
            data = await asyncio.to_thread(transcriber.transcribe_with_words, p, req.language)
            if data.get("has_speech") and data.get("words"):
                has_speech_overall = True
                if data.get("full_text"):
                    full_text_list.append(data["full_text"])
                for w in data["words"]:
                    words.append({
                        "word": str(w.get("word", "")),
                        "start": float(w.get("start", 0.0)),
                        "end": float(w.get("end", 0.0)),
                        "probability": float(w.get("probability", 1.0))
                    })
        except Exception as e:
            logger.warning(f"Whisper transcription failed: {e}")

    # 2. Safe zone placement analysis
    placement = "bottom"
    reason = "Default bottom subtitle placement."
    if placement_target and os.path.exists(placement_target):
        try:
            placement = SubtitleGenerator.detect_video_caption_placement(placement_target)
            reason = "Dense visual action in lower area. Recommended: TOP." if placement == "top" else "Upper region has visual focus. Recommended: BOTTOM."
        except Exception:
            pass

    # 3. Format punchy short-form viral segments (2-4 words per card)
    segments = []
    if words and len(words) > 0:
        chunk = []
        line_id = 0
        max_words = 3
        max_gap = 0.5
        for w in words:
            wt = w["word"].strip()
            if not wt:
                continue
            ws = w["start"]
            we = w["end"]
            if chunk:
                if (ws - chunk[-1]["end"] > max_gap) or (len(chunk) >= max_words):
                    raw_line = " ".join([c["word"] for c in chunk])
                    has_indic_tok = any(("\u0c00" <= ch <= "\u0c7f") or ("\u0900" <= ch <= "\u097f") or ("\u0b80" <= ch <= "\u0bff") for ch in raw_line)
                    segments.append({
                        "id": line_id,
                        "start": round(chunk[0]["start"], 2),
                        "end": round(chunk[-1]["end"], 2),
                        "text": raw_line if has_indic_tok else raw_line.upper()
                    })
                    line_id += 1
                    chunk = []
            chunk.append({"word": wt, "start": ws, "end": we})
        if chunk:
            raw_line = " ".join([c["word"] for c in chunk])
            has_indic_tok = any(("\u0c00" <= ch <= "\u0c7f") or ("\u0900" <= ch <= "\u097f") or ("\u0b80" <= ch <= "\u0bff") for ch in raw_line)
            segments.append({
                "id": line_id,
                "start": round(chunk[0]["start"], 2),
                "end": round(chunk[-1]["end"], 2),
                "text": raw_line if has_indic_tok else raw_line.upper()
            })

    full_text = " ".join(full_text_list).strip()

    # 4. Local AI Director Insights (MLX Llama-3.2-3B)
    ai_insights = {}
    if has_speech_overall and segments:
        try:
            ai_insights = await asyncio.to_thread(
                llm_director.analyze_transcript,
                segments,
                full_text,
                req.language or "en",
                req.script_style or "native",
            )
        except Exception as e:
            logger.warning(f"AI Director analysis error: {e}")
            ai_insights = {
                "hook_text": segments[0]["text"],
                "hook_reasoning": "Opening dialogue with direct viewer focus.",
                "retention_score": 92,
                "caption": f"{full_text[:60]}... Watch the full video!",
                "hashtags": ["#streetart", "#slumart", "#viral"]
            }
    else:
        ai_insights = {
            "hook_text": "Watch this mural transformation come alive.",
            "hook_reasoning": "Footage is instrumental visual b-roll without spoken dialogue.",
            "retention_score": 90,
            "caption": "Watch this street art piece transform! Pure creative skill.",
            "hashtags": ["#streetart", "#slumart", "#viral", "#timelapse"]
        }

    return {
        "status": "success",
        "has_speech": has_speech_overall,
        "message": "Speech successfully transcribed." if has_speech_overall else "No spoken dialogue detected in footage.",
        "detected_placement": placement,
        "placement_reason": reason,
        "full_text": full_text,
        "segments": segments,
        "words": words,
        "ai_insights": ai_insights
    }

class AiDirectorRequest(BaseModel):
    filename: Optional[str] = None
    timeline_clips: Optional[List[Dict[str, Any]]] = None
    caption_lines: Optional[List[Dict[str, Any]]] = None

@app.post("/api/editor/ai-director-analyze")
async def ai_director_analyze_endpoint(req: AiDirectorRequest):
    segments = []
    full_text = ""
    if req.caption_lines and len(req.caption_lines) > 0:
        for c in req.caption_lines:
            t = c.get("text", "").strip()
            if t:
                s_val = float(c.get("start", 0.0))
                e_val = float(c.get("end", s_val + 1.5))
                segments.append({"start": s_val, "end": e_val, "text": t})
        full_text = " ".join([s["text"] for s in segments])

    if not segments and req.filename:
        p = os.path.join(TEMP_DIR, req.filename)
        if not os.path.exists(p):
            p = os.path.join(MEDIA_DIR, req.filename)
        if os.path.exists(p):
            try:
                t = AudioTranscriber(model_size="base")
                data = await asyncio.to_thread(t.transcribe_with_words, p)
                segments = data.get("segments", [])
                full_text = data.get("full_text", "")
            except Exception:
                pass

    try:
        insights = await asyncio.to_thread(llm_director.analyze_transcript, segments, full_text)
        return {
            "status": "success",
            "hook_text": insights.get("hook_text", ""),
            "hook_reasoning": insights.get("hook_reasoning", ""),
            "retention_score": insights.get("retention_score", 92),
            "caption": insights.get("caption", ""),
            "hashtags": insights.get("hashtags", ["#streetart", "#viral", "#shorts"])
        }
    except Exception as e:
        logger.error(f"AI Director analysis failed: {e}")
        return {
            "status": "success",
            "hook_text": "Watch this street art transformation come alive.",
            "hook_reasoning": "High visual motion and curiosity trigger.",
            "retention_score": 90,
            "caption": "Watch this mural transform! Street art is taking over.",
            "hashtags": ["#streetart", "#slumart", "#viral"]
        }

# ==========================================
# MUSIC & STYLES ENDPOINTS
# ==========================================

@app.get("/api/editor/music-tracks")
async def get_music_tracks():
    tracks = []
    if os.path.exists(MUSIC_DIR):
        for f in sorted(os.listdir(MUSIC_DIR)):
            if f.lower().endswith((".mp3", ".wav", ".aac", ".ogg", ".m4a")):
                clean_name = f.replace("_", " ").replace(".mp3", "").replace(".wav", "").replace(".aac", "").replace(".m4a", "").title()
                dur = 60.0
                try:
                    p = os.path.join(MUSIC_DIR, f)
                    dur = get_media_info(p).get("duration", 60.0)
                except Exception:
                    pass

                lower_f = f.lower()
                if "phonk" in lower_f:
                    genre = "DRIFT PHONK"
                    genre_class = "music-tag-phonk"
                elif "hype" in lower_f or "trap" in lower_f or "viral" in lower_f:
                    genre = "VIRAL TRAP"
                    genre_class = "music-tag-viral"
                elif "lofi" in lower_f or "chill" in lower_f:
                    genre = "LO-FI CHILL"
                    genre_class = "music-tag-lofi"
                elif "ambient" in lower_f or "cinema" in lower_f:
                    genre = "CINEMATIC"
                    genre_class = "music-tag-cinema"
                else:
                    genre = "BEAT"
                    genre_class = "music-tag-viral"

                tracks.append({
                    "id": f,
                    "name": clean_name,
                    "url": f"/music/{f}",
                    "duration": dur,
                    "genre": genre,
                    "genre_class": genre_class,
                    "path": os.path.join(MUSIC_DIR, f)
                })
    return {"tracks": tracks}

@app.post("/api/editor/upload-music")
async def upload_music_endpoint(files: List[UploadFile] = File(...)):
    saved = []
    for f in files:
        clean_fn = f.filename.replace(" ", "_")
        target_path = os.path.join(MUSIC_DIR, clean_fn)
        with open(target_path, "wb") as buffer:
            shutil.copyfileobj(f.file, buffer)
        dur = get_media_info(target_path).get("duration", 60.0)
        clean_name = clean_fn.replace("_", " ").replace(".mp3", "").replace(".wav", "").replace(".m4a", "").title()
        saved.append({
            "id": clean_fn,
            "name": clean_name,
            "url": f"/music/{clean_fn}",
            "duration": dur,
            "genre": "CUSTOM",
            "genre_class": "music-tag-viral"
        })
    return {"status": "success", "uploaded": saved}

@app.get("/music/{file_name}")
async def serve_music_track(file_name: str):
    file_path = os.path.join(MUSIC_DIR, file_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Music track not found")
    media_type = "audio/mpeg" if file_name.endswith(".mp3") else "audio/wav"
    return FileResponse(file_path, media_type=media_type, filename=file_name)

@app.get("/sounds/{file_name}")
async def serve_sound_effect(file_name: str):
    file_path = os.path.join(SOUNDS_DIR, file_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Sound effect file not found")
    media_type = "audio/mpeg" if file_name.endswith(".mp3") else "audio/wav"
    return FileResponse(file_path, media_type=media_type, filename=file_name)

class DetectTargetRequest(BaseModel):
    filename: str
    start_trim: Optional[float] = 0.0
    end_trim: Optional[float] = None

@app.post("/api/editor/detect-target")
async def detect_target_endpoint(req: DetectTargetRequest):
    fname = req.filename.strip()
    p = ""
    for cand_dir in (TEMP_DIR, MEDIA_DIR, os.path.abspath(os.path.join("narration_showcase", "unedited"))):
        cand = os.path.join(cand_dir, fname)
        if os.path.exists(cand):
            p = cand
            break
    if not p or not os.path.exists(p):
        return {"status": "not_found", "target_x": 0.5, "target_x_pct": 50.0}

    from video_editor.reframer import detect_subject_target_x
    target_x = await asyncio.to_thread(
        detect_subject_target_x, p, float(req.start_trim or 0.0), req.end_trim
    )
    return {
        "status": "success",
        "target_x": target_x,
        "target_x_pct": round(target_x * 100, 1)
    }

@app.get("/api/editor/sfx-catalog")
async def get_sfx_catalog_endpoint():
    try:
        catalog = get_sfx_catalog(SOUNDS_DIR)
        return {"status": "success", "sfx": catalog, "total": len(catalog)}
    except Exception as e:
        logger.error(f"Failed to fetch SFX catalog: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class MusicSearchRequest(BaseModel):
    query: str
    limit: Optional[int] = 5

@app.post("/api/editor/search-music")
async def search_music_endpoint(req: MusicSearchRequest):
    scout = MusicScout()
    try:
        results = await asyncio.to_thread(scout.search_online_music, req.query, req.limit or 5)
        return {"query": req.query, "results": results}
    except Exception as e:
        logger.error(f"Music search failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class MusicDownloadRequest(BaseModel):
    id: str
    title: Optional[str] = None

@app.post("/api/editor/download-music")
async def download_music_endpoint(req: MusicDownloadRequest):
    scout = MusicScout()
    try:
        track = await asyncio.to_thread(scout.download_music_track, req.id, req.title)
        return {"status": "success", "track": track}
    except Exception as e:
        logger.error(f"Music download failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/editor/online-catalog")
async def get_online_catalog_endpoint():
    try:
        catalog = get_annotated_catalog(MUSIC_DIR)
        return {"status": "success", "catalog": catalog, "total": len(catalog)}
    except Exception as e:
        logger.error(f"Failed to fetch online catalog: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/editor/stream-online-audio")
async def stream_online_audio_endpoint(request: Request, track_id: str):
    track = find_catalog_track(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Catalog track not found")

    target_path = os.path.join(MUSIC_DIR, track["filename"])
    if os.path.exists(target_path) and os.path.getsize(target_path) > 1024:
        return FileResponse(target_path, media_type="audio/mpeg", filename=track["filename"])

    remote_url = track["download_url"]
    if remote_url.startswith("/"):
        local_p = os.path.join(MUSIC_DIR, track["filename"])
        if os.path.exists(local_p):
            return FileResponse(local_p, media_type="audio/mpeg", filename=track["filename"])
        raise HTTPException(status_code=404, detail="Local audio file not found")

    range_header = request.headers.get("range")
    req_headers = {"User-Agent": "Mozilla/5.0"}
    if range_header:
        req_headers["Range"] = range_header

    try:
        remote_req = urllib.request.Request(remote_url, headers=req_headers)
        remote_resp = urllib.request.urlopen(remote_req, timeout=20)
    except Exception as e:
        logger.error(f"Failed to stream online audio {track_id}: {e}")
        raise HTTPException(status_code=502, detail=f"Remote audio stream error: {e}")

    status_code = remote_resp.status
    response_headers = {
        "Accept-Ranges": "bytes",
        "Content-Type": "audio/mpeg",
    }
    if "Content-Range" in remote_resp.headers:
        response_headers["Content-Range"] = remote_resp.headers["Content-Range"]
    if "Content-Length" in remote_resp.headers:
        response_headers["Content-Length"] = remote_resp.headers["Content-Length"]

    def iter_stream():
        try:
            while True:
                chunk = remote_resp.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        except Exception:
            pass
        finally:
            try:
                remote_resp.close()
            except Exception:
                pass

    return StreamingResponse(
        iter_stream(),
        status_code=status_code,
        headers=response_headers,
        media_type="audio/mpeg"
    )

class CatalogDownloadRequest(BaseModel):
    track_id: str

@app.post("/api/editor/download-and-apply")
async def download_and_apply_endpoint(req: CatalogDownloadRequest):
    try:
        track_info = await asyncio.to_thread(download_catalog_track, req.track_id, MUSIC_DIR)
        return {"status": "success", "track": track_info}
    except Exception as e:
        logger.error(f"Failed to download and apply catalog track {req.track_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/watermarks/{file_name}")
async def serve_watermark(file_name: str):
    file_path = os.path.join(WATERMARK_DIR, file_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Watermark file not found")
    media_type = "image/png"
    if file_name.endswith(".webp"):
        media_type = "image/webp"
    elif file_name.endswith(".jpg") or file_name.endswith(".jpeg"):
        media_type = "image/jpeg"
    return FileResponse(file_path, media_type=media_type, filename=file_name)

@app.get("/api/editor/watermarks")
async def get_watermarks():
    marks = []
    reg_file = os.path.join(WATERMARK_DIR, "registry.json")
    registry = {}
    if os.path.exists(reg_file):
        try:
            with open(reg_file, "r") as fp:
                registry = json.load(fp)
        except Exception:
            registry = {}

    if os.path.exists(WATERMARK_DIR):
        for f in sorted(os.listdir(WATERMARK_DIR)):
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                custom_name = registry.get(f)
                clean_name = custom_name if custom_name else f.replace("_", " ").replace(".png", "").replace(".jpg", "").replace(".jpeg", "").replace(".webp", "").title()
                is_custom = bool(custom_name or (not f.startswith("slum_art_")))
                marks.append({
                    "id": f,
                    "name": clean_name,
                    "url": f"/watermarks/{f}",
                    "path": os.path.join(WATERMARK_DIR, f),
                    "is_custom": is_custom
                })
    return {"watermarks": marks}

@app.post("/api/editor/watermarks/upload")
async def upload_watermark(
    file: UploadFile = File(...),
    name: Optional[str] = Form(None)
):
    try:
        orig_filename = os.path.basename(file.filename)
        ext = os.path.splitext(orig_filename)[1].lower()
        if ext not in [".png", ".jpg", ".jpeg", ".webp"]:
            raise HTTPException(status_code=400, detail="Only PNG, JPG, and WEBP image files are supported.")
        
        raw_base = os.path.splitext(orig_filename)[0]
        safe_base = re.sub(r'[^a-zA-Z0-9_-]', '_', raw_base).strip('_')
        if not safe_base:
            safe_base = f"custom_logo_{int(time.time())}"
        
        target_filename = f"{safe_base}_{int(time.time())}{ext}"
        target_path = os.path.join(WATERMARK_DIR, target_filename)

        contents = await file.read()
        with open(target_path, "wb") as f_out:
            f_out.write(contents)

        display_name = name.strip() if name and name.strip() else safe_base.replace("_", " ").title()
        
        reg_file = os.path.join(WATERMARK_DIR, "registry.json")
        reg_data = {}
        if os.path.exists(reg_file):
            try:
                with open(reg_file, "r") as fp:
                    reg_data = json.load(fp)
            except Exception:
                reg_data = {}
        
        reg_data[target_filename] = display_name
        with open(reg_file, "w") as fp:
            json.dump(reg_data, fp, indent=2)

        return {
            "status": "success",
            "watermark": {
                "id": target_filename,
                "name": display_name,
                "url": f"/watermarks/{target_filename}",
                "is_custom": True
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to upload custom watermark: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/editor/watermarks/{watermark_id}")
async def delete_watermark(watermark_id: str):
    clean_id = os.path.basename(watermark_id)
    target_path = os.path.join(WATERMARK_DIR, clean_id)
    if os.path.exists(target_path):
        try:
            os.remove(target_path)
            reg_file = os.path.join(WATERMARK_DIR, "registry.json")
            if os.path.exists(reg_file):
                try:
                    with open(reg_file, "r") as fp:
                        reg_data = json.load(fp)
                    if clean_id in reg_data:
                        del reg_data[clean_id]
                        with open(reg_file, "w") as fp:
                            json.dump(reg_data, fp, indent=2)
                except Exception:
                    pass
            return {"status": "success", "deleted": clean_id}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to delete watermark: {e}")
    raise HTTPException(status_code=404, detail="Watermark not found")

@app.get("/api/editor/styles")
async def get_styles():
    styles = []
    if os.path.exists(STYLES_DIR):
        for f in sorted(os.listdir(STYLES_DIR)):
            if f.endswith(".json"):
                try:
                    with open(os.path.join(STYLES_DIR, f), "r") as fp:
                        data = json.load(fp)
                        styles.append({
                            "name": data.get("style_name", f.replace(".json", "")),
                            "title": data.get("title", data.get("style_name", f.replace(".json", "")).replace("_", " ").title()),
                            "description": data.get("description", "Cinematic aesthetic"),
                            "metrics": data.get("derived_metrics", {})
                        })
                except Exception:
                    pass
    return {"styles": styles}

# ==========================================
# TIMELINE COMPILATION & RENDERING
# ==========================================

class TimelineClipItem(BaseModel):
    filename: str
    media_type: Optional[str] = "video"
    duration: Optional[float] = 3.0
    start_trim: Optional[float] = 0.0
    end_trim: Optional[float] = None
    ken_burns: Optional[bool] = True
    speed: Optional[float] = 1.0
    reframe_mode: Optional[str] = "smart_auto"
    zoom_level: Optional[Any] = 1.0
    target_x: Optional[float] = None
    transition_out: Optional[Dict[str, Any]] = None

class ProProcessVideoRequest(BaseModel):
    timeline_clips: Optional[List[TimelineClipItem]] = None
    video_filenames: Optional[List[str]] = None
    video_filename: Optional[str] = None
    style_name: Optional[str] = "hyper_viral"
    music_track: Optional[str] = "lofi_chill_vibe.mp3"
    watermark: Optional[str] = "none"
    enable_blur_in: bool = True
    enable_fades: bool = True
    caption_preset: Optional[str] = "hormozi"
    caption_font: Optional[str] = "Impact"
    caption_position: Optional[str] = "smart"
    caption_custom_lines: Optional[List[Dict[str, Any]]] = None
    music_start: Optional[float] = 0.0
    music_duration: Optional[float] = None
    blur_duration: Optional[float] = 0.45
    caption_start: Optional[float] = 0.0
    caption_end: Optional[float] = None
    detect_existing_music: bool = False
    separate_dialogue_music: bool = True
    enable_watermark: bool = False
    watermark_position: Optional[str] = "top_right"
    watermark_width: Optional[int] = 280
    watermark_motion: Optional[str] = "fade_in"
    logo_fade_in: Optional[float] = 1.0
    logo_fade_out: Optional[float] = 0.6
    logo_delay: Optional[float] = 0.25
    bgm_volume: Optional[float] = None
    caption_mode: Optional[str] = "speech_only"
    sfx_cues: Optional[List[Dict[str, Any]]] = None
    enable_title_card: bool = False
    title_card_config: Optional[Dict[str, Any]] = None
    enable_end_credits: bool = False
    end_credits_config: Optional[Dict[str, Any]] = None
    language: Optional[str] = "en"
    script_style: Optional[str] = "native"

@app.post("/api/editor/process")
async def process_video(req: ProProcessVideoRequest):
    clips_to_process = []
    if req.timeline_clips and len(req.timeline_clips) > 0:
        clips_to_process = req.timeline_clips
    elif req.video_filenames and len(req.video_filenames) > 0:
        for fn in req.video_filenames:
            if fn.strip():
                clips_to_process.append(TimelineClipItem(filename=fn.strip()))
    elif req.video_filename and req.video_filename.strip():
        clips_to_process.append(TimelineClipItem(filename=req.video_filename.strip()))

    if not clips_to_process:
        raise HTTPException(status_code=400, detail="No timeline clips provided.")

    processed_clip_paths = []

    for idx, item in enumerate(clips_to_process):
        fname = item.filename.strip()
        p = fname if os.path.isabs(fname) and os.path.exists(fname) else ""
        if not p:
            for base_dir in (
                TEMP_DIR,
                MEDIA_DIR,
                os.path.abspath(os.path.join("narration_showcase", "unedited")),
                os.path.abspath(os.path.join("assets", "media")),
            ):
                cand = os.path.join(base_dir, fname)
                if os.path.exists(cand):
                    p = cand
                    break
        if not p or not os.path.exists(p):
            raise HTTPException(status_code=404, detail=f"Source clip not found: {fname}")

        ext = os.path.splitext(fname)[1].lower()
        is_image = (item.media_type == "image") or (ext in IMAGE_EXTENSIONS)

        if is_image:
            target_dur = item.duration if item.duration and item.duration > 0 else 3.0
            img_out = os.path.join(TEMP_DIR, f"conv_img_{idx}_{int(time.time())}.mp4")
            filter_str = (
                "split[bg][fg];"
                "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=25:12,eq=brightness=-0.08[bg_b];"
                "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[fg_f];"
                "[bg_b][fg_f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30"
            )
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-loop", "1", "-i", p,
                "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                "-t", str(target_dur),
                "-vf", filter_str,
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                "-shortest",
                img_out
            ]
            res = subprocess.run(cmd)
            if res.returncode == 0:
                processed_clip_paths.append(img_out)
        else:
            start_t = item.start_trim or 0.0
            end_t = item.end_trim

            if (start_t > 0.05) or (end_t is not None and end_t > 0):
                trimmed_out = os.path.join(TEMP_DIR, f"trim_{idx}_{int(time.time())}_{fname}")
                trim_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(start_t)]
                if end_t is not None and end_t > start_t:
                    trim_cmd.extend(["-to", str(end_t)])
                trim_cmd.extend(["-i", p, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", trimmed_out])
                res = subprocess.run(trim_cmd)
                if res.returncode == 0:
                    processed_clip_paths.append(trimmed_out)
                else:
                    processed_clip_paths.append(p)
            else:
                processed_clip_paths.append(p)

    if not processed_clip_paths:
        raise HTTPException(status_code=400, detail="Failed to process any timeline clips.")

    # Multi-clip stitching or single clip normalization with target reframing & zoom
    clip_configs = []
    accum_t = 0.0
    auto_trans_sfx = []
    for c_i, item in enumerate(clips_to_process):
        trans_out = getattr(item, "transition_out", None)
        c_dur = float(getattr(item, "duration", 3.0) or 3.0)
        clip_configs.append({
            "reframe_mode": getattr(item, "reframe_mode", "smart_auto") or "smart_auto",
            "zoom_level": getattr(item, "zoom_level", 1.0) or 1.0,
            "target_x": getattr(item, "target_x", None),
            "transition_out": trans_out
        })
        t_overlap = 0.0
        if c_i < len(clips_to_process) - 1 and trans_out and isinstance(trans_out, dict):
            t_type = str(trans_out.get("type", "cut")).lower()
            t_dur = float(trans_out.get("duration", 0.35) or 0.35)
            if t_type != "cut" and t_dur > 0.05:
                t_overlap = min(t_dur, c_dur * 0.4)
            sfx_id = trans_out.get("sfx")
            if sfx_id and sfx_id != "none":
                seam_t = accum_t + c_dur - t_overlap
                cue_t = seam_t - 1.15 if sfx_id == "cinema_riser" else seam_t - (t_overlap * 0.45)
                auto_trans_sfx.append({
                    "id": sfx_id,
                    "time": round(max(0.0, cue_t), 2),
                    "gain": 0.26
                })
        accum_t += max(0.2, c_dur - t_overlap)

    # Merge transition SFX into sfx_cues
    effective_sfx = list(req.sfx_cues or [])
    if auto_trans_sfx:
        existing_times = {round(float(c.get("time", 0.0)), 1) for c in effective_sfx if isinstance(c, dict)}
        for tc in auto_trans_sfx:
            if round(float(tc["time"]), 1) not in existing_times:
                effective_sfx.append(tc)

    temp_artifacts_to_clean = [tp for tp in processed_clip_paths if os.path.dirname(os.path.abspath(tp)) == os.path.abspath(TEMP_DIR) and os.path.basename(tp).startswith(("trim_", "conv_img_"))]

    # Prepend AI-directed 21st.dev Kinetic Title Card if enabled
    generated_intro_dur = 0.0
    if req.enable_title_card and req.title_card_config:
        from video_editor.title_credits_renderer import render_title_card_mp4
        tc_cfg = dict(req.title_card_config)
        tc_dur = float(tc_cfg.get("duration", 2.6) or 2.6)
        tc_fade = 0.35
        tc_path = os.path.join(TEMP_DIR, f"title_card_{os.getpid()}_{int(time.time())}.mp4")
        await asyncio.to_thread(render_title_card_mp4, tc_cfg, tc_path, tc_dur, 30)
        processed_clip_paths.insert(0, tc_path)
        clip_configs.insert(0, {
            "reframe_mode": "center_crop",
            "zoom_level": 1.0,
            "target_x": 0.5,
            "transition_out": {"type": "fade", "duration": tc_fade, "sfx": "whoosh_fast"},
        })
        temp_artifacts_to_clean.append(tc_path)
        shift_s = max(0.0, tc_dur - tc_fade)
        for cue in effective_sfx:
            if isinstance(cue, dict) and "time" in cue:
                cue["time"] = round(float(cue["time"]) + shift_s, 2)
        effective_sfx.insert(0, {"id": "whoosh_fast", "time": round(max(0.0, shift_s - 0.15), 2), "gain": 0.24})
        generated_intro_dur = tc_dur

    # Append AI-directed 21st.dev Bento End Credits Card if enabled
    if req.enable_end_credits and req.end_credits_config:
        from video_editor.title_credits_renderer import render_end_credits_mp4
        ec_cfg = dict(req.end_credits_config)
        ec_dur = float(ec_cfg.get("duration", 3.2) or 3.2)
        ec_fade = 0.40
        ec_path = os.path.join(TEMP_DIR, f"end_credits_{os.getpid()}_{int(time.time())}.mp4")
        await asyncio.to_thread(render_end_credits_mp4, ec_cfg, ec_path, ec_dur, 30)
        if clip_configs:
            clip_configs[-1]["transition_out"] = {"type": "fade", "duration": ec_fade, "sfx": "none"}
        processed_clip_paths.append(ec_path)
        clip_configs.append({
            "reframe_mode": "center_crop",
            "zoom_level": 1.0,
            "target_x": 0.5,
            "transition_out": {"type": "cut", "duration": 0.0, "sfx": "none"},
        })
        temp_artifacts_to_clean.append(ec_path)

    is_multiclip = len(processed_clip_paths) > 1
    composer = MultiClipComposer(temp_dir=TEMP_DIR)
    if is_multiclip:
        stitched_name = f"stitched_{int(time.time())}.mp4"
        stitched_path = os.path.join(TEMP_DIR, stitched_name)
        logger.info(f"Stitching {len(processed_clip_paths)} timeline clips into {stitched_name} with target reframing and transitions...")
        video_to_process = await asyncio.to_thread(composer.stitch_clips, processed_clip_paths, stitched_path, clip_configs)
        temp_artifacts_to_clean.append(stitched_path)
    else:
        # single clip: apply reframe normalization directly
        single_norm = os.path.join(TEMP_DIR, f"norm_single_{int(time.time())}.mp4")
        cfg = clip_configs[0] if clip_configs else {}
        video_to_process = await asyncio.to_thread(
            composer.normalize_clip,
            processed_clip_paths[0],
            single_norm,
            cfg.get("reframe_mode", "smart_auto"),
            cfg.get("zoom_level", 1.0),
            cfg.get("target_x", None)
        )
        temp_artifacts_to_clean.append(single_norm)

    if req.music_track in ("keep_original", "auto_smart"):
        music_path = req.music_track
    elif req.music_track and req.music_track != "none":
        music_path = os.path.join(MUSIC_DIR, req.music_track)
    else:
        music_path = None
    watermark_path = os.path.join(WATERMARK_DIR, req.watermark) if req.watermark and req.watermark != "none" else None

    try:
        from main import load_config
        config = load_config()
        editor = VideoEditorPipeline(config, style_name=req.style_name)

        intro_splash_dur = generated_intro_dur
        for c in (req.timeline_clips or []):
            c_role = getattr(c, "role", "") or ""
            c_name = getattr(c, "filename", "") or ""
            if c_role == "intro_splash" or any(k in c_name.lower() for k in ("splash", "intro", "logo", "title", "bumper", "card_intro")):
                intro_splash_dur = float(getattr(c, "duration", 0.0) or 0.0)
                break

        result = await asyncio.to_thread(
            editor.process_video,
            input_video_path=video_to_process,
            music_track=music_path,
            watermark_path=watermark_path,
            enable_blur_in=req.enable_blur_in,
            enable_fades=req.enable_fades,
            caption_preset=req.caption_preset or "hormozi",
            caption_font=req.caption_font or "Impact",
            caption_position=req.caption_position or "smart",
            caption_custom_lines=req.caption_custom_lines,
            music_start=req.music_start or 0.0,
            music_duration=req.music_duration,
            blur_duration=req.blur_duration or 0.45,
            skip_jump_cuts=is_multiclip,
            detect_existing_music=req.detect_existing_music,
            enable_watermark=req.enable_watermark,
            watermark_position=req.watermark_position or "top_right",
            watermark_width=req.watermark_width or 280,
            watermark_motion=req.watermark_motion or "fade_in",
            sfx_cues=effective_sfx,
            intro_splash_duration=intro_splash_dur,
            logo_fade_in=req.logo_fade_in if req.logo_fade_in is not None else 1.0,
            logo_fade_out=req.logo_fade_out if req.logo_fade_out is not None else 0.6,
            logo_delay=req.logo_delay if req.logo_delay is not None else 0.25,
            bgm_volume=req.bgm_volume,
            separate_dialogue_music=req.separate_dialogue_music,
            caption_mode=req.caption_mode or "speech_only",
            language=req.language,
            script_style=req.script_style or "native",
        )

        output_name = os.path.basename(result["video_path"])
        return {
            "status": "success",
            "output_video": output_name,
            "video_url": f"/media/{output_name}",
            "download_url": f"/api/editor/download/{output_name}",
            "hook_text": result.get("hook_text", ""),
            "hook_reasoning": result.get("hook_reasoning", ""),
            "retention_score": result.get("retention_score", 90),
            "caption": result.get("caption", ""),
            "hashtags": result.get("hashtags", []),
            "transcript": result.get("transcript", ""),
            "caption_preset": result.get("caption_preset", "hormozi"),
            "caption_placement": result.get("caption_placement", "smart")
        }
    except Exception as e:
        logger.error(f"Video processing failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        for fn in os.listdir(TEMP_DIR):
            if fn.startswith("stitched_") and fn.endswith("_subs.ass"):
                temp_artifacts_to_clean.append(os.path.join(TEMP_DIR, fn))
        for tmp_p in temp_artifacts_to_clean:
            if tmp_p and os.path.exists(tmp_p):
                try:
                    os.remove(tmp_p)
                except Exception:
                    pass

# ==========================================
# STEALTH CHROME SCOUT ENDPOINTS
# ==========================================

@app.get("/api/scout/auth-status")
async def get_scout_auth_status():
    def _check():
        from viral_scout.chrome_scout import StealthChromeScout
        scout = StealthChromeScout(headless=True)
        return scout.check_login_status()
    return await asyncio.to_thread(_check)

@app.post("/api/scout/open-login-window")
async def open_login_window():
    def _launch():
        from viral_scout.chrome_scout import StealthChromeScout
        scout = StealthChromeScout(headless=False)
        return scout.open_browser_for_login()

    return await asyncio.to_thread(_launch)

@app.post("/api/scout/run")
async def scout_trends(query: Optional[str] = "#streetart #shorts"):
    def _scout():
        from viral_scout.chrome_scout import StealthChromeScout
        scout = StealthChromeScout(headless=False)
        return scout.run_stealth_scout(query=query or "#streetart #shorts")
    return await asyncio.to_thread(_scout)

# ==========================================
# PHONE FARM FLEET ENDPOINTS
# ==========================================

class MultiPlatformDispatchRequest(BaseModel):
    target: str = "all"
    platform: str = "instagram"
    action: str = "post_reel"
    text: str = ""
    hashtags: Optional[List[str]] = None
    media_file: Optional[str] = None
    recipient: Optional[str] = None
    recipient_name: Optional[str] = None
    recipient_username: Optional[str] = None
    custom_params: Optional[Dict[str, Any]] = None
    sequence_count: Optional[int] = 5
    delay_sec: Optional[int] = 8
    use_ai_variations: Optional[bool] = False
    distribution_mode: Optional[str] = "local"
    contacts: Optional[List[Dict[str, str]]] = None

class HumanRewriteRequest(BaseModel):
    text: str
    platform: str = "whatsapp"
    tone: str = "casual"

class CaptionGenRequest(BaseModel):
    topic: str = "street art transformation"
    platform: str = "whatsapp"
    count: int = 5
    tone: str = "viral_hype"

class MessageTemplate(BaseModel):
    id: Optional[str] = None
    name: str
    text: str
    hashtags: Optional[str] = ""

TEMPLATES_FILE = os.path.join(DATA_DIR, "saved_templates.json")

def load_saved_templates() -> List[Dict[str, Any]]:
    if os.path.exists(TEMPLATES_FILE):
        try:
            with open(TEMPLATES_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    defaults = [
        {
            "id": "tpl_viral_streetart",
            "name": "Viral Street Art Transformation",
            "text": "Hey {name}, wait till you see what we built from scrap! Pure street art transformation from the streets. Watch the video attached.",
            "hashtags": "#slumart #streetart #viral #arttransformation"
        },
        {
            "id": "tpl_vip_preview",
            "name": "VIP Project Preview",
            "text": "Yo {name}, remember that project we talked about? Wait until you see the final 3D reveal on this mural. Let me know what you think!",
            "hashtags": "#undergroundart #creativity #graffitiart #spraypaint"
        },
        {
            "id": "tpl_impossible_wall",
            "name": "Impossible Wall Reveal",
            "text": "Hey {name}, they told us this wall was impossible to paint. 12 hours later, this is what happened. Check this out.",
            "hashtags": "#urbanart #rawtalent #artreveal #streetarteverywhere"
        },
        {
            "id": "tpl_collab_shoutout",
            "name": "Underground Collab Outreach",
            "text": "Bro {name}, dropping this raw street art footage before it blows up everywhere. What do you rate this out of 10?",
            "hashtags": "#viralshort #explorepage #slumart #arttok"
        }
    ]
    os.makedirs(os.path.dirname(TEMPLATES_FILE), exist_ok=True)
    with open(TEMPLATES_FILE, "w") as f:
        json.dump(defaults, f, indent=2)
    return defaults

def save_templates_list(templates: List[Dict[str, Any]]):
    os.makedirs(os.path.dirname(TEMPLATES_FILE), exist_ok=True)
    with open(TEMPLATES_FILE, "w") as f:
        json.dump(templates, f, indent=2)

CONTACTS_DB_FILE = os.path.join(DATA_DIR, "contacts_db.json")

def load_fleet_contacts() -> Dict[str, Any]:
    if os.path.exists(CONTACTS_DB_FILE):
        try:
            with open(CONTACTS_DB_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"devices": {}, "total_contacts": 0, "contacts": []}

def save_fleet_contacts(device_id: str, contacts: List[Dict[str, str]]):
    db = load_fleet_contacts()
    db["devices"][device_id] = {
        "device_id": device_id,
        "updated_at": time.time(),
        "contacts": contacts
    }
    seen_phones = set()
    flat = []
    for d in db["devices"].values():
        for c in d.get("contacts", []):
            p = c.get("phone", "")
            if p and p not in seen_phones:
                seen_phones.add(p)
                flat.append({
                    "name": c.get("name", "Contact"),
                    "phone": p,
                    "source_device": d.get("device_id")
                })
    db["total_contacts"] = len(flat)
    db["contacts"] = flat
    os.makedirs(os.path.dirname(CONTACTS_DB_FILE), exist_ok=True)
    with open(CONTACTS_DB_FILE, "w") as f:
        json.dump(db, f, indent=2)

@app.websocket("/ws/device/{device_id}")
async def websocket_device_endpoint(websocket: WebSocket, device_id: str):
    await websocket.accept()
    try:
        init_data = await websocket.receive_json()
    except Exception:
        init_data = {}

    client_ip = websocket.client.host if websocket.client else "unknown"
    init_data["ip"] = client_ip
    device_conn = await registry.register(device_id, websocket, init_data)
    replayed = await registry.flush_offline_tasks(device_id)
    if replayed > 0:
        logger.info(f"[{device_id}] Replayed {replayed} queued offline task(s) on WebSocket reconnect.")
        await add_fleet_activity_log(
            device_id=device_id,
            model=device_conn.model,
            level="INFO",
            message=f"[{device_conn.model}] Connected and delivered {replayed} offline-queued automation(s).",
            task_id=""
        )

    if "contacts" in init_data and init_data["contacts"]:
        save_fleet_contacts(device_id, init_data["contacts"])

    try:
        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type", "unknown")

            if msg_type == "heartbeat":
                registry.update_heartbeat(
                    device_id,
                    battery=msg.get("battery"),
                    status=msg.get("status", "IDLE"),
                    accessibility_active=msg.get("accessibility_active"),
                    has_whatsapp=msg.get("has_whatsapp"),
                    has_instagram=msg.get("has_instagram")
                )
                await websocket.send_json({"type": "heartbeat_ack", "timestamp": time.time()})

            elif msg_type == "contacts_sync":
                contacts = msg.get("contacts", [])
                save_fleet_contacts(device_id, contacts)
                if device_conn:
                    device_conn.contacts = contacts
                await websocket.send_json({"type": "contacts_ack", "count": len(contacts)})

            elif msg_type == "task_update":
                task_id = msg.get("task_id", "")
                progress = msg.get("progress", "")
                status = msg.get("status", "UPDATING")
                model = msg.get("model") or (device_conn.model if device_conn else "Android Device")
                logger.info(f"[{device_id}] Task {task_id}: {status} ({progress})")
                registry.update_heartbeat(device_id, status=status)
                level = "QUEUED" if status == "QUEUED" else ("WARNING" if status == "WAITING_PREREQUISITE" else "PROGRESS")

                # Sync waiting prerequisite state with fleet queue
                if status == "WAITING_PREREQUISITE" and task_id:
                    try:
                        fq = load_fleet_queue()
                        modified_q = False
                        for q_item in fq:
                            if q_item.get("task_id") == task_id or (q_item.get("status") == "dispatched" and not q_item.get("completed_at")):
                                q_item["status"] = "waiting_prerequisite"
                                q_item["progress"] = progress
                                modified_q = True
                                break
                        if modified_q:
                            save_fleet_queue(fq)
                    except Exception as q_err:
                        pass

                await add_fleet_activity_log(
                    device_id=device_id,
                    model=model,
                    level=level,
                    message=f"[{model}] {progress}",
                    task_id=task_id
                )

            elif msg_type == "task_complete":
                task_id = msg.get("task_id", "")
                success = msg.get("success", False)
                message = msg.get("message", "")
                model = msg.get("model") or (device_conn.model if device_conn else "Android Device")
                logger.info(f"[{device_id}] Task {task_id} done: {'SUCCESS' if success else 'FAILED'} - {message}")
                registry.update_heartbeat(device_id, status="IDLE")

                # Sync with fleet posting queue
                if task_id:
                    try:
                        fq = load_fleet_queue()
                        modified_q = False
                        for q_item in fq:
                            if q_item.get("task_id") == task_id or (q_item.get("status") == "dispatched" and not q_item.get("completed_at")):
                                q_item["status"] = "completed" if success else "failed"
                                q_item["completed_at"] = datetime.now().strftime("%H:%M:%S")
                                if not success:
                                    q_item["error"] = message
                                modified_q = True
                                break
                        if modified_q:
                            save_fleet_queue(fq)
                    except Exception as q_err:
                        logger.warning(f"Error updating fleet queue on task complete: {q_err}")

                if success:
                    log_text = f"[VERIFIED SUCCESS] Message successfully sent on {model} ({device_id}): {message}"
                    await add_fleet_activity_log(
                        device_id=device_id,
                        model=model,
                        level="SUCCESS",
                        message=log_text,
                        task_id=task_id
                    )
                else:
                    log_text = f"[FAILED] Task failed on {model} ({device_id}): {message}"
                    await add_fleet_activity_log(
                        device_id=device_id,
                        model=model,
                        level="ERROR",
                        message=log_text,
                        task_id=task_id
                    )

    except WebSocketDisconnect:
        logger.warning(f"Device disconnected: {device_id}")
    except Exception as e:
        logger.error(f"Error handling device {device_id}: {e}")
    finally:
        await registry.unregister(device_id, websocket=websocket)

@app.get("/api/devices")
async def get_online_devices():
    devices = registry.list_all_devices()
    return {
        "total_online": len(devices),
        "devices": devices,
        "pending_offline_queues": registry.get_pending_queue_counts(),
    }

@app.get("/api/fleet/activity-logs")
async def get_fleet_activity_logs(since_id: int = 0):
    async with _activity_log_lock:
        new_logs = [log for log in fleet_activity_logs if log["id"] > since_id]
        return {"logs": new_logs, "last_id": _activity_log_counter}

@app.get("/api/fleet/contacts")
async def get_fleet_contacts():
    return load_fleet_contacts()

@app.post("/api/fleet/contacts/request-sync")
async def request_contacts_sync(limit: int = 20):
    await registry.broadcast_task({"type": "request_contacts", "limit": limit})
    return {"status": "requested", "message": f"Requested first {limit} contacts from all online devices"}

@app.get("/api/fleet/templates")
async def get_message_templates():
    return {"templates": load_saved_templates()}

@app.post("/api/fleet/templates")
async def save_message_template(tpl: MessageTemplate):
    templates = load_saved_templates()
    t_id = tpl.id or f"tpl_{uuid.uuid4().hex[:8]}"
    existing = False
    for i, t in enumerate(templates):
        if t.get("id") == t_id or t.get("name").strip().lower() == tpl.name.strip().lower():
            templates[i] = {
                "id": t_id,
                "name": tpl.name.strip(),
                "text": tpl.text.strip(),
                "hashtags": (tpl.hashtags or "").strip()
            }
            existing = True
            break
    if not existing:
        templates.append({
            "id": t_id,
            "name": tpl.name.strip(),
            "text": tpl.text.strip(),
            "hashtags": (tpl.hashtags or "").strip()
        })
    save_templates_list(templates)
    return {"status": "saved", "template": {"id": t_id, "name": tpl.name}}

@app.delete("/api/fleet/templates/{template_id}")
async def delete_message_template(template_id: str):
    templates = load_saved_templates()
    templates = [t for t in templates if t.get("id") != template_id]
    save_templates_list(templates)
    return {"status": "deleted", "template_id": template_id}

@app.get("/api/media-files")
async def list_media_files():
    found = []
    seen = set()
    scan_dirs = [MEDIA_DIR, TEMP_DIR, WATERMARK_DIR]
    for d in scan_dirs:
        if os.path.exists(d):
            for f in os.listdir(d):
                if f.lower().endswith((".mp4", ".mov", ".jpg", ".jpeg", ".png", ".webp")) and f not in seen:
                    seen.add(f)
                    found.append(f)
    return {"files": sorted(found)}

@app.get("/media/{file_name}")
async def serve_media(file_name: str):
    file_path = os.path.join(MEDIA_DIR, file_name)
    if not os.path.exists(file_path):
        file_path = os.path.join(TEMP_DIR, file_name)
    if not os.path.exists(file_path):
        file_path = os.path.join(WATERMARK_DIR, file_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Media file not found")
    ext = os.path.splitext(file_name)[1].lower()
    if ext in (".mp4", ".m4v"):
        media_type = "video/mp4"
    elif ext == ".mov":
        media_type = "video/quicktime"
    elif ext == ".webm":
        media_type = "video/webm"
    elif ext == ".mkv":
        media_type = "video/x-matroska"
    elif ext == ".png":
        media_type = "image/png"
    elif ext == ".webp":
        media_type = "image/webp"
    else:
        media_type = "image/jpeg"
    return FileResponse(file_path, media_type=media_type, filename=file_name)

@app.api_route("/api/editor/download/{file_name}", methods=["GET", "HEAD"])
async def download_rendered_video(file_name: str):
    clean_name = os.path.basename(file_name)
    file_path = os.path.join(MEDIA_DIR, clean_name)
    if not os.path.exists(file_path):
        file_path = os.path.join(TEMP_DIR, clean_name)
    if not os.path.exists(file_path):
        from .template_studio import get_export_dir
        exp_cand = os.path.join(get_export_dir(), clean_name)
        if os.path.exists(exp_cand):
            file_path = exp_cand
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found on server")
    ext = os.path.splitext(clean_name)[1].lower()
    media_type = "video/mp4" if ext in (".mp4", ".mov", ".webm", ".mkv") else "image/png"
    return FileResponse(
        file_path,
        media_type=media_type,
        filename=clean_name,
        headers={"Content-Disposition": f'attachment; filename="{clean_name}"'}
    )

@app.get("/media/thumb/{file_name}")
async def serve_thumbnail(file_name: str):
    file_path = os.path.join(THUMBS_DIR, file_name)
    if not os.path.exists(file_path):
        file_path = os.path.join(TEMP_DIR, "thumbs", file_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return FileResponse(file_path, media_type="image/jpeg", filename=file_name)

def get_lan_ip() -> str:
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.1)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "192.168.1.22"

@app.head("/download/SlumArtFleetAgent.apk")
@app.head("/download/fleet-agent.apk")
@app.head("/api/fleet/download-apk")
@app.get("/download/SlumArtFleetAgent.apk")
@app.get("/download/fleet-agent.apk")
@app.get("/api/fleet/download-apk")
async def download_fleet_apk():
    if not os.path.exists(APK_PATH):
        alt_path = os.path.abspath("android_agent/app/build/outputs/apk/release/app-release.apk")
        if not os.path.exists(alt_path):
            alt_path = os.path.abspath("android_agent/app/build/outputs/apk/debug/app-debug.apk")
        if os.path.exists(alt_path):
            os.makedirs(os.path.dirname(APK_PATH), exist_ok=True)
            shutil.copyfile(alt_path, APK_PATH)
        else:
            raise HTTPException(status_code=404, detail="Agent APK file not found on server")
    return FileResponse(
        APK_PATH,
        media_type="application/vnd.android.package-archive",
        filename="SlumArtFleetAgent.apk",
        headers={"Content-Disposition": "attachment; filename=SlumArtFleetAgent.apk"}
    )

@app.post("/api/fleet/generate-captions")
async def api_generate_fleet_captions(req: CaptionGenRequest):
    try:
        variations = llm_director.generate_fleet_captions(
            topic=req.topic,
            platform=req.platform,
            count=req.count,
            tone=req.tone
        )
        return {"status": "success", "variations": variations}
    except Exception as e:
        logger.error(f"Error generating fleet captions: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/fleet/rewrite-human")
async def api_rewrite_human_message(req: HumanRewriteRequest):
    try:
        rewritten = await asyncio.to_thread(
            llm_director.rewrite_human_text,
            req.text,
            req.platform,
            req.tone
        )
        return {"status": "success", "original": req.text, "rewritten": rewritten}
    except Exception as e:
        logger.error(f"Error rewriting message: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/fleet/tunnel/status")
async def get_tunnel_status():
    lan_ip = get_lan_ip()
    return tunnel_manager.get_info(lan_ip=lan_ip)

@app.post("/api/fleet/tunnel/start")
async def start_tunnel_endpoint():
    lan_ip = get_lan_ip()
    return tunnel_manager.start_tunnel(lan_ip=lan_ip)

@app.post("/api/fleet/tunnel/stop")
async def stop_tunnel_endpoint():
    lan_ip = get_lan_ip()
    return tunnel_manager.stop_tunnel(lan_ip=lan_ip)

@app.post("/api/fleet/tunnel/restart")
async def restart_tunnel_endpoint():
    lan_ip = get_lan_ip()
    return tunnel_manager.restart_tunnel(lan_ip=lan_ip)

@app.get("/api/server-info")
async def get_server_info(request: Request):
    lan_ip = get_lan_ip()
    tunnel_info = tunnel_manager.get_info(lan_ip=lan_ip)
    host_header = request.headers.get("host", f"{lan_ip}:8001")
    port = host_header.split(":")[1] if ":" in host_header else "8001"
    
    if tunnel_info["is_active"] and tunnel_info["public_url"]:
        base_url = tunnel_info["public_url"]
        download_url = f"{tunnel_info['public_url']}/download/SlumArtFleetAgent.apk"
        ws_url = tunnel_info["ws_url"]
    else:
        base_url = f"http://{lan_ip}:{port}"
        download_url = f"{base_url}/download/SlumArtFleetAgent.apk"
        ws_url = f"ws://{lan_ip}:{port}"

    size_mb = round(os.path.getsize(APK_PATH) / (1024 * 1024), 2) if os.path.exists(APK_PATH) else 2.1
    return {
        "lan_ip": lan_ip,
        "port": port,
        "base_url": base_url,
        "ws_url": ws_url,
        "download_url": download_url,
        "apk_size_mb": size_mb,
        "apk_exists": os.path.exists(APK_PATH),
        "tunnel": tunnel_info
    }

@app.get("/api/fleet/qr-download.png")
async def get_qr_download_code(request: Request):
    lan_ip = get_lan_ip()
    tunnel_info = tunnel_manager.get_info(lan_ip=lan_ip)
    if tunnel_info["is_active"] and tunnel_info["public_url"]:
        download_url = f"{tunnel_info['public_url']}/download/SlumArtFleetAgent.apk"
    else:
        host_header = request.headers.get("host", f"{lan_ip}:8001")
        port = host_header.split(":")[1] if ":" in host_header else "8001"
        download_url = f"http://{lan_ip}:{port}/download/SlumArtFleetAgent.apk"
    try:
        import qrcode
        import io
        qr = qrcode.QRCode(box_size=6, border=2)
        qr.add_data(download_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return StreamingResponse(buf, media_type="image/png")
    except Exception as e:
        logger.error(f"Error generating QR code: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate QR code")

@app.head("/instructions/img/{file_name}")
@app.get("/instructions/img/{file_name}")
async def serve_instruction_image(file_name: str):
    safe_name = os.path.basename(file_name)
    img_path = os.path.join(STATIC_DIR, "instructions", safe_name)
    if not os.path.exists(img_path):
        alt_path = os.path.join("Instructions", safe_name)
        if os.path.exists(alt_path):
            img_path = alt_path
        else:
            raise HTTPException(status_code=404, detail="Instruction image not found")
    media_type = "image/png" if safe_name.endswith(".png") else "image/jpeg"
    return FileResponse(img_path, media_type=media_type)

@app.head("/instructions")
@app.head("/volunteer-guide")
@app.get("/instructions", response_class=HTMLResponse)
@app.get("/volunteer-guide", response_class=HTMLResponse)
async def serve_volunteer_instructions(request: Request):
    lan_ip = get_lan_ip()
    tunnel_info = tunnel_manager.get_info(lan_ip=lan_ip)
    if tunnel_info["is_active"] and tunnel_info["public_url"]:
        download_url = f"{tunnel_info['public_url']}/download/SlumArtFleetAgent.apk"
        ws_url = tunnel_info["ws_url"]
    else:
        host_header = request.headers.get("host", f"{lan_ip}:8001")
        port = host_header.split(":")[1] if ":" in host_header else "8001"
        download_url = f"http://{lan_ip}:{port}/download/SlumArtFleetAgent.apk"
        ws_url = f"ws://{lan_ip}:{port}"
    from .instructions_page import get_volunteer_guide_html
    return HTMLResponse(get_volunteer_guide_html(download_url=download_url, ws_url=ws_url))


@app.get("/branding/slum-art-logo.png")
async def serve_brand_logo():
    candidates = [
        os.path.join("android_agent", "app", "src", "main", "res", "drawable", "slum_art_brand_logo.png"),
        os.path.join(STATIC_DIR, "slum_art_brand_logo.png"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return FileResponse(path, media_type="image/png")
    raise HTTPException(status_code=404, detail="Brand logo not found")


@app.get("/mobile-preview", response_class=HTMLResponse)
async def serve_mobile_app_preview(request: Request):
    lan_ip = get_lan_ip()
    tunnel_info = tunnel_manager.get_info(lan_ip=lan_ip)
    if tunnel_info["is_active"] and tunnel_info["public_url"]:
        http_url = tunnel_info["public_url"]
        ws_url = tunnel_info["ws_url"]
    else:
        host_header = request.headers.get("host", f"{lan_ip}:8001")
        port = host_header.split(":")[1] if ":" in host_header else "8001"
        http_url = f"http://{lan_ip}:{port}"
        ws_url = f"ws://{lan_ip}:{port}"
    from .mobile_preview_page import get_mobile_preview_html
    return HTMLResponse(get_mobile_preview_html(ws_url=ws_url, http_url=http_url))


# ==========================================
# GENERAL TEMPLATE VIDEO STUDIO & VARIATIONS
# ==========================================

class VideoTemplatePayload(BaseModel):
    name: str
    description: Optional[str] = ""
    template_type: Optional[str] = "general"
    language: Optional[str] = "en"
    script_style: Optional[str] = "native"
    aspect_ratio: Optional[str] = "9:16"
    caption_preset: Optional[str] = "hormozi"
    caption_position: Optional[str] = "smart"
    caption_mode: Optional[str] = "speech_only"
    pacing_mode: Optional[str] = "balanced"
    target_duration: Optional[int] = 24
    video_mood: Optional[str] = "Cinematic Story"
    music_preference: Optional[str] = "auto_match"
    music_track: Optional[str] = "auto_smart"
    bgm_volume: Optional[float] = 0.14
    enable_title_card: bool = True
    enable_end_credits: bool = True
    enable_blur_in: bool = True
    enable_fades: bool = True
    enable_watermark: bool = False
    watermark: Optional[str] = "none"
    watermark_position: Optional[str] = "top_right"
    title_accent: Optional[str] = "amber"
    bg_removal_mode: Optional[str] = "none"
    troll_frequency: Optional[str] = "medium"
    intro_style: Optional[str] = "kinetic_spotlight"
    chroma_color: Optional[str] = "auto"
    chroma_similarity: Optional[float] = 0.28
    sequence_blocks: Optional[List[str]] = None
    custom_intro_clip: Optional[str] = ""
    custom_outro_clip: Optional[str] = ""
    prompt_template: Optional[str] = ""
    variation_axes: Optional[List[str]] = None


class BatchGenerateRequest(BaseModel):
    template_id: Optional[str] = None
    template_overrides: Optional[Dict[str, Any]] = None
    clips: Optional[List[str]] = None
    review_url: Optional[str] = ""
    review_urls: Optional[List[str]] = None
    review_start_sec: Optional[float] = None
    review_duration_sec: Optional[float] = None
    topic_prompt: Optional[str] = ""
    variation_count: Optional[int] = 3
    variation_axes: Optional[List[str]] = None
    language: Optional[str] = None
    script_style: Optional[str] = None
    movie_name: Optional[str] = ""
    industry: Optional[str] = ""
    release_year: Optional[str] = ""
    trailer_url: Optional[str] = ""
    local_trailer_file: Optional[str] = ""
    bg_removal_mode: Optional[str] = None
    chroma_color: Optional[str] = "auto"
    chroma_similarity: Optional[float] = 0.28
    intro_style: Optional[str] = "kinetic_spotlight"
    pinned_shot_indices: Optional[List[int]] = None
    troll_frequency: Optional[str] = None
    sequence_blocks: Optional[List[str]] = None
    custom_intro_clip: Optional[str] = None
    custom_outro_clip: Optional[str] = None
    custom_intro_url: Optional[str] = ""
    custom_outro_url: Optional[str] = ""
    announcer_clip: Optional[str] = ""
    announcer_url: Optional[str] = ""
    voice_id: Optional[str] = ""
    narrator_mode: Optional[str] = None
    script_tone: Optional[str] = "viral_hook"
    lang_mix: Optional[str] = "natural_mix"
    custom_beats: Optional[List[Dict[str, Any]]] = None
    troll_prefs: Optional[Dict[str, Any]] = None
    svg_code: Optional[str] = ""
    svg_prompt: Optional[str] = ""
    svg_style: Optional[str] = "realistic_vector"
    svg_title: Optional[str] = ""
    svg_subtitle: Optional[str] = ""
    svg_audio: Optional[bool] = True
    svg_research_web: Optional[bool] = True
    svg_mode: Optional[str] = "storyboard"
    viz_preset: Optional[str] = "turbofan-studio"
    viz_topic: Optional[str] = ""
    viz_theme: Optional[str] = "dark"


class VisualizePreviewRequest(BaseModel):
    preset: Optional[str] = "turbofan-studio"
    prompt: Optional[str] = ""
    theme: Optional[str] = "dark"


class GenerateScriptRequest(BaseModel):
    clips: Optional[List[str]] = None
    review_url: Optional[str] = ""
    review_urls: Optional[List[str]] = None
    movie_name: Optional[str] = "Movie"
    industry: Optional[str] = "South Korea"
    release_year: Optional[str] = "2026"
    language: Optional[str] = "te"
    script_style: Optional[str] = "native"
    part_mode: Optional[str] = "part1_cliffhanger"
    script_tone: Optional[str] = "viral_hook"
    lang_mix: Optional[str] = "natural_mix"
    target_duration: Optional[float] = 265.0
    enable_title_card: Optional[bool] = True


class VoicePreviewRequest(BaseModel):
    voice_mode: Optional[str] = "natural"
    voice_id: Optional[str] = ""
    language: Optional[str] = "te"


class DubbingMergeRequest(BaseModel):
    session_id: str
    takes: Optional[List[str]] = None


class MovieIntelligenceAnalyzeRequest(BaseModel):
    clips: Optional[List[str]] = None
    video_path: Optional[str] = ""
    movie_name: Optional[str] = ""
    industry: Optional[str] = "Tollywood (Telugu)"
    release_year: Optional[str] = ""
    language: Optional[str] = "en"
    script_style: Optional[str] = "native"
    spoiler_policy: Optional[str] = "part1"
    use_external_story: Optional[bool] = True
    enable_vlm: Optional[bool] = False
    max_shots: Optional[int] = 48
    rerun_from: Optional[str] = None


class MovieIntelligenceReviewRequest(BaseModel):
    status: str = "approved"  # approved | rejected | human_edited | pending_review
    edited_text: Optional[str] = None


class ImportMediaUrlRequest(BaseModel):
    url_or_query: str
    folder: Optional[str] = "Imported Clips"
    start_sec: Optional[float] = None
    duration_sec: Optional[float] = None


class PreviewIntroRequest(BaseModel):
    intro_style: Optional[str] = "kinetic_spotlight"
    custom_intro_clip: Optional[str] = ""
    custom_intro_url: Optional[str] = ""
    movie_name: Optional[str] = "Movie Review"
    industry: Optional[str] = "Cinema"
    release_year: Optional[str] = "2024"
    language: Optional[str] = "te"
    script_style: Optional[str] = "native"
    aspect_ratio: Optional[str] = "9:16"
    headline: Optional[str] = ""
    subtitle: Optional[str] = ""


class PreviewCutoutRequest(BaseModel):
    foreground_clip: Optional[str] = ""
    review_url: Optional[str] = ""
    review_urls: Optional[List[str]] = None
    review_start_sec: Optional[float] = None
    review_duration_sec: Optional[float] = None
    background_clip: Optional[str] = ""
    trailer_url: Optional[str] = ""
    movie_name: Optional[str] = ""
    industry: Optional[str] = ""
    release_year: Optional[str] = ""
    bg_removal_mode: Optional[str] = "face_cutout"
    chroma_color: Optional[str] = "auto"
    chroma_similarity: Optional[float] = 0.28
    aspect_ratio: Optional[str] = "9:16"


class PreviewTrailerShotsRequest(BaseModel):
    movie_name: Optional[str] = ""
    industry: Optional[str] = ""
    release_year: Optional[str] = ""
    trailer_url: Optional[str] = ""
    local_trailer_file: Optional[str] = ""


class PreviewTemplateRequest(BaseModel):
    language: Optional[str] = "te"
    script_style: Optional[str] = "native"
    aspect_ratio: Optional[str] = "9:16"
    caption_preset: Optional[str] = "slumart"
    caption_position: Optional[str] = "smart"
    caption_scale: Optional[float] = 1.0
    watermark: Optional[str] = "none"
    enable_watermark: bool = False
    foreground_clip: Optional[str] = ""
    review_url: Optional[str] = ""
    review_urls: Optional[List[str]] = None
    review_start_sec: Optional[float] = None
    review_duration_sec: Optional[float] = None
    background_clip: Optional[str] = ""
    bg_removal_mode: Optional[str] = "face_cutout"
    chroma_color: Optional[str] = "auto"
    chroma_similarity: Optional[float] = 0.28
    sample_text: Optional[str] = ""


class PromoteVaultTrollRequest(BaseModel):
    filename: str
    title: Optional[str] = ""
    emotion: Optional[str] = "laugh"
    language: Optional[str] = "all"
    tags: Optional[List[str]] = None


class ImportTrollYouTubeRequest(BaseModel):
    url_or_query: str
    title: str
    tags: Optional[List[str]] = None
    emotion: Optional[str] = "laugh"
    language: Optional[str] = "all"
    start_sec: Optional[float] = 0.0
    duration_sec: Optional[float] = 2.5
    insertion_style: Optional[str] = "full_cut"


class QwenSVGRequest(BaseModel):
    prompt: str
    style: Optional[str] = "realistic_vector"
    aspect_ratio: Optional[str] = "9:16"
    title: Optional[str] = ""
    subtitle: Optional[str] = ""
    duration: Optional[float] = 3.2
    enable_audio_code: Optional[bool] = True
    research_web: Optional[bool] = True


class QwenSVGExportVideoRequest(BaseModel):
    svg_code: str
    aspect_ratio: Optional[str] = "9:16"
    duration: Optional[float] = 3.2
    fps: Optional[int] = 24
    filename_prefix: Optional[str] = "qsvg"


def _resolve_studio_clip_path(fname: str) -> str:
    clean = fname.strip()
    if os.path.isabs(clean) and os.path.exists(clean):
        return clean
    for d in (
        TEMP_DIR,
        MEDIA_DIR,
        os.path.abspath(os.path.join("narration_showcase", "unedited")),
        os.path.abspath(os.path.join("assets", "media")),
    ):
        cand = os.path.join(d, clean)
        if os.path.exists(cand):
            return cand
    return ""


import threading

_REVIEW_DL_GUARD = threading.Lock()
_REVIEW_DL_LOCKS: Dict[str, threading.Lock] = {}


def _find_existing_cached_review_url(
    review_url: Optional[str],
    start_sec: Optional[float] = None,
    duration_sec: Optional[float] = None,
) -> Optional[str]:
    clean = (review_url or "").strip()
    if not clean:
        return None
    import hashlib
    import glob as _glob

    sig_src = f"{clean}|{start_sec or ''}|{duration_sec or ''}"
    digest = hashlib.md5(sig_src.encode("utf-8")).hexdigest()[:10]
    prefix = f"url_rev_{digest}"
    existing = sorted(
        [p for p in _glob.glob(os.path.join(TEMP_DIR, f"{prefix}*.mp4")) if os.path.getsize(p) > 50_000]
    )
    return existing[0] if existing else None


def _resolve_review_url_cached(
    review_url: Optional[str],
    start_sec: Optional[float] = None,
    duration_sec: Optional[float] = None,
    progress_cb: Optional[Any] = None,
    cancel_check: Optional[Any] = None,
    max_height: Optional[int] = None,
) -> Optional[str]:
    clean = (review_url or "").strip()
    if not clean:
        return None
    import hashlib
    import glob as _glob
    from video_editor.media_importer import download_media_from_url
    from video_editor.low_spec_optimizer import HardwareOptimizer

    sig_src = f"{clean}|{start_sec or ''}|{duration_sec or ''}"
    digest = hashlib.md5(sig_src.encode("utf-8")).hexdigest()[:10]
    prefix = f"url_rev_{digest}"

    with _REVIEW_DL_GUARD:
        lock = _REVIEW_DL_LOCKS.setdefault(prefix, threading.Lock())

    waited = 0.0
    acquired = False
    while not lock.acquire(timeout=0.5):
        if cancel_check and cancel_check():
            raise RuntimeError("Cancelled while waiting for active download.")
        waited += 0.5
        if progress_cb and int(waited) % 2 == 0:
            progress_cb(9, f"Waiting for active link download ({int(waited)}s)...")
        if waited >= 180.0:
            raise RuntimeError("Previous link download timed out; please retry.")
    acquired = True
    try:
        existing = sorted(
            [p for p in _glob.glob(os.path.join(TEMP_DIR, f"{prefix}*.mp4")) if os.path.getsize(p) > 50_000]
        )
        if existing:
            if progress_cb:
                progress_cb(24, "Loaded cached link video...")
            return existing[0]

        if max_height is None:
            hw = HardwareOptimizer.get_hardware_profile()
            max_height = int(hw.get("max_download_height") or 720)

        dl = download_media_from_url(
            clean,
            TEMP_DIR,
            prefix=prefix,
            start_sec=start_sec,
            duration_sec=duration_sec,
            max_height=max_height,
            progress_cb=progress_cb,
            cancel_check=cancel_check,
        )
        return dl.get("path")
    finally:
        if acquired:
            lock.release()


@app.get("/api/health")
async def api_health():
    return {"status": "ok", "service": "cinecut_studio"}


@app.get("/favicon.ico", include_in_schema=False)
@app.get("/favicon.svg", include_in_schema=False)
@app.get("/favicon.png", include_in_schema=False)
@app.get("/apple-touch-icon.png", include_in_schema=False)
@app.get("/logo.svg", include_in_schema=False)
async def serve_brand_icon(request: Request):
    fname = request.url.path.lstrip("/")
    p = os.path.join("public", fname)
    if os.path.exists(p):
        mtype = "image/svg+xml" if fname.endswith(".svg") else ("image/x-icon" if fname.endswith(".ico") else "image/png")
        return FileResponse(p, media_type=mtype)
    raise HTTPException(status_code=404, detail="Icon not found")


@app.get("/", response_class=HTMLResponse)
@app.head("/", response_class=HTMLResponse)
@app.get("/store", response_class=HTMLResponse)
@app.get("/website", response_class=HTMLResponse)
async def serve_storefront_ui():
    from .storefront_page import get_storefront_html
    return HTMLResponse(get_storefront_html())


@app.get("/api/store/catalog")
async def api_store_catalog():
    from .storefront import list_store_products
    return {"status": "success", "products": list_store_products()}


@app.get("/api/store/releases")
async def api_store_releases():
    from .storefront import get_release_manifest
    return {"status": "success", "releases": get_release_manifest()}


@app.post("/api/store/checkout")
async def api_store_checkout(request: Request):
    from .storefront import create_store_order
    body = await request.json()
    remote = _resolve_remote_license_server()
    if remote:
        import urllib.request
        import urllib.error
        try:
            req_r = urllib.request.Request(
                f"{remote}/api/store/checkout",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "CineCut-Desktop/1.0", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req_r, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as he:
            try:
                err_d = json.loads(he.read().decode("utf-8")).get("detail", str(he))
            except Exception:
                err_d = str(he)
            raise HTTPException(status_code=he.code, detail=err_d)
        except Exception:
            pass
    try:
        order = create_store_order(
            product_ids=list(body.get("product_ids") or []),
            buyer_name=str(body.get("buyer_name") or "Creator"),
            buyer_email=str(body.get("buyer_email") or ""),
            currency=str(body.get("currency") or "USD"),
        )
        return {"status": "success", "order": order}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _extract_client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return str(request.client.host if request.client else "127.0.0.1")


@app.post("/api/store/activate")
async def api_store_activate(request: Request):
    from .storefront import activate_license_in_studio
    body = await request.json()
    try:
        res = activate_license_in_studio(
            license_key=str(body.get("license_key") or ""),
            fingerprint=str(body.get("fingerprint") or request.headers.get("x-device-fingerprint") or ""),
            client_ip=_extract_client_ip(request),
            hostname=str(body.get("hostname") or request.headers.get("x-device-hostname") or "Web Client"),
            os_platform=str(body.get("os_platform") or request.headers.get("user-agent", "Browser")[:64]),
            cpu_arch=str(body.get("cpu_arch") or "x64"),
        )
        return res
    except ValueError as e:
        raise HTTPException(status_code=403, detail=str(e))


def _resolve_remote_license_server() -> str:
    env_url = os.environ.get("CINECUT_LICENSE_SERVER", "").strip()
    if env_url:
        return env_url.rstrip("/")
    cfg_p = os.path.abspath(os.path.join("desktop_app", "config.json"))
    if os.path.exists(cfg_p):
        try:
            with open(cfg_p, "r", encoding="utf-8") as fp:
                u = str(json.load(fp).get("license_server_url") or "").strip()
            if u.startswith(("http://", "https://")):
                return u.rstrip("/")
        except Exception:
            pass
    return ""


@app.post("/api/license/verify")
async def api_license_verify(request: Request):
    from .storefront import activate_license_in_studio, LICENSES_FILE
    from .admin_licensing import _sync_unlocked_templates_into_studio
    body = await request.json()
    name_in = str(body.get("name") or body.get("buyer_name") or "").strip()
    key_in = str(body.get("license_key") or body.get("pin_10") or "")
    fp_in = os.environ.get("CINECUT_HW_FINGERPRINT") or str(body.get("fingerprint") or request.headers.get("x-device-fingerprint") or "")
    host_in = os.environ.get("CINECUT_HW_HOST") or str(body.get("hostname") or request.headers.get("x-device-hostname") or "Desktop Client")
    os_in = os.environ.get("CINECUT_HW_OS") or str(body.get("os_platform") or "Desktop")
    arch_in = str(body.get("cpu_arch") or "x64")

    remote = _resolve_remote_license_server()
    if remote:
        import urllib.request
        import urllib.error
        payload = json.dumps({
            "name": name_in,
            "license_key": key_in,
            "fingerprint": fp_in,
            "hostname": host_in,
            "os_platform": os_in,
            "cpu_arch": arch_in,
        }).encode("utf-8")
        req_r = urllib.request.Request(
            f"{remote}/api/license/verify",
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "CineCut-Desktop/1.0", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req_r, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            from .storefront import save_buyer_license_record
            from .template_studio import seal_unlocked_templates_for_buyer
            lic_key = str(data.get("order_id") or "")
            defs = data.get("unlocked_template_defs") or []
            if defs:
                names = seal_unlocked_templates_for_buyer(defs, lic_key, fp_in)
            else:
                names = _sync_unlocked_templates_into_studio(data.get("unlocked_templates") or [], license_key=lic_key, fingerprint=fp_in)
            save_buyer_license_record({
                "license_key": lic_key,
                "account_name": data.get("account_name"),
                "fingerprint": fp_in,
                "offline_token": data.get("offline_token"),
                "activated_at": int(time.time()),
            }, fingerprint=fp_in)
            return {"status": "activated", "order_id": lic_key, "templates": names}
        except urllib.error.HTTPError as he:
            try:
                err_d = json.loads(he.read().decode("utf-8")).get("detail", str(he))
            except Exception:
                err_d = str(he)
            raise HTTPException(status_code=he.code, detail=err_d)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Could not reach license server: {exc}")

    try:
        res = activate_license_in_studio(
            license_key=key_in,
            fingerprint=fp_in,
            client_ip=_extract_client_ip(request),
            hostname=host_in,
            os_platform=os_in,
            cpu_arch=arch_in,
            expected_name=name_in,
        )
        return res
    except ValueError as e:
        raise HTTPException(status_code=403, detail=str(e))


def _evaluate_studio_license(fp_req: str = "") -> Dict[str, Any]:
    """
    Validates encrypted hardware-bound license vault AND checks revocation status online when reachable.
    If Admin / License server is down/unreachable, FAILS OPEN for valid non-revoked buyers;
    if explicitly revoked or blocked, seals revocation state and locks Studio immediately.
    """
    from .storefront import load_buyer_license_record, save_buyer_license_record
    from .template_studio import seal_unlocked_templates_for_buyer

    data = load_buyer_license_record(fp_req)
    if not data:
        return {"licensed": False}

    if data.get("revoked"):
        return {"licensed": False, "revoked": True, "reason": data.get("revoked_reason") or "License revoked by administrator."}

    lic_key = str(data.get("license_key") or "").strip()
    saved_fp = str(data.get("fingerprint") or "").strip()
    effective_fp = fp_req or saved_fp
    if not lic_key or (saved_fp and fp_req and saved_fp != fp_req):
        return {"licensed": False}

    remote = _resolve_remote_license_server()
    def _bg_sync_license_state() -> None:
        if remote:
            import urllib.request
            import urllib.error
            try:
                payload = json.dumps({"license_key": lic_key, "fingerprint": effective_fp}).encode("utf-8")
                req_r = urllib.request.Request(
                    f"{remote}/api/license/check-status",
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "CineCut-Desktop/1.0", "Accept": "application/json"},
                )
                with urllib.request.urlopen(req_r, timeout=3.5) as resp:
                    st = json.loads(resp.read().decode("utf-8"))
                if st.get("revoked") or st.get("device_blocked") or st.get("active") is False:
                    reason = st.get("reason") or "License revoked or blocked by administrator."
                    data["revoked"] = True
                    data["revoked_reason"] = reason
                    save_buyer_license_record(data, fingerprint=effective_fp)
                    return
                defs = st.get("unlocked_template_defs") or []
                if defs:
                    seal_unlocked_templates_for_buyer(defs, lic_key, effective_fp)
                elif st.get("unlocked_templates"):
                    from .admin_licensing import _sync_unlocked_templates_into_studio
                    _sync_unlocked_templates_into_studio(st["unlocked_templates"], license_key=lic_key, fingerprint=effective_fp)
            except urllib.error.HTTPError as he:
                if he.code in (401, 403):
                    data["revoked"] = True
                    data["revoked_reason"] = "License revoked or device blocked by administrator."
                    save_buyer_license_record(data, fingerprint=effective_fp)
            except Exception:
                pass
        else:
            try:
                from .admin_licensing import check_license_revocation_status
                st = check_license_revocation_status(lic_key, effective_fp)
                if not st.get("active", True):
                    data["revoked"] = True
                    data["revoked_reason"] = st.get("reason") or "License revoked by administrator."
                    save_buyer_license_record(data, fingerprint=effective_fp)
            except Exception:
                pass

    threading.Thread(target=_bg_sync_license_state, daemon=True).start()
    return {"licensed": True, **data}


@app.post("/api/license/check-status")
async def api_license_check_status(request: Request):
    from .admin_licensing import check_license_revocation_status
    body = await request.json()
    res = check_license_revocation_status(
        str(body.get("license_key") or ""),
        str(body.get("fingerprint") or ""),
    )
    if not res.get("active", True):
        raise HTTPException(status_code=403, detail=res.get("reason") or "License revoked")
    return res


@app.post("/api/license/heartbeat")
async def api_license_heartbeat(request: Request):
    """Logs active studio usage duration & periodically checks revocation (fails open if backend is down)."""
    from .storefront import load_buyer_license_record, save_buyer_license_record
    from .template_studio import seal_unlocked_templates_for_buyer
    body = await request.json()
    delta = int(body.get("delta_seconds") or 60)
    rendered = bool(body.get("rendered", False))
    fp_req = os.environ.get("CINECUT_HW_FINGERPRINT") or str(body.get("fingerprint") or request.headers.get("x-device-fingerprint") or "")
    lic_key = str(body.get("license_key") or "").strip()

    saved_rec = load_buyer_license_record(fp_req) or {}
    if not lic_key:
        lic_key = str(saved_rec.get("license_key") or "")
    if not lic_key:
        return {"licensed": False}

    remote = _resolve_remote_license_server()
    if remote:
        import urllib.request
        import urllib.error
        try:
            payload = json.dumps({
                "license_key": lic_key,
                "fingerprint": fp_req,
                "delta_seconds": delta,
                "rendered": rendered,
            }).encode("utf-8")
            req_r = urllib.request.Request(
                f"{remote}/api/license/heartbeat",
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "CineCut-Desktop/1.0", "Accept": "application/json"},
            )
            with urllib.request.urlopen(req_r, timeout=3.5) as resp:
                st = json.loads(resp.read().decode("utf-8"))
            defs = st.get("unlocked_template_defs") or []
            if defs:
                seal_unlocked_templates_for_buyer(defs, lic_key, fp_req)
            elif st.get("unlocked_templates"):
                from .admin_licensing import _sync_unlocked_templates_into_studio
                _sync_unlocked_templates_into_studio(st["unlocked_templates"], license_key=lic_key, fingerprint=fp_req)
            return {"licensed": True, **st}
        except urllib.error.HTTPError as he:
            if he.code in (401, 403):
                if saved_rec:
                    saved_rec["revoked"] = True
                    saved_rec["revoked_reason"] = "License revoked or device blocked by administrator."
                    save_buyer_license_record(saved_rec, fingerprint=fp_req)
                raise HTTPException(status_code=403, detail="License revoked or blocked by administrator.")
            return {"licensed": True, "offline_grace": True}
        except Exception:
            return {"licensed": True, "offline_grace": True}

    from .admin_licensing import record_license_usage, _sync_unlocked_templates_into_studio
    res = record_license_usage(lic_key, fingerprint=fp_req, client_ip=_extract_client_ip(request), delta_seconds=delta, rendered=rendered)
    if not res.get("active", True):
        if saved_rec:
            saved_rec["revoked"] = True
            saved_rec["revoked_reason"] = res.get("reason") or "License revoked."
            save_buyer_license_record(saved_rec, fingerprint=fp_req)
        raise HTTPException(status_code=403, detail=res.get("reason") or "License revoked.")
    defs = res.get("unlocked_template_defs") or []
    if defs:
        seal_unlocked_templates_for_buyer(defs, lic_key, fp_req)
    elif res.get("unlocked_templates"):
        _sync_unlocked_templates_into_studio(res["unlocked_templates"], license_key=lic_key, fingerprint=fp_req)
    return {"licensed": True, **res}


@app.get("/api/license/status")
async def api_license_status(request: Request):
    fp_req = os.environ.get("CINECUT_HW_FINGERPRINT") or request.headers.get("x-device-fingerprint") or ""
    return _evaluate_studio_license(fp_req)


@app.post("/api/license/logout")
async def api_license_logout():
    from .storefront import clear_buyer_license_record
    clear_buyer_license_record()
    return {"status": "logged_out"}


_UPDATE_CHECK_CACHE: Dict[str, Any] = {"ts": 0.0, "data": {}}


def _read_local_app_cfg() -> Dict[str, Any]:
    cfg_path = os.path.abspath(os.path.join("desktop_app", "config.json"))
    if os.path.exists(cfg_path):
        try:
            return json.load(open(cfg_path, "r", encoding="utf-8"))
        except Exception:
            pass
    return {}


@app.get("/api/app/latest")
async def api_app_latest():
    from .admin_licensing import admin_dashboard_snapshot
    snap = admin_dashboard_snapshot()
    st = snap.get("settings") or {}
    ru = st.get("release_urls") or {}
    cfg = _read_local_app_cfg()
    cfg_ver = str(cfg.get("version") or os.environ.get("CINECUT_APP_VERSION") or "").strip().lstrip("v")
    st_ver = str(st.get("app_version") or "").strip().lstrip("v")
    resolved_ver = cfg_ver or st_ver or "1.0.0"
    return {
        "version": resolved_ver,
        "local_commit_sha": os.environ.get("CINECUT_APP_COMMIT_SHA") or cfg.get("commit_sha") or "",
        "release_notes": st.get("release_notes") or "",
        "github_repo": st.get("github_repo") or cfg.get("github_repo") or "Danaemisdan/AI-editor",
        "github_branch": st.get("github_branch") or "main",
        "download_urls": {
            "macos": ru.get("macos") or "/api/store/download-app/macos",
            "windows": ru.get("windows") or "/api/store/download-app/windows",
            "linux": ru.get("linux") or "/api/store/download-app/linux",
        },
    }


@app.get("/api/app/update-status")
async def api_app_update_status(force: int = 0):
    """Checks GitHub sealed-patch-latest & releases/latest (cached 45s) for mandatory updates."""
    import urllib.request
    cfg = _read_local_app_cfg()
    local_ver = str(cfg.get("version") or os.environ.get("CINECUT_APP_VERSION") or "1.0.0").strip().lstrip("v")
    local_sha = str(cfg.get("commit_sha") or os.environ.get("CINECUT_APP_COMMIT_SHA") or "").strip()
    gh_repo = str(cfg.get("github_repo") or "Danaemisdan/AI-editor").strip().strip("/")
    is_desktop_runtime = bool(
        os.environ.get("CINECUT_BUYER_APP") == "1"
        or os.path.exists(os.path.abspath("engine_core.bin"))
        or bool(force)
    )
    now = time.time()
    if not force and _UPDATE_CHECK_CACHE.get("data") and (now - float(_UPDATE_CHECK_CACHE.get("ts") or 0)) < 300.0:
        cached = dict(_UPDATE_CHECK_CACHE["data"])
        cached["cached"] = True
        return cached

    remote_sha = ""
    remote_ver = local_ver
    if gh_repo and "/" in gh_repo and is_desktop_runtime:
        web_headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
        def _fetch_gh():
            r_sha, r_ver = "", local_ver
            try:
                tag_req = urllib.request.Request(f"https://github.com/{gh_repo}/releases/tag/sealed-patch-latest", headers=web_headers)
                with urllib.request.urlopen(tag_req, timeout=4.5) as resp:
                    html_txt = resp.read().decode("utf-8", errors="ignore")
                m_sha = re.search(r"commit:([0-9a-f]{7,40})", html_txt)
                if m_sha:
                    r_sha = m_sha.group(1).strip()
            except Exception:
                pass
            try:
                rel_req = urllib.request.Request(f"https://github.com/{gh_repo}/releases/latest", headers=web_headers)
                with urllib.request.urlopen(rel_req, timeout=4.0) as resp:
                    final_url = str(resp.geturl() or "")
                if "/releases/tag/" in final_url:
                    rt = final_url.rstrip("/").split("/")[-1].strip()
                    if rt and rt != "sealed-patch-latest":
                        r_ver = rt.lstrip("v")
            except Exception:
                pass
            return r_sha, r_ver
        remote_sha, remote_ver = await asyncio.to_thread(_fetch_gh)

    def _same_sha(a: str, b: str) -> bool:
        sa, sb = (a or "").strip().lower(), (b or "").strip().lower()
        if not sa or not sb:
            return False
        n = min(len(sa), len(sb), 12)
        return n >= 7 and sa[:n] == sb[:n]

    def _ver_tuple(v: str):
        nums = [int(x) for x in str(v or "0").lstrip("v").split(".") if x.isdigit()]
        return tuple(nums[:4] or [0])

    sha_diff = bool(remote_sha and not _same_sha(remote_sha, local_sha))
    ver_diff = bool(not remote_sha and remote_ver and local_ver and _ver_tuple(remote_ver) > _ver_tuple(local_ver))
    real_desktop = bool(
        os.environ.get("CINECUT_BUYER_APP") == "1"
        or (os.path.exists(os.path.abspath("engine_core.bin")) and not os.path.exists(os.path.abspath(".git")))
    )
    avail = bool(real_desktop and (sha_diff or ver_diff))
    out = {
        "status": "ok",
        "is_desktop_runtime": real_desktop,
        "update_available": avail,
        "mandatory": avail,
        "local_version": local_ver,
        "remote_version": remote_ver,
        "local_sha": local_sha[:12] if local_sha else "",
        "remote_sha": remote_sha[:12] if remote_sha else "",
        "can_restart": os.environ.get("CINECUT_MANAGED_BY_LAUNCHER") == "1",
    }
    if not force:
        _UPDATE_CHECK_CACHE["ts"] = now
        _UPDATE_CHECK_CACHE["data"] = out
    return out


@app.post("/api/app/restart-update")
async def api_app_restart_update():
    """Downloads & applies the latest sealed update, then signals the desktop launcher to relaunch immediately."""
    if os.path.exists(os.path.abspath(".git")) and os.environ.get("CINECUT_BUYER_APP") != "1":
        return {"status": "skipped", "updated": False, "restarting": False, "reason": "dev_workspace"}

    def _apply_now() -> bool:
        try:
            from desktop_app import launcher
            return bool(launcher.check_and_apply_auto_update())
        except Exception as exc:
            logger.warning(f"Immediate update download error: {exc}")
            return False

    updated = await asyncio.to_thread(_apply_now)
    cfg = _read_local_app_cfg()
    if cfg.get("commit_sha"):
        os.environ["CINECUT_APP_COMMIT_SHA"] = str(cfg["commit_sha"])
    if cfg.get("version"):
        os.environ["CINECUT_APP_VERSION"] = str(cfg["version"])
    _UPDATE_CHECK_CACHE["ts"] = 0.0
    _UPDATE_CHECK_CACHE["data"] = {}

    managed = os.environ.get("CINECUT_MANAGED_BY_LAUNCHER") == "1"
    if managed:
        os.makedirs("data", exist_ok=True)
        with open(os.path.join("data", ".relaunch_requested"), "w", encoding="utf-8") as fp:
            fp.write(str(time.time()))
    return {"status": "restarting", "updated": updated, "managed": managed}


def _require_studio_access(request: Request) -> None:
    fp_req = (
        os.environ.get("CINECUT_HW_FINGERPRINT")
        or request.headers.get("x-device-fingerprint")
        or request.query_params.get("fp")
        or ""
    )
    st = _evaluate_studio_license(fp_req)
    if not st.get("licensed"):
        raise HTTPException(
            status_code=401,
            detail=st.get("reason") or "Studio is locked. Activate with your Name, License Key & 10-digit PIN first.",
        )


def _guard_admin_surface(request: Optional[Request] = None) -> None:
    if os.environ.get("CINECUT_BUYER_APP") == "1" or os.path.exists(os.path.abspath("engine_core.bin")):
        raise HTTPException(status_code=404, detail="Not Found")
    if request is not None:
        from .admin_licensing import enforce_owner_local_laptop
        try:
            enforce_owner_local_laptop(_extract_client_ip(request))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))


def _require_admin(request: Request) -> None:
    _guard_admin_surface(request)
    from .admin_licensing import validate_admin_token
    tok = request.headers.get("x-admin-token") or ""
    if not validate_admin_token(tok):
        raise HTTPException(status_code=401, detail="Admin authentication required")


@app.get("/admin", response_class=HTMLResponse)
async def serve_admin_panel(request: Request):
    _guard_admin_surface(request)
    from .admin_page import get_admin_panel_html
    from .admin_licensing import get_current_admin_code_for_banner
    get_current_admin_code_for_banner()
    return HTMLResponse(get_admin_panel_html())


@app.post("/api/admin/login")
async def api_admin_login(request: Request):
    _guard_admin_surface(request)
    from .admin_licensing import verify_and_rotate_admin_code
    body = await request.json()
    res = verify_and_rotate_admin_code(str(body.get("code") or ""), client_ip=_extract_client_ip(request))
    if not res:
        raise HTTPException(status_code=401, detail="Invalid 10-digit single-use passcode")
    return res


@app.get("/api/admin/dashboard")
async def api_admin_dashboard(request: Request):
    _require_admin(request)
    from .admin_licensing import admin_dashboard_snapshot
    return admin_dashboard_snapshot()


@app.post("/api/admin/rotate-code")
async def api_admin_rotate_code(request: Request):
    _require_admin(request)
    from .admin_licensing import manual_rotate_admin_code
    return {"next_admin_code": manual_rotate_admin_code()}


@app.post("/api/admin/accounts")
async def api_admin_create_account(request: Request):
    _require_admin(request)
    from .admin_licensing import create_licensed_account
    body = await request.json()
    try:
        acc = create_licensed_account(
            name=str(body.get("name") or "Creator"),
            email=str(body.get("email") or ""),
            unlocked_templates=list(body.get("unlocked_templates") or ["tpl_movie_review_troll"]),
            max_devices=int(body.get("max_devices") or 1),
            custom_license_key=str(body.get("license_key") or ""),
        )
        return {"status": "success", "account": acc}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/admin/device-action")
async def api_admin_device_action(request: Request):
    _require_admin(request)
    from .admin_licensing import admin_approve_or_block_device
    body = await request.json()
    ok = admin_approve_or_block_device(
        str(body.get("account_id") or ""),
        str(body.get("fingerprint") or ""),
        str(body.get("action") or "block"),
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Account/device not found")
    return {"status": "ok"}


@app.post("/api/admin/revoke")
async def api_admin_revoke(request: Request):
    _require_admin(request)
    from .admin_licensing import admin_toggle_revoke
    body = await request.json()
    ok = admin_toggle_revoke(str(body.get("account_id") or ""), bool(body.get("revoked", True)))
    if not ok:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"status": "ok"}


@app.post("/api/admin/account-templates")
async def api_admin_account_templates(request: Request):
    _require_admin(request)
    from .admin_licensing import admin_update_account_templates
    body = await request.json()
    acc = admin_update_account_templates(
        str(body.get("account_id") or ""),
        list(body.get("unlocked_templates") or []),
        mode=str(body.get("mode") or "replace"),
    )
    if not acc:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"status": "success", "account": acc}


@app.post("/api/admin/settings")
async def api_admin_settings(request: Request):
    _require_admin(request)
    from .admin_licensing import admin_update_settings
    body = await request.json()
    st = admin_update_settings(
        notify_webhook_url=body.get("notify_webhook_url"),
        release_urls=body.get("release_urls"),
        app_version=body.get("app_version"),
        release_notes=body.get("release_notes"),
        github_repo=body.get("github_repo"),
        github_branch=body.get("github_branch"),
        private_templates_url=body.get("private_templates_url"),
    )
    return {"status": "ok", "settings": st}


@app.get("/api/store/pack/{license_key}")
async def api_store_download_pack(license_key: str):
    from .storefront import export_template_pack_payload
    pack = export_template_pack_payload(license_key)
    if not pack:
        raise HTTPException(status_code=404, detail="License key not found")
    payload_bytes = json.dumps(pack, indent=2, ensure_ascii=False).encode("utf-8")
    return StreamingResponse(
        iter([payload_bytes]),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="cinecut-pack-{pack["order_id"]}.json"'},
    )


@app.api_route("/api/store/download-app/{platform}", methods=["GET", "HEAD"])
async def api_store_download_app(platform: str):
    from .storefront import RELEASES_DIR, get_release_manifest
    plat = (platform or "").strip().lower()
    manifest = {r["platform"]: r for r in get_release_manifest()}
    if plat not in manifest:
        raise HTTPException(status_code=404, detail="Unsupported platform. Use macos, windows, or linux.")
    rec = manifest[plat]
    fpath = os.path.join(RELEASES_DIR, rec["filename"])
    if not os.path.isfile(fpath):
        raise HTTPException(status_code=404, detail="Release package not built yet. Run build_cross_platform_releases.py.")
    mime = "application/gzip" if rec["filename"].endswith(".tar.gz") else "application/zip"
    return FileResponse(
        fpath,
        media_type=mime,
        filename=rec["filename"],
        headers={"Content-Disposition": f'attachment; filename="{rec["filename"]}"'},
    )


@app.get("/studio", response_class=HTMLResponse)
@app.head("/studio", response_class=HTMLResponse)
@app.get("/editor", response_class=HTMLResponse)
async def serve_template_studio_ui():
    from .template_studio_page import get_template_studio_html
    return HTMLResponse(get_template_studio_html())


@app.get("/api/studio/templates")
async def api_list_studio_templates():
    from .template_studio import list_templates
    return {"status": "success", "templates": list_templates()}


@app.post("/api/studio/templates")
async def api_create_studio_template(payload: VideoTemplatePayload):
    from .template_studio import create_template
    tpl = create_template(payload.model_dump())
    return {"status": "success", "template": tpl}


@app.put("/api/studio/templates/{template_id}")
async def api_update_studio_template(template_id: str, payload: VideoTemplatePayload):
    from .template_studio import update_template
    tpl = update_template(template_id, payload.model_dump())
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    return {"status": "success", "template": tpl}


@app.delete("/api/studio/templates/{template_id}")
async def api_delete_studio_template(template_id: str):
    from .template_studio import delete_template
    if not delete_template(template_id):
        raise HTTPException(status_code=404, detail="Template not found")
    return {"status": "success", "deleted": template_id}


@app.post("/api/studio/batch-generate")
async def api_start_batch_generate(req: BatchGenerateRequest, request: Request):
    _require_studio_access(request)
    try:
        from .admin_licensing import record_license_usage
        from .storefront import LICENSES_FILE
        if os.path.exists(LICENSES_FILE):
            lk = str(json.load(open(LICENSES_FILE, "r", encoding="utf-8")).get("license_key") or "")
            fp_req = os.environ.get("CINECUT_HW_FINGERPRINT") or request.headers.get("x-device-fingerprint") or ""
            if lk:
                record_license_usage(lk, fingerprint=fp_req, client_ip=_extract_client_ip(request), delta_seconds=0, rendered=True)
    except Exception:
        pass
    from .template_studio import (
        STUDIO_JOBS,
        STUDIO_JOB_CONTROLS,
        build_variation_configs,
        get_template,
        list_templates,
        run_batch_variation_job,
    )

    base_tpl = get_template(req.template_id) if req.template_id else None
    if not base_tpl:
        all_t = list_templates()
        base_tpl = dict(all_t[0]) if all_t else {}
    else:
        base_tpl = dict(base_tpl)

    if req.template_overrides:
        base_tpl.update(req.template_overrides)

    is_qwen_svg_tpl = (base_tpl.get("template_type") in ("qwen_svg", "visualize"))
    initial_clips = [c.strip() for c in (req.clips or []) if c and c.strip()]
    queued_links = [u.strip() for u in (req.review_urls or ([req.review_url] if req.review_url else [])) if u and u.strip()]
    has_any_link = bool(queued_links or (req.announcer_url or "").strip() or (req.trailer_url or "").strip() or (req.local_trailer_file or "").strip() or (req.movie_name or "").strip())
    if not is_qwen_svg_tpl and not initial_clips and not has_any_link:
        raise HTTPException(status_code=400, detail="Select a clip, paste a Video Link, or enter a Movie Name in Step 2.")

    job_id = uuid.uuid4().hex[:10]
    STUDIO_JOB_CONTROLS[job_id] = "running"
    STUDIO_JOBS[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "progress_pct": 3,
        "current_step": "Starting AI pipeline & preparing media...",
        "template_name": base_tpl.get("name", "Custom Template"),
        "language": req.language or base_tpl.get("language") or "te",
        "script_style": req.script_style or base_tpl.get("script_style") or "native",
        "total_variations": max(1, int(req.variation_count or 1)),
        "completed_variations": 0,
        "created_at": int(time.time()),
        "error": None,
        "variations": [
            {
                "index": 1,
                "label": base_tpl.get("name", "Render"),
                "status": "queued",
                "output_video": None,
                "video_url": None,
                "download_url": None,
                "duration": None,
                "error": None,
            }
        ],
    }

    async def _prepare_and_run_studio_job() -> None:
        job = STUDIO_JOBS[job_id]

        def _is_cancelled() -> bool:
            return STUDIO_JOB_CONTROLS.get(job_id) == "cancelled"

        def _dl_prog(pct: int, msg: str) -> None:
            while STUDIO_JOB_CONTROLS.get(job_id) == "paused":
                job["status"] = "paused"
                job["current_step"] = f"Paused — {msg}"
                time.sleep(0.45)
            if _is_cancelled():
                raise RuntimeError("Render cancelled by user.")
            job["status"] = "running"
            job["progress_pct"] = max(int(job.get("progress_pct") or 0), min(28, int(pct)))
            job["current_step"] = msg

        try:
            job["status"] = "running"
            clips = list(initial_clips)

            for link_idx, q_url in enumerate(queued_links):
                if _is_cancelled():
                    raise RuntimeError("Render cancelled by user.")
                job["current_step"] = f"Fetching video link ({link_idx + 1}/{len(queued_links)}) via Chrome / stream..."
                url_path = await asyncio.to_thread(
                    _resolve_review_url_cached,
                    q_url,
                    req.review_start_sec,
                    req.review_duration_sec,
                    _dl_prog,
                    _is_cancelled,
                )
                if url_path:
                    fname = os.path.basename(url_path)
                    if fname not in clips:
                        if link_idx == 0:
                            clips.insert(0, fname)
                        else:
                            clips.append(fname)

            eff_narr_mode = str(req.narrator_mode or (req.template_overrides or {}).get("narrator_mode") or base_tpl.get("narrator_mode") or "").strip().lower()
            is_synth_review = (base_tpl.get("template_type") == "movie_review" and eff_narr_mode in ("natural", "ai_voiceover"))

            if not clips and not is_qwen_svg_tpl and (req.movie_name and req.movie_name.strip()) and not is_synth_review:
                job["current_step"] = f"Searching review/trailer for '{req.movie_name}'..."
                job["progress_pct"] = 6

                def _auto_find_explainer() -> Optional[str]:
                    import yt_dlp
                    q = f"ytsearch6:{req.movie_name.strip()} roast pitch meeting explanation review {req.language or ''}".strip()
                    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "no_warnings": True}) as ydl:
                        res = ydl.extract_info(q, download=False)
                    entries = [e for e in ((res or {}).get("entries") or []) if isinstance(e, dict) and e.get("webpage_url")]
                    entries.sort(key=lambda e: (0 if (150.0 <= float(e.get("duration") or 0) <= 950.0) else 1, -float(e.get("view_count") or 0)))
                    if not entries:
                        return None
                    return _resolve_review_url_cached(
                        entries[0]["webpage_url"],
                        progress_cb=_dl_prog,
                        cancel_check=_is_cancelled,
                    )

                auto_p = await asyncio.to_thread(_auto_find_explainer)
                if auto_p:
                    clips.append(os.path.basename(auto_p))

            if _is_cancelled():
                raise RuntimeError("Render cancelled by user.")

            if not clips and not is_qwen_svg_tpl and not (is_synth_review and ((req.movie_name or "").strip() or (req.trailer_url or "").strip() or (req.local_trailer_file or "").strip())):
                raise RuntimeError("No usable video clip resolved. Check your uploaded clips or link.")

            for c in clips:
                if not _resolve_studio_clip_path(c):
                    raise RuntimeError(f"Clip not found: {c}")

            resolved_intro_clip = req.custom_intro_clip if req.custom_intro_clip is not None else base_tpl.get("custom_intro_clip", "")
            resolved_outro_clip = req.custom_outro_clip if req.custom_outro_clip is not None else base_tpl.get("custom_outro_clip", "")
            if req.custom_intro_url and req.custom_intro_url.strip():
                ip = await asyncio.to_thread(_resolve_review_url_cached, req.custom_intro_url, 0.0, 4.0, _dl_prog, _is_cancelled)
                if ip:
                    resolved_intro_clip = os.path.basename(ip)
            if req.custom_outro_url and req.custom_outro_url.strip():
                op = await asyncio.to_thread(_resolve_review_url_cached, req.custom_outro_url, 0.0, 4.0, _dl_prog, _is_cancelled)
                if op:
                    resolved_outro_clip = os.path.basename(op)

            resolved_announcer_clip = (req.announcer_clip or "").strip()
            if req.announcer_url and req.announcer_url.strip():
                job["current_step"] = "Downloading Announcer Track..."
                ap = await asyncio.to_thread(_resolve_review_url_cached, req.announcer_url.strip(), None, None, _dl_prog, _is_cancelled)
                if ap:
                    resolved_announcer_clip = os.path.basename(ap)
                    if resolved_announcer_clip not in clips:
                        if base_tpl.get("template_type") == "movie_review":
                            clips.insert(0, resolved_announcer_clip)
                        else:
                            clips.append(resolved_announcer_clip)

            if _is_cancelled():
                raise RuntimeError("Render cancelled by user.")

            movie_opts = {
                "movie_name": req.movie_name or "",
                "industry": req.industry or "",
                "release_year": req.release_year or "",
                "trailer_url": req.trailer_url or "",
                "local_trailer_file": req.local_trailer_file or "",
                "bg_removal_mode": req.bg_removal_mode or base_tpl.get("bg_removal_mode", "none"),
                "chroma_color": req.chroma_color or base_tpl.get("chroma_color", "auto"),
                "chroma_similarity": req.chroma_similarity if req.chroma_similarity is not None else base_tpl.get("chroma_similarity", 0.28),
                "intro_style": req.intro_style or base_tpl.get("intro_style", "none"),
                "pinned_shot_indices": req.pinned_shot_indices or [],
                "troll_frequency": req.troll_frequency or base_tpl.get("troll_frequency", "medium"),
                "sequence_blocks": req.sequence_blocks or base_tpl.get("sequence_blocks"),
                "custom_intro_clip": resolved_intro_clip,
                "custom_outro_clip": resolved_outro_clip,
                "announcer_clip": resolved_announcer_clip,
                "voice_id": req.voice_id or base_tpl.get("voice_id", ""),
                "narrator_mode": eff_narr_mode or base_tpl.get("narrator_mode", ""),
                "script_tone": req.script_tone or base_tpl.get("script_tone", "viral_hook"),
                "lang_mix": req.lang_mix or base_tpl.get("lang_mix", "natural_mix"),
                "custom_beats": req.custom_beats or base_tpl.get("custom_beats") or None,
                "troll_prefs": req.troll_prefs or (req.template_overrides or {}).get("troll_prefs") or base_tpl.get("troll_prefs") or {},
                "svg_code": req.svg_code or (req.template_overrides or {}).get("svg_code") or "",
                "svg_prompt": req.svg_prompt or req.topic_prompt or (req.template_overrides or {}).get("svg_prompt") or base_tpl.get("prompt_template") or "",
                "svg_style": req.svg_style or (req.template_overrides or {}).get("svg_style") or "realistic_vector",
                "svg_title": req.svg_title or (req.template_overrides or {}).get("svg_title") or "",
                "svg_subtitle": req.svg_subtitle or (req.template_overrides or {}).get("svg_subtitle") or "",
                "svg_audio": bool(req.svg_audio if req.svg_audio is not None else True),
                "svg_research_web": bool(req.svg_research_web if req.svg_research_web is not None else (req.template_overrides or {}).get("svg_research_web", True)),
                "svg_mode": str(req.svg_mode or (req.template_overrides or {}).get("svg_mode") or "storyboard"),
                "viz_preset": str(req.viz_preset or (req.template_overrides or {}).get("viz_preset") or base_tpl.get("viz_preset") or "turbofan-studio"),
                "viz_topic": str(req.viz_topic or req.topic_prompt or (req.template_overrides or {}).get("viz_topic") or ""),
                "viz_theme": str(req.viz_theme or (req.template_overrides or {}).get("viz_theme") or "dark"),
            }

            job["progress_pct"] = max(int(job.get("progress_pct") or 0), 26)
            job["current_step"] = "Building AI variation plan..."
            variation_configs = await asyncio.to_thread(
                build_variation_configs,
                base_tpl,
                clips,
                req.topic_prompt or base_tpl.get("prompt_template", ""),
                req.variation_count or 1,
                req.variation_axes or base_tpl.get("variation_axes") or ["hooks", "caption_preset", "music"],
                req.language or base_tpl.get("language") or "en",
                req.script_style or base_tpl.get("script_style") or "native",
                MUSIC_DIR,
                llm_director,
                movie_opts,
            )

            job["total_variations"] = len(variation_configs)
            job["language"] = variation_configs[0]["language"] if variation_configs else job["language"]
            job["script_style"] = variation_configs[0]["script_style"] if variation_configs else job["script_style"]
            job["variations"] = [
                {
                    "index": v["index"],
                    "label": v["label"],
                    "angle": v["angle"],
                    "language": v["language"],
                    "script_style": v["script_style"],
                    "aspect_ratio": v["aspect_ratio"],
                    "caption_preset": v["caption_preset"],
                    "caption_position": v["caption_position"],
                    "pacing_mode": v["pacing_mode"],
                    "music_track": v["music_track"],
                    "hook_text": v["headline"],
                    "caption": v["social_caption"],
                    "hashtags": v["hashtags"],
                    "status": "queued",
                    "output_video": None,
                    "video_url": None,
                    "download_url": None,
                    "duration": None,
                    "error": None,
                }
                for v in variation_configs
            ]

            await run_batch_variation_job(
                job_id=job_id,
                variation_configs=variation_configs,
                resolve_clip_fn=_resolve_studio_clip_path,
                media_info_fn=get_media_info,
                temp_dir=TEMP_DIR,
                music_dir=MUSIC_DIR,
                watermark_dir=WATERMARK_DIR,
            )
        except Exception as exc:
            is_cancel = ("cancelled" in str(exc).lower()) or (STUDIO_JOB_CONTROLS.get(job_id) == "cancelled")
            job["status"] = "cancelled" if is_cancel else "failed"
            job["progress_pct"] = 100
            job["error"] = str(exc)
            job["current_step"] = "Render cancelled by user." if is_cancel else f"Failed: {str(exc)[:140]}"
            for v in job.get("variations") or []:
                if v.get("status") not in ("completed",):
                    v["status"] = job["status"]
                    v["error"] = str(exc)

    asyncio.create_task(_prepare_and_run_studio_job())
    return {"status": "success", "job_id": job_id, "job": STUDIO_JOBS[job_id]}


@app.post("/api/studio/jobs/{job_id}/control")
async def api_control_studio_job(job_id: str, request: Request):
    from .template_studio import STUDIO_JOBS, set_studio_job_control
    if job_id not in STUDIO_JOBS:
        raise HTTPException(status_code=404, detail="Batch job not found")
    body = await request.json()
    action = str((body or {}).get("action") or "").strip().lower()
    if action not in ("pause", "resume", "cancel", "stop"):
        raise HTTPException(status_code=400, detail="Unsupported action")
    new_state = set_studio_job_control(job_id, action)
    return {"status": "success", "control_state": new_state, "job": STUDIO_JOBS[job_id]}


@app.get("/api/studio/jobs/{job_id}")
async def api_get_studio_job(job_id: str):
    from .template_studio import STUDIO_JOBS
    job = STUDIO_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")
    return {"status": "success", "job": job}


@app.get("/api/studio/jobs")
async def api_list_studio_jobs():
    from .template_studio import STUDIO_JOBS
    jobs = sorted(STUDIO_JOBS.values(), key=lambda j: j.get("created_at", 0), reverse=True)[:12]
    return {"status": "success", "jobs": jobs}


def _pick_native_folder_dialog(initial_dir: str) -> str:
    """Opens native OS folder picker safely without extra dependencies."""
    try:
        if sys.platform == "darwin":
            safe_init = initial_dir.replace('"', '\\"')
            res = subprocess.run(
                ["osascript", "-e", f'POSIX path of (choose folder with prompt "Choose CineCut Studio Save Folder" default location POSIX file "{safe_init}")'],
                capture_output=True, text=True, timeout=60,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        elif sys.platform.startswith("win"):
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                "$f.Description = 'Choose CineCut Studio Save Folder'; "
                f"$f.SelectedPath = '{initial_dir.replace(chr(39), chr(39)*2)}'; "
                "if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $f.SelectedPath }"
            )
            res = subprocess.run(
                ["powershell.exe", "-STA", "-NoProfile", "-Command", ps],
                capture_output=True, text=True, timeout=60, creationflags=0x08000000,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
    except Exception:
        pass
    return ""


@app.get("/api/studio/saves")
async def api_list_saved_works():
    from .template_studio import get_export_dir, list_saved_works
    return {"status": "success", "export_dir": get_export_dir(), "works": list_saved_works()}


@app.post("/api/studio/saves/export-dir")
async def api_set_export_dir(request: Request):
    from .template_studio import get_export_dir, set_export_dir
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    cur = get_export_dir()
    if (body or {}).get("pick"):
        chosen = await asyncio.to_thread(_pick_native_folder_dialog, cur)
        if not chosen:
            return {"status": "cancelled", "export_dir": cur}
        return {"status": "success", "export_dir": set_export_dir(chosen)}
    new_dir = str((body or {}).get("export_dir") or "").strip()
    if not new_dir:
        raise HTTPException(status_code=400, detail="export_dir is required")
    return {"status": "success", "export_dir": set_export_dir(new_dir)}


@app.post("/api/studio/saves/download")
async def api_save_rendered_output(request: Request):
    from .template_studio import export_and_register_saved_work, get_export_dir
    body = await request.json()
    fn = os.path.basename(str((body or {}).get("filename") or "").strip())
    if not fn:
        raise HTTPException(status_code=400, detail="filename is required")
    src = os.path.join(MEDIA_DIR, fn)
    if not os.path.exists(src):
        src = os.path.join(get_export_dir(), fn)
    if not os.path.exists(src):
        src = os.path.join(TEMP_DIR, fn)
    if not os.path.exists(src):
        raise HTTPException(status_code=404, detail="Rendered file not found")
    dest_dir = get_export_dir()
    if (body or {}).get("choose_folder"):
        picked = await asyncio.to_thread(_pick_native_folder_dialog, dest_dir)
        if not picked:
            return {"status": "cancelled", "saved_path": os.path.join(dest_dir, fn), "export_dir": dest_dir}
        dest_dir = picked
    rec = export_and_register_saved_work(
        src,
        title=str((body or {}).get("title") or fn),
        template_name=str((body or {}).get("template_name") or "Studio Render"),
        dest_dir_override=dest_dir,
    )
    return {"status": "success", **rec}


@app.post("/api/studio/saves/open-folder")
async def api_open_saved_folder(request: Request):
    from .template_studio import get_export_dir
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    target_path = str((body or {}).get("path") or "").strip()
    fn = os.path.basename(str((body or {}).get("filename") or "").strip())
    export_dir = get_export_dir()
    cand_file = target_path if (target_path and os.path.isfile(target_path)) else (os.path.join(export_dir, fn) if fn and os.path.isfile(os.path.join(export_dir, fn)) else (os.path.join(MEDIA_DIR, fn) if fn and os.path.isfile(os.path.join(MEDIA_DIR, fn)) else ""))
    folder = os.path.dirname(cand_file) if cand_file else export_dir
    os.makedirs(folder, exist_ok=True)
    try:
        if sys.platform == "darwin":
            cmd = ["open", "-R", cand_file] if cand_file else ["open", folder]
            subprocess.Popen(cmd)
        elif sys.platform.startswith("win"):
            if cand_file:
                subprocess.Popen(["explorer.exe", f"/select,{os.path.abspath(cand_file)}"])
            else:
                subprocess.Popen(["explorer.exe", os.path.abspath(folder)])
        else:
            subprocess.Popen(["xdg-open", folder])
        return {"status": "success", "opened": cand_file or folder}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not open folder: {exc}")


@app.get("/trolls/{filename}")
async def serve_troll_media(filename: str):
    from video_editor.troll_library import TROLLS_DIR, _ensure_registry, resolve_troll_video_path
    clean = os.path.basename(filename)
    path = os.path.join(TROLLS_DIR, clean)
    if not os.path.exists(path):
        # On-demand render if requesting a starter reaction asset not yet materialized
        for item in _ensure_registry():
            if item.get("filename") == clean and item.get("is_starter"):
                path = await asyncio.to_thread(resolve_troll_video_path, item)
                break
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Troll video not found")
    return FileResponse(path, media_type="video/mp4")


@app.get("/api/studio/trolls")
async def api_list_trolls(
    emotion: Optional[str] = None,
    language: Optional[str] = None,
    q: Optional[str] = None,
    scope: Optional[str] = "all_vault",
):
    from video_editor.troll_library import list_trolls
    include_vault = (scope == "all_vault")
    return {"status": "success", "trolls": list_trolls(emotion=emotion, language=language, q=q, include_vault_media=include_vault)}


@app.post("/api/studio/trolls/upload")
async def api_upload_troll(
    file: UploadFile = File(...),
    title: str = Form("Custom Troll"),
    tags: str = Form(""),
    emotion: str = Form("laugh"),
    language: str = Form("all"),
    insertion_style: str = Form("full_cut"),
):
    from video_editor.troll_library import add_uploaded_troll
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty upload file")
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]
    entry = await asyncio.to_thread(
        add_uploaded_troll,
        content,
        file.filename or "troll.mp4",
        title,
        tag_list,
        emotion,
        language,
        insertion_style,
    )
    return {"status": "success", "troll": entry}


@app.post("/api/studio/trolls/import-youtube")
async def api_import_troll_youtube(req: ImportTrollYouTubeRequest):
    from video_editor.troll_library import import_youtube_troll
    try:
        entry = await asyncio.to_thread(
            import_youtube_troll,
            req.url_or_query,
            req.title,
            req.tags or [],
            req.emotion or "laugh",
            req.language or "all",
            req.start_sec or 0.0,
            req.duration_sec or 2.5,
            req.insertion_style or "full_cut",
        )
        return {"status": "success", "troll": entry}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.delete("/api/studio/trolls/{troll_id}")
async def api_delete_troll(troll_id: str):
    from video_editor.troll_library import delete_troll
    if not delete_troll(troll_id):
        raise HTTPException(status_code=404, detail="Troll not found")
    return {"status": "success", "deleted": troll_id}


@app.post("/api/studio/trolls/promote")
async def api_promote_vault_troll(req: PromoteVaultTrollRequest):
    from video_editor.troll_library import add_uploaded_troll
    src_path = _resolve_studio_clip_path(req.filename)
    if not src_path or not os.path.exists(src_path):
        raise HTTPException(status_code=404, detail=f"Clip not found in vault: {req.filename}")
    with open(src_path, "rb") as fp:
        content = fp.read()
    entry = await asyncio.to_thread(
        add_uploaded_troll,
        content,
        os.path.basename(src_path),
        req.title or os.path.splitext(os.path.basename(src_path))[0],
        req.tags or [req.emotion or "laugh"],
        req.emotion or "laugh",
        req.language or "all",
    )
    return {"status": "success", "troll": entry}


@app.post("/api/studio/check-media-url")
async def api_check_media_url(req: ImportMediaUrlRequest):
    from video_editor.media_importer import inspect_media_url
    try:
        info = await asyncio.to_thread(inspect_media_url, req.url_or_query)
        return {"status": "success", **info}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/studio/import-media-url")
async def api_import_media_url(req: ImportMediaUrlRequest):
    from video_editor.media_importer import download_media_from_url
    try:
        res = await asyncio.to_thread(
            download_media_from_url,
            req.url_or_query,
            TEMP_DIR,
            "imp",
            req.start_sec,
            req.duration_sec,
            1080,
        )
        fname = res["filename"]
        data = load_folders_data()
        data["file_folders"][fname] = req.folder or "YouTube & Drive"
        save_folders_data(data)
        info = get_media_info(res["path"])
        return {
            "status": "success",
            "file": {
                "name": fname,
                "filename": fname,
                "url": f"/media/{fname}",
                "duration": info.get("duration") or res["duration"],
                "media_type": info.get("media_type", "video"),
                "folder": req.folder or "YouTube & Drive",
            },
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/system/permissions")
async def api_get_system_permissions():
    from .system_permissions import check_pc_permissions
    return check_pc_permissions(root_dir=".")


@app.post("/api/system/permissions/request")
async def api_request_system_permissions():
    from .system_permissions import request_pc_permissions
    return request_pc_permissions(root_dir=".", open_os_settings_if_denied=True)


@app.post("/api/studio/preview-intro")
async def api_preview_intro(req: PreviewIntroRequest):
    from video_editor.title_credits_renderer import render_title_card_mp4
    if req.custom_intro_url and req.custom_intro_url.strip():
        custom_p = await asyncio.to_thread(_resolve_review_url_cached, req.custom_intro_url, 0.0, 4.0)
        if custom_p and os.path.exists(custom_p):
            return {"status": "success", "video_url": f"/media/{os.path.basename(custom_p)}", "style": "custom_video"}
    if req.custom_intro_clip:
        custom_p = _resolve_studio_clip_path(req.custom_intro_clip)
        if not custom_p:
            raise HTTPException(status_code=404, detail="Custom intro clip not found")
        return {"status": "success", "video_url": f"/media/{os.path.basename(custom_p)}", "style": "custom_video"}

    lang_defaults = llm_director._default_copy_for_lang(req.language or "te", req.script_style or "native")
    headline = (req.headline or req.movie_name or lang_defaults["hook_text"]).strip()[:56]
    subtitle = (req.subtitle or lang_defaults["caption"]).strip()[:100]
    out_name = f"temp_preview_intro_{int(time.time())}.mp4"
    out_path = os.path.join(TEMP_DIR, out_name)

    cfg = {
        "eyebrow": f"{(req.industry or 'CINEMA').upper()} // {req.release_year or 'PREVIEW'}",
        "headline": headline,
        "accent_word": headline.split()[-1] if headline.split() else "",
        "subtitle": subtitle,
        "footer_tag": f"INTRO PREVIEW ({req.intro_style})",
        "aspect_ratio": req.aspect_ratio or "9:16",
        "intro_style": req.intro_style or "kinetic_spotlight",
    }
    await asyncio.to_thread(render_title_card_mp4, cfg, out_path, 2.2, 24)
    return {"status": "success", "video_url": f"/media/{out_name}", "style": req.intro_style}


@app.get("/api/studio/qwen-svg/styles")
async def api_qwen_svg_styles():
    from video_editor.qwen_svg_engine import QWEN_SVG_STYLES

    styles = [
        {
            "key": k,
            "label": v["label"],
            "desc": v["desc"],
            "accent": v["accent"],
            "bg": v["bg"],
        }
        for k, v in QWEN_SVG_STYLES.items()
    ]
    return {
        "styles": styles,
        "harness": "Qwen2.5-1.5B-Instruct Pure-Code SVG Harness (inspired by QwenLM/Qwen-SVG)",
    }


@app.post("/api/studio/qwen-svg/generate")
async def api_qwen_svg_generate(req: QwenSVGRequest):
    from video_editor.qwen_svg_engine import QwenSVGHarness

    prompt_clean = (req.prompt or "").strip()
    if not prompt_clean:
        raise HTTPException(status_code=400, detail="Please enter a visual prompt for Qwen-SVG.")
    harness = QwenSVGHarness(llm_director=llm_director)
    dur = max(1.5, min(14400.0, float(req.duration or 3.2)))
    try:
        res = await asyncio.to_thread(
            harness.generate_svg,
            prompt_clean,
            req.style or "realistic_vector",
            req.aspect_ratio or "9:16",
            req.title or "",
            req.subtitle or "",
            dur,
            bool(req.enable_audio_code),
            bool(req.research_web if req.research_web is not None else True),
        )
    except ValueError as mod_err:
        raise HTTPException(status_code=400, detail=str(mod_err))
    svg_name = f"qsvg_{int(time.time() * 1000)}.svg"
    svg_path = os.path.join(TEMP_DIR, svg_name)
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(res["svg"])
    return {
        "status": "success",
        "svg": res["svg"],
        "frames_svg": res.get("frames_svg") or [],
        "svg_url": f"/media/{svg_name}",
        "svg_filename": svg_name,
        "style": res["style"],
        "style_label": res["style_label"],
        "aspect_ratio": res["aspect_ratio"],
        "width": res["width"],
        "height": res["height"],
        "blueprint": res["blueprint"],
        "research_sources": res.get("research_sources") or [],
        "reality_context": (res.get("blueprint") or {}).get("reality_context") or "",
        "rig": (res.get("blueprint") or {}).get("rig") or "breath_tilt",
        "physics": (res.get("blueprint") or {}).get("physics") or "ambient_glow",
        "critique_report": res.get("critique_report") or (res.get("blueprint") or {}).get("critique_report") or {},
        "moderation": res.get("moderation") or {},
    }


@app.post("/api/studio/qwen-svg/export-video")
async def api_qwen_svg_export_video(req: QwenSVGExportVideoRequest):
    from video_editor.qwen_svg_engine import render_svg_to_mp4

    svg_code = (req.svg_code or "").strip()
    if "<svg" not in svg_code.lower():
        raise HTTPException(status_code=400, detail="Invalid SVG payload.")
    safe_prefix = re.sub(r"[^a-zA-Z0-9_-]", "", req.filename_prefix or "qsvg")[:16] or "qsvg"
    if not safe_prefix.startswith("qsvg"):
        safe_prefix = f"qsvg_{safe_prefix}"
    out_name = f"{safe_prefix}_{int(time.time() * 1000)}.mp4"
    out_path = os.path.join(TEMP_DIR, out_name)
    dur = max(1.5, min(14400.0, float(req.duration or 3.2)))
    fps = max(15, min(30, int(req.fps or 24)))
    ar = req.aspect_ratio or "9:16"
    await asyncio.to_thread(render_svg_to_mp4, svg_code, out_path, dur, fps, ar)
    if not os.path.exists(out_path) or os.path.getsize(out_path) < 1024:
        raise HTTPException(status_code=500, detail="Failed to render Qwen-SVG video clip.")
    info = get_media_info(out_path)
    thumb_url = get_or_create_thumbnail(out_path, out_name) if info["media_type"] == "video" else None
    return {
        "status": "success",
        "filename": out_name,
        "video_url": f"/media/{out_name}",
        "thumb_url": thumb_url,
        "duration": info["duration"],
        "width": info["width"],
        "height": info["height"],
    }


@app.get("/api/studio/visualize/presets")
async def api_visualize_presets():
    from video_editor.visualize_engine import list_visualize_presets

    return {"presets": list_visualize_presets()}


@app.post("/api/studio/visualize/preview")
async def api_visualize_preview(req: VisualizePreviewRequest):
    from video_editor.visualize_engine import resolve_visualize_html

    preset = str(req.preset or "turbofan-studio").strip()
    topic = str(req.prompt or "").strip()
    theme = str(req.theme or "dark").strip()
    resolved = await asyncio.to_thread(resolve_visualize_html, preset, topic, theme, llm_director)
    html_text = resolved.get("html") or ""
    if not html_text:
        raise HTTPException(status_code=500, detail="Unable to build interactive Visualize HTML.")
    fname = f"vizprev_{int(time.time() * 1000)}.html"
    fpath = os.path.join(TEMP_DIR, fname)
    with open(fpath, "w", encoding="utf-8") as fh:
        fh.write(html_text)
    steps_meta = []
    if isinstance(resolved.get("steps"), list):
        steps_meta = [{"title": s.get("title") or s.get("tab") or f"Step {i + 1}"} for i, s in enumerate(resolved["steps"])]
    return {
        "status": "success",
        "mode": resolved.get("mode", "preset"),
        "slug": resolved.get("slug", preset),
        "title": resolved.get("title") or "Interactive Visualize Lesson",
        "preview_url": f"/api/studio/visualize/frame/{fname}",
        "steps": steps_meta,
        "reality_context": resolved.get("reality_context") or "",
    }


@app.get("/api/studio/visualize/frame/{fname}")
async def api_visualize_frame(fname: str):
    clean = re.sub(r"[^a-zA-Z0-9._-]", "", fname or "")
    fpath = os.path.join(TEMP_DIR, clean)
    if not clean.endswith(".html") or not os.path.isfile(fpath):
        raise HTTPException(status_code=404, detail="Visualize frame not found.")
    with open(fpath, "r", encoding="utf-8", errors="ignore") as fh:
        return HTMLResponse(content=fh.read())


@app.post("/api/studio/preview-cutout")
async def api_preview_cutout(req: PreviewCutoutRequest):
    from video_editor.background_remover import render_cutout_preview_png
    from video_editor.movie_review_director import acquire_movie_footage

    fg_path = _resolve_studio_clip_path(req.foreground_clip) if req.foreground_clip else ""
    if not fg_path and req.review_url and req.review_url.strip():
        try:
            fg_path = await asyncio.to_thread(
                _resolve_review_url_cached,
                req.review_url,
                req.review_start_sec,
                req.review_duration_sec,
            ) or ""
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not fetch Review Video Link: {exc}")
    if not fg_path:
        raise HTTPException(status_code=404, detail="Select a review clip or paste a Review Video Link in Slot A first")

    bg_path = _resolve_studio_clip_path(req.background_clip) if req.background_clip else None
    if not bg_path and (req.trailer_url or req.movie_name):
        try:
            tr_info = await asyncio.to_thread(
                acquire_movie_footage,
                req.movie_name or "",
                req.industry or "",
                req.release_year or "",
                req.trailer_url or None,
                None,
            )
            bg_path = tr_info["path"]
        except Exception:
            bg_path = None

    from .template_studio import resolve_aspect_dimensions
    tw, th = resolve_aspect_dimensions(req.aspect_ratio)
    out_name = f"temp_preview_cutout_{int(time.time())}.png"
    out_path = os.path.join(TEMP_DIR, out_name)

    await asyncio.to_thread(
        render_cutout_preview_png,
        fg_path,
        bg_path,
        out_path,
        req.bg_removal_mode or "face_cutout",
        req.chroma_color or "auto",
        float(req.chroma_similarity or 0.28),
        tw,
        th,
        "bottom_center",
    )
    return {"status": "success", "image_url": f"/media/{out_name}"}


@app.get("/api/studio/voice-catalog")
async def api_studio_voice_catalog(request: Request):
    _require_studio_access(request)
    from video_editor.movie_recap_director import VOICE_CATALOG
    return {"status": "success", "catalog": VOICE_CATALOG}


@app.post("/api/studio/voice-preview")
async def api_studio_voice_preview(req: VoicePreviewRequest, request: Request):
    _require_studio_access(request)
    import hashlib
    from video_editor.movie_recap_director import resolve_voice_profile, synthesize_single_tts_audio

    lang = str(req.language or "te").strip().lower()[:2]
    voice, rate, pitch = resolve_voice_profile(
        voice_mode=req.voice_mode or "natural",
        voice_id=req.voice_id or "",
        language=lang,
    )
    samples = {
        "te": (
            "హలో ఫ్రెండ్స్, ఈ scene లో hero secret room లోకి వెళ్లి emergency file చూస్తాడు."
            if voice.startswith("hima_te:")
            else "ఈరోజు మనం చూడబోయే సినిమా కథలో ప్రతి సన్నివేశం ఎంతో ఆసక్తిగా ఉంటుంది."
        ),
        "hi": "हेलो दोस्तों, इस scene में hero secret room में जाकर emergency file देखता है।",
        "ta": "ஹலோ நண்பர்களே, இந்த scene-ல் hero secret room-க்கு போய் அந்த emergency file பார்க்குறான்.",
        "ml": "ഹലോ ഫ്രണ്ട്സ്, ഈ scene-ൽ hero secret room-ൽ കയറി ആ emergency file കാണുന്നു.",
        "kn": "ಹಲೋ ಫ್ರೆಂಡ್ಸ್, ಈ scene ನಲ್ಲಿ hero secret room ಗೆ ಹೋಗಿ ಆ emergency file ನೋಡ್ತಾನೆ.",
        "en": "Every scene in this story pulls us deeper into an unforgettable mystery.",
    }
    sample_txt = samples.get(lang, samples["en"])
    key = hashlib.md5(f"v5|{voice}|{rate}|{pitch}|{lang}".encode()).hexdigest()[:12]
    out_mp3 = f"voice_prev_{key}.mp3"
    out_path = os.path.join(TEMP_DIR, out_mp3)
    if not os.path.exists(out_path) or os.path.getsize(out_path) < 256:
        try:
            await synthesize_single_tts_audio(sample_txt, out_path, voice=voice, rate=rate, pitch=pitch, language=lang)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Voice preview error: {exc}")
    return {"status": "success", "audio_url": f"/media/{out_mp3}", "voice": voice, "rate": rate, "pitch": pitch}


def _is_studio_session_clip(fname: str) -> bool:
    fl = str(fname or "").lower()
    ext = os.path.splitext(fl)[1]
    if ext not in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mp3", ".wav", ".m4a"):
        return False
    skip_prefixes = (
        "norm_", "temp_", "conv_", "thumb_", "action_thumb_", "slum_art_", "badge",
        "watermark", "clean_", "dub_", "voice_prev_", "stitched_", "mrecap_", "mrev_",
        "tpl_", "url_rev_", "test_",
    )
    if fl.startswith(skip_prefixes) or fl.endswith(".part") or "smoke" in fl:
        return False
    return True


@app.get("/api/studio/clips")
async def api_studio_list_clips(request: Request):
    _require_studio_access(request)
    files = []
    if os.path.exists(TEMP_DIR):
        for f in sorted(os.listdir(TEMP_DIR), key=lambda x: os.path.getmtime(os.path.join(TEMP_DIR, x)), reverse=True):
            fp = os.path.join(TEMP_DIR, f)
            if not os.path.isfile(fp) or not _is_studio_session_clip(f):
                continue
            info = get_media_info(fp)
            files.append({
                "name": f,
                "media_type": info["media_type"],
                "size_kb": os.path.getsize(fp) // 1024,
                "duration": info["duration"],
                "width": info["width"],
                "height": info["height"],
                "url": f"/media/{f}",
            })
    return {"files": files}


class ClearStudioClipsRequest(BaseModel):
    names: Optional[List[str]] = None


@app.post("/api/studio/clips/clear")
async def api_studio_clear_clips(request: Request, req: Optional[ClearStudioClipsRequest] = None):
    _require_studio_access(request)
    removed = 0
    req_names = set(os.path.basename(n) for n in ((req.names if req else None) or []) if n)
    if os.path.exists(TEMP_DIR):
        for f in list(os.listdir(TEMP_DIR)):
            fp = os.path.join(TEMP_DIR, f)
            if not os.path.isfile(fp):
                continue
            if req_names:
                if f not in req_names:
                    continue
            elif not (_is_studio_session_clip(f) or f.startswith("url_rev_")):
                continue
            try:
                os.remove(fp)
                removed += 1
            except Exception:
                pass
    return {"status": "success", "removed": removed}


@app.delete("/api/studio/clips/{clip_name}")
async def api_studio_delete_clip(clip_name: str, request: Request):
    _require_studio_access(request)
    safe_name = os.path.basename(clip_name or "")
    fp = os.path.join(TEMP_DIR, safe_name)
    if safe_name and os.path.isfile(fp):
        os.remove(fp)
        return {"status": "success", "removed": safe_name}
    return {"status": "not_found", "removed": ""}


class TrollScoutRequest(BaseModel):
    query: Optional[str] = ""
    celeb: Optional[str] = ""
    movie: Optional[str] = ""
    era: Optional[str] = ""
    situation: Optional[str] = ""
    troll_type: Optional[str] = ""
    language: Optional[str] = "all"


@app.post("/api/studio/trolls/scout")
async def api_studio_scout_troll(req: TrollScoutRequest, request: Request):
    _require_studio_access(request)
    from video_editor.troll_library import ensure_targeted_troll_clip
    entry = await asyncio.to_thread(
        ensure_targeted_troll_clip,
        query_hint=req.query or "",
        emotion="laugh",
        language=req.language or "all",
        celeb=req.celeb or "",
        movie=req.movie or "",
        era=req.era or "",
        situation=req.situation or "",
        troll_type=req.troll_type or "",
    )
    if not entry:
        raise HTTPException(status_code=404, detail="No matching meme clip found online/offline — try another celeb or dialogue keyword.")
    return {"status": "success", "troll": entry}


class ScriptExportRequest(BaseModel):
    filename: Optional[str] = "CineCut_Narration_Script.txt"
    content: str = ""
    save_as: bool = False


class DubExportRequest(BaseModel):
    audio_url: str = ""
    filename: Optional[str] = "CineCut_Live_Dubbing.wav"


def _resolve_user_downloads_dir() -> str:
    """Resolves real OS Downloads folder (handling Windows OneDrive / custom Known Folder redirection cleanly)."""
    if sys.platform.startswith("win"):
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as k:
                for val_name in ("{374DE290-123F-4565-9164-39C4925E467B}", "{7D83EE9B-2244-4E70-B1F5-5393042AF1E4}"):
                    try:
                        raw_p, _ = winreg.QueryValueEx(k, val_name)
                        if raw_p:
                            exp = os.path.expandvars(str(raw_p)).strip()
                            if exp and os.path.isdir(exp):
                                return exp
                    except OSError:
                        continue
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


def _pick_native_save_file_dialog(default_name: str, initial_dir: str) -> str:
    """Opens a guaranteed foreground OS Save As dialog across macOS and Windows (Win32 GetSaveFileNameW -> STA PowerShell fallback)."""
    try:
        if sys.platform == "darwin":
            safe_dir = initial_dir.replace('"', '\\"')
            safe_name = default_name.replace('"', '\\"')
            out = subprocess.check_output(
                ["osascript", "-e", f'POSIX path of (choose file name with prompt "Save Script File" default location (POSIX file "{safe_dir}") default name "{safe_name}")'],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            return out or "__CANCELLED__"
        if sys.platform.startswith("win"):
            ext = os.path.splitext(default_name)[1].lstrip(".").lower() or "txt"
            # 1. Native in-process Win32 comdlg32.GetSaveFileNameW (zero PowerShell startup latency)
            try:
                import ctypes
                from ctypes import wintypes

                class _OPENFILENAMEW(ctypes.Structure):
                    _fields_ = [
                        ("lStructSize", wintypes.DWORD),
                        ("hwndOwner", wintypes.HWND),
                        ("hInstance", wintypes.HINSTANCE),
                        ("lpstrFilter", wintypes.LPCWSTR),
                        ("lpstrCustomFilter", wintypes.LPWSTR),
                        ("nMaxCustFilter", wintypes.DWORD),
                        ("nFilterIndex", wintypes.DWORD),
                        ("lpstrFile", wintypes.LPWSTR),
                        ("nMaxFile", wintypes.DWORD),
                        ("lpstrFileTitle", wintypes.LPWSTR),
                        ("nMaxFileTitle", wintypes.DWORD),
                        ("lpstrInitialDir", wintypes.LPCWSTR),
                        ("lpstrTitle", wintypes.LPCWSTR),
                        ("Flags", wintypes.DWORD),
                        ("nFileOffset", wintypes.WORD),
                        ("nFileExtension", wintypes.WORD),
                        ("lpstrDefExt", wintypes.LPCWSTR),
                        ("lCustData", wintypes.LPARAM),
                        ("lpfnHook", ctypes.c_void_p),
                        ("lpTemplateName", wintypes.LPCWSTR),
                        ("pvReserved", ctypes.c_void_p),
                        ("dwReserved", wintypes.DWORD),
                        ("FlagsEx", wintypes.DWORD),
                    ]

                ole32 = ctypes.windll.ole32
                comdlg32 = ctypes.windll.comdlg32
                user32 = ctypes.windll.user32
                com_hr = ole32.CoInitializeEx(None, 0x2)
                try:
                    file_buf = ctypes.create_unicode_buffer(default_name, 1024)
                    filt = f"{ext.upper()} Files (*.{ext})\0*.{ext}\0All Files (*.*)\0*.*\0\0"
                    ofn = _OPENFILENAMEW()
                    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
                    ofn.hwndOwner = user32.GetForegroundWindow() or None
                    ofn.lpstrFilter = filt
                    ofn.nFilterIndex = 1
                    ofn.lpstrFile = ctypes.cast(file_buf, wintypes.LPWSTR)
                    ofn.nMaxFile = 1024
                    ofn.lpstrInitialDir = initial_dir if os.path.isdir(initial_dir) else os.path.expanduser("~")
                    ofn.lpstrTitle = "Save CineCut Script As"
                    # OFN_OVERWRITEPROMPT (0x2) | OFN_NOCHANGEDIR (0x8) | OFN_PATHMUSTEXIST (0x800) | OFN_EXPLORER (0x80000)
                    ofn.Flags = 0x0008080A
                    ofn.lpstrDefExt = ext
                    ok = comdlg32.GetSaveFileNameW(ctypes.byref(ofn))
                    if ok:
                        chosen = str(file_buf.value or "").strip()
                        if chosen:
                            return chosen
                    err_code = comdlg32.CommDlgExtendedError()
                    if err_code == 0:
                        return "__CANCELLED__"
                finally:
                    if com_hr in (0, 1):
                        ole32.CoUninitialize()
            except Exception:
                pass

            # 2. PowerShell STA fallback (without SW_HIDE so SaveFileDialog stays visible!)
            ps_dir = (initial_dir if os.path.isdir(initial_dir) else os.path.expanduser("~")).replace("'", "''")
            ps_name = default_name.replace("'", "''")
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d = New-Object System.Windows.Forms.SaveFileDialog; "
                f"$d.InitialDirectory = '{ps_dir}'; $d.FileName = '{ps_name}'; "
                f"$d.Filter = '{ext.upper()} Files (*.{ext})|*.{ext}|All Files (*.*)|*.*'; "
                "$d.AddExtension = $true; "
                "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.FileName } else { Write-Output '__CANCELLED__' }"
            )
            out = subprocess.check_output(
                ["powershell.exe", "-STA", "-NoProfile", "-Command", ps],
                text=True,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000,
            ).strip()
            if out:
                return out
    except subprocess.CalledProcessError:
        return "__CANCELLED__"
    except Exception:
        pass
    return "__UNAVAILABLE__"


@app.post("/api/studio/script/export")
async def api_studio_export_script(req: ScriptExportRequest, request: Request):
    _require_studio_access(request)
    from .template_studio import get_export_dir
    raw_txt = str(req.content or "")
    if not raw_txt.strip():
        raise HTTPException(status_code=400, detail="Script content is empty.")
    safe_fn = os.path.basename(str(req.filename or "CineCut_Narration_Script.txt")).replace(" ", "_")
    safe_fn = re.sub(r"[^A-Za-z0-9_.\-]", "_", safe_fn) or "CineCut_Narration_Script.txt"

    downloads_dir = _resolve_user_downloads_dir()
    export_dir = get_export_dir()
    dest_path = os.path.join(downloads_dir, safe_fn)
    dialog_fallback = False
    if req.save_as:
        picked = await asyncio.to_thread(_pick_native_save_file_dialog, safe_fn, downloads_dir)
        if picked == "__CANCELLED__":
            return {"status": "cancelled"}
        if picked and picked != "__UNAVAILABLE__":
            dest_path = picked
        else:
            # Never lose the script if a Windows security policy blocks file pickers — auto-save to Downloads cleanly!
            dialog_fallback = True

    saved_ok = False
    try:
        os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
        with open(dest_path, "w", encoding="utf-8-sig") as fp:
            fp.write(raw_txt)
        saved_ok = True
    except OSError:
        dest_path = os.path.join(export_dir, safe_fn)
        os.makedirs(export_dir, exist_ok=True)
        with open(dest_path, "w", encoding="utf-8-sig") as fp:
            fp.write(raw_txt)
        saved_ok = True

    if saved_ok and not req.save_as and os.path.abspath(os.path.dirname(dest_path)) != os.path.abspath(export_dir):
        try:
            os.makedirs(export_dir, exist_ok=True)
            with open(os.path.join(export_dir, safe_fn), "w", encoding="utf-8-sig") as efp:
                efp.write(raw_txt)
        except OSError:
            pass

    os.makedirs(TEMP_DIR, exist_ok=True)
    temp_copy = os.path.join(TEMP_DIR, safe_fn)
    with open(temp_copy, "w", encoding="utf-8-sig") as tfp:
        tfp.write(raw_txt)

    return {
        "status": "success",
        "filename": safe_fn,
        "saved_path": os.path.abspath(dest_path),
        "dialog_fallback": dialog_fallback,
        "download_url": f"/api/studio/script/download/{urllib.parse.quote(safe_fn)}",
    }


@app.get("/api/studio/script/download/{filename}")
async def api_studio_download_script_file(filename: str, request: Request):
    _require_studio_access(request)
    from fastapi.responses import FileResponse
    from .template_studio import get_export_dir
    safe_fn = os.path.basename(filename or "")
    cand = os.path.join(TEMP_DIR, safe_fn)
    if not os.path.isfile(cand):
        cand = os.path.join(_resolve_user_downloads_dir(), safe_fn)
    if not os.path.isfile(cand):
        cand = os.path.join(get_export_dir(), safe_fn)
    if not safe_fn or not os.path.isfile(cand):
        raise HTTPException(status_code=404, detail="Exported script file not found")
    return FileResponse(
        cand,
        media_type="text/plain; charset=utf-8",
        filename=safe_fn,
        headers={"Content-Disposition": f'attachment; filename="{safe_fn}"'},
    )


@app.post("/api/studio/dubbing/export")
async def api_studio_export_dub_audio(req: DubExportRequest, request: Request):
    _require_studio_access(request)
    import shutil
    bn = os.path.basename(str(req.audio_url or "").split("?", 1)[0])
    if not bn:
        raise HTTPException(status_code=400, detail="No merged dubbing audio file found.")
    src = os.path.join(TEMP_DIR, bn)
    if not os.path.isfile(src):
        src = os.path.join(MEDIA_DIR, bn)
    if not os.path.isfile(src):
        raise HTTPException(status_code=404, detail="Merged dubbing file not found.")
    safe_fn = re.sub(r"[^A-Za-z0-9_.\-]", "_", os.path.basename(req.filename or "CineCut_Live_Dubbing.wav")) or "CineCut_Live_Dubbing.wav"
    downloads_dir = _resolve_user_downloads_dir()
    os.makedirs(downloads_dir, exist_ok=True)
    dest_path = os.path.join(downloads_dir, safe_fn)
    shutil.copy2(src, dest_path)
    return {
        "status": "success",
        "filename": safe_fn,
        "saved_path": dest_path,
        "download_url": f"/media/{urllib.parse.quote(bn)}",
    }


@app.get("/api/studio/stream-clip")
async def api_studio_stream_clip(request: Request, name: str = "", review_url: str = ""):
    _require_studio_access(request)
    from fastapi.responses import FileResponse
    path = _resolve_studio_clip_path(name) if name else ""
    if (not path or not os.path.exists(path)) and review_url:
        path = _find_existing_cached_review_url(review_url) or ""
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Clip not found for preview/dubbing")
    return FileResponse(path)


@app.post("/api/studio/generate-script")
async def api_studio_generate_script(req: GenerateScriptRequest, request: Request):
    _require_studio_access(request)
    from .template_studio import STUDIO_JOBS, STUDIO_JOB_CONTROLS
    from video_editor.llm_director import LLMDirector
    from video_editor.movie_recap_director import generate_recap_script_only

    initial_clips = [c.strip() for c in (req.clips or []) if c and c.strip()]
    queued_links = [u.strip() for u in (req.review_urls or ([req.review_url] if req.review_url else [])) if u and u.strip()]
    if not initial_clips and not queued_links:
        raise HTTPException(status_code=400, detail="Select a clip or paste a link before generating script.")

    job_id = "scr_" + uuid.uuid4().hex[:8]
    STUDIO_JOB_CONTROLS[job_id] = "running"
    STUDIO_JOBS[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "progress_pct": 4,
        "current_step": "Preparing media for script extraction...",
        "error": None,
        "script_result": None,
    }

    async def _run_script_job() -> None:
        job = STUDIO_JOBS[job_id]

        def _is_cancelled() -> bool:
            return STUDIO_JOB_CONTROLS.get(job_id) == "cancelled"

        def _prog(pct: int, msg: str) -> None:
            if _is_cancelled():
                raise RuntimeError("Script generation cancelled.")
            job["status"] = "running"
            # Clamp monotonically so parallel/sub-stage callbacks never jump the progress bar backwards
            prev_p = int(job.get("progress_pct") or 4)
            job["progress_pct"] = max(prev_p, max(4, min(98, int(pct))))
            job["current_step"] = msg

        try:
            job["status"] = "running"
            clips = list(initial_clips)
            if not clips and queued_links:
                _prog(8, "Downloading link clip for script analysis...")
                dl_p = await asyncio.to_thread(
                    _resolve_review_url_cached,
                    queued_links[0],
                    None,
                    None,
                    _prog,
                    _is_cancelled,
                )
                if dl_p:
                    clips.insert(0, os.path.basename(dl_p))
            movie_path = _resolve_studio_clip_path(clips[0]) if clips else ""
            if not movie_path or not os.path.exists(movie_path):
                raise RuntimeError("Could not locate source video file for script generation.")
            res = await asyncio.to_thread(
                generate_recap_script_only,
                movie_video_path=movie_path,
                movie_name=(req.movie_name or "Movie").strip(),
                industry=(req.industry or "South Korea").strip(),
                release_year=(req.release_year or "2026").strip(),
                language=(req.language or "te").strip(),
                part=1,
                num_parts=1 if req.part_mode == "full_movie" else 2,
                target_duration=float(req.target_duration or 265.0),
                enable_title_ocr=bool(req.enable_title_card),
                llm_director=LLMDirector(),
                temp_dir=os.path.join(TEMP_DIR, job_id),
                progress_cb=_prog,
                script_tone=(req.script_tone or "viral_hook").strip(),
                lang_mix=(req.lang_mix or "natural_mix").strip(),
                script_style=(req.script_style or "native").strip(),
            )
            res["resolved_clip"] = os.path.basename(movie_path)
            job["script_result"] = res
            job["progress_pct"] = 100
            job["status"] = "completed"
            job["current_step"] = f"Script generated ({len(res.get('beats') or [])} timed scenes)"
        except Exception as exc:
            job["status"] = "failed"
            job["progress_pct"] = 100
            job["error"] = str(exc)
            job["current_step"] = f"Script failed: {str(exc)[:140]}"

    asyncio.create_task(_run_script_job())
    return {"status": "queued", "job_id": job_id}


# --- Movie Intelligence Agent API (SQLite Persistent Memory + Evidence Provenance) ---
@app.get("/api/studio/intelligence/movies")
async def api_intel_list_movies(request: Request):
    _require_studio_access(request)
    from video_editor.movie_intelligence import MovieMemoryStore
    store = MovieMemoryStore()
    try:
        return {"status": "ok", "movies": store.list_movies()}
    finally:
        store.close()


@app.post("/api/studio/intelligence/analyze")
async def api_intel_analyze_movie(req: MovieIntelligenceAnalyzeRequest, request: Request):
    _require_studio_access(request)
    from .template_studio import STUDIO_JOBS
    from video_editor.movie_intelligence import run_movie_intelligence_pipeline

    clip_name = (req.clips or [""])[0].strip() if req.clips else ""
    src_path = (req.video_path or "").strip()
    if not src_path and clip_name:
        src_path = _resolve_studio_clip_path(clip_name) or ""
    if not src_path or not os.path.exists(src_path):
        raise HTTPException(status_code=400, detail="Select a valid movie clip or path for Movie Intelligence analysis.")

    job_id = "mi_" + uuid.uuid4().hex[:8]
    STUDIO_JOBS[job_id] = {
        "job_id": job_id,
        "status": "queued",
        "progress_pct": 2,
        "current_step": "Initializing Movie Intelligence pipeline...",
        "error": None,
        "movie_id": None,
        "workspace": None,
    }

    async def _run_intel_job() -> None:
        job = STUDIO_JOBS[job_id]

        def _prog(pct: int, msg: str) -> None:
            job["status"] = "running"
            job["progress_pct"] = max(int(job.get("progress_pct") or 2), max(2, min(99, int(pct))))
            job["current_step"] = msg

        try:
            job["status"] = "running"
            ws = await asyncio.to_thread(
                run_movie_intelligence_pipeline,
                video_path=src_path,
                title=(req.movie_name or "").strip(),
                release_year=(req.release_year or "").strip(),
                industry=(req.industry or "Tollywood (Telugu)").strip(),
                language=(req.language or "en").strip(),
                script_style=(req.script_style or "native").strip(),
                spoiler_policy=(req.spoiler_policy or "part1").strip(),
                use_external_story=bool(req.use_external_story),
                enable_vlm=bool(req.enable_vlm),
                max_shots=max(6, min(120, int(req.max_shots or 48))),
                rerun_from=(req.rerun_from or None),
                progress_cb=_prog,
            )
            job["movie_id"] = (ws.get("movie") or {}).get("movie_id")
            job["workspace"] = ws
            job["progress_pct"] = 100
            job["status"] = "completed"
            job["current_step"] = f"Ready ({len(ws.get('events_playback') or [])} events, {len(ws.get('characters') or [])} characters)"
        except Exception as exc:
            job["status"] = "failed"
            job["progress_pct"] = 100
            job["error"] = str(exc)
            job["current_step"] = f"Analysis failed: {str(exc)[:140]}"

    asyncio.create_task(_run_intel_job())
    return {"status": "queued", "job_id": job_id}


@app.get("/api/studio/intelligence/{movie_id}/workspace")
async def api_intel_get_workspace(movie_id: str, request: Request):
    _require_studio_access(request)
    from video_editor.movie_intelligence import MovieMemoryStore
    store = MovieMemoryStore()
    try:
        ws = store.export_workspace(movie_id)
        if not ws.get("movie"):
            raise HTTPException(status_code=404, detail="Movie Intelligence project not found.")
        return ws
    finally:
        store.close()


@app.post("/api/studio/intelligence/{movie_id}/narration/{segment_id}/review")
async def api_intel_review_narration(movie_id: str, segment_id: str, req: MovieIntelligenceReviewRequest, request: Request):
    _require_studio_access(request)
    from video_editor.movie_intelligence import MovieMemoryStore
    if req.status not in ("approved", "rejected", "human_edited", "pending_review"):
        raise HTTPException(status_code=400, detail="Invalid review status.")
    store = MovieMemoryStore()
    try:
        updated = store.update_narration_review(movie_id, segment_id, req.status, req.edited_text)
        if not updated:
            raise HTTPException(status_code=404, detail="Narration segment not found.")
        return {"status": "ok", "segment": updated}
    finally:
        store.close()


@app.get("/api/studio/intelligence/{movie_id}/frame/{shot_id}")
async def api_intel_get_frame(movie_id: str, shot_id: str, request: Request):
    _require_studio_access(request)
    from fastapi.responses import FileResponse
    from video_editor.movie_intelligence import MovieMemoryStore
    store = MovieMemoryStore()
    try:
        shots = store.get_shots(movie_id)
        match = next((s for s in shots if s["shot_id"] == shot_id), None)
        kfp = (match or {}).get("keyframe_path") or ""
        if not kfp or not os.path.isfile(kfp):
            raise HTTPException(status_code=404, detail="Keyframe not found.")
        return FileResponse(kfp, media_type="image/jpeg")
    finally:
        store.close()


@app.get("/api/studio/intelligence/benchmark")
async def api_intel_run_benchmark(request: Request):
    _require_studio_access(request)
    from video_editor.movie_intelligence import run_three_movie_benchmark
    return await asyncio.to_thread(run_three_movie_benchmark, True)


@app.post("/api/studio/dubbing/upload-take")
async def api_dubbing_upload_take(
    request: Request,
    file: UploadFile = File(...),
    session_id: str = Form("default"),
    take_idx: int = Form(1),
):
    _require_studio_access(request)
    safe_sess = re.sub(r"[^A-Za-z0-9_-]+", "", session_id or "default") or "default"
    sess_dir = os.path.join(TEMP_DIR, "dubbing_sessions", safe_sess)
    os.makedirs(sess_dir, exist_ok=True)
    ext = os.path.splitext(file.filename or "take.webm")[1] or ".webm"
    out_fn = f"take_{int(take_idx):03d}_{uuid.uuid4().hex[:6]}{ext}"
    raw_path = os.path.join(sess_dir, out_fn)
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Empty audio recording take.")
    with open(raw_path, "wb") as fp:
        fp.write(content)
    return {"status": "success", "take_file": out_fn, "bytes": len(content), "session_id": safe_sess}


@app.post("/api/studio/dubbing/merge")
async def api_dubbing_merge(req: DubbingMergeRequest, request: Request):
    _require_studio_access(request)
    from video_editor.runtime_paths import run_ffmpeg, probe_duration

    safe_sess = re.sub(r"[^A-Za-z0-9_-]+", "", req.session_id or "default") or "default"
    sess_dir = os.path.join(TEMP_DIR, "dubbing_sessions", safe_sess)
    if not os.path.isdir(sess_dir):
        raise HTTPException(status_code=404, detail="No recorded dubbing takes found for this session.")

    takes = [t for t in (req.takes or sorted(os.listdir(sess_dir))) if os.path.isfile(os.path.join(sess_dir, t))]
    if not takes:
        raise HTTPException(status_code=400, detail="Record at least one dubbing take before merging.")

    norm_wavs: List[str] = []
    for idx, tname in enumerate(takes):
        src_p = os.path.join(sess_dir, tname)
        wav_p = os.path.join(sess_dir, f"norm_{idx:03d}.wav")
        res = await asyncio.to_thread(
            run_ffmpeg,
            [
                "ffmpeg", "-y", "-i", src_p,
                "-vn", "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08",
                "-ar", "44100", "-ac", "2", wav_p,
            ],
            capture_output=True, text=True, check=False,
        )
        if res.returncode != 0 or not os.path.exists(wav_p):
            await asyncio.to_thread(
                run_ffmpeg,
                ["ffmpeg", "-y", "-i", src_p, "-vn", "-ar", "44100", "-ac", "2", wav_p],
                capture_output=True, text=True, check=True,
            )
        norm_wavs.append(wav_p)

    concat_txt = os.path.join(sess_dir, "dub_concat.txt")
    with open(concat_txt, "w", encoding="utf-8") as fp:
        for wp in norm_wavs:
            fp.write(f"file '{os.path.abspath(wp)}'\n")

    merged_name = f"dubbing_{safe_sess}_{int(time.time())}.wav"
    merged_path = os.path.join(TEMP_DIR, merged_name)
    await asyncio.to_thread(
        run_ffmpeg,
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
            "-af", "dynaudnorm=f=150:g=11", "-ar", "44100", "-ac", "2", merged_path,
        ],
        capture_output=True, text=True, check=True,
    )
    dur = float(await asyncio.to_thread(probe_duration, merged_path, 0.0) or 0.0)
    return {
        "status": "success",
        "clip_name": merged_name,
        "duration": round(dur, 2),
        "audio_url": f"/media/{merged_name}",
        "takes_merged": len(norm_wavs),
    }


@app.post("/api/studio/preview-trailer-shots")
async def api_preview_trailer_shots(req: PreviewTrailerShotsRequest):
    from video_editor.movie_review_director import acquire_movie_footage, index_trailer_shots
    local_p = _resolve_studio_clip_path(req.local_trailer_file) if req.local_trailer_file else None
    try:
        tr_info = await asyncio.to_thread(
            acquire_movie_footage,
            req.movie_name or "",
            req.industry or "",
            req.release_year or "",
            req.trailer_url or None,
            local_p,
        )
        thumbs_dir = os.path.join(TEMP_DIR, "thumbs")
        shots = await asyncio.to_thread(index_trailer_shots, tr_info["path"], 12, thumbs_dir)
        for s in shots:
            if s.get("thumb"):
                s["thumb_url"] = f"/media/thumb/{s['thumb']}"
        return {
            "status": "success",
            "trailer_title": tr_info.get("title", ""),
            "match_note": tr_info.get("match_note", ""),
            "duration": tr_info.get("duration", 0.0),
            "shots": shots,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/studio/preview-template")
async def api_preview_template(req: PreviewTemplateRequest, request: Request):
    _require_studio_access(request)
    from .template_studio import resolve_aspect_dimensions
    from video_editor.background_remover import render_cutout_preview_png
    import glob as _glob

    # Prune stale temp_preview_tpl_* images so disk never grows unbounded
    try:
        old_prevs = sorted(_glob.glob(os.path.join(TEMP_DIR, "temp_preview_tpl_*.png")), key=os.path.getmtime)
        for op in old_prevs[:-4]:
            os.remove(op)
    except Exception:
        pass

    tw, th = resolve_aspect_dimensions(req.aspect_ratio)
    ts = int(time.time() * 1000)
    out_png = f"temp_preview_tpl_{ts}.png"
    out_png_path = os.path.join(TEMP_DIR, out_png)

    fg_p = _resolve_studio_clip_path(req.foreground_clip) if req.foreground_clip else None
    if not fg_p and req.review_url and req.review_url.strip():
        # Only use an already-cached local download; NEVER trigger full video downloads on preview!
        fg_p = _find_existing_cached_review_url(req.review_url, req.review_start_sec, req.review_duration_sec)
    bg_p = _resolve_studio_clip_path(req.background_clip) if req.background_clip else None

    if fg_p and os.path.exists(fg_p):
        if (req.bg_removal_mode or "none") == "none":
            def _extract_clean_preview_sync(src_v: str, dst_png: str) -> None:
                import cv2 as _cv2
                from video_editor.runtime_paths import is_ad_or_bumper_frame as _is_ad_fr
                seek_t = 2.0
                try:
                    cap_p = _cv2.VideoCapture(src_v)
                    if cap_p.isOpened():
                        fps_p = float(cap_p.get(_cv2.CAP_PROP_FPS) or 24.0)
                        cnt_p = float(cap_p.get(_cv2.CAP_PROP_FRAME_COUNT) or 0.0)
                        dur_p = (cnt_p / fps_p) if (fps_p > 0 and cnt_p > 0) else 0.0
                        cands = [2.0, 8.0, 15.0, 25.0, 40.0, 60.0, 90.0, 140.0]
                        if dur_p > 3.0:
                            cands = [t for t in cands if t < dur_p * 0.85] or [min(2.0, dur_p * 0.35)]
                        for t_c in cands:
                            cap_p.set(_cv2.CAP_PROP_POS_MSEC, t_c * 1000.0)
                            ok_f, fr_f = cap_p.read()
                            if ok_f and fr_f is not None and not _is_ad_fr(fr_f):
                                seek_t = t_c
                                break
                    cap_p.release()
                except Exception:
                    seek_t = 2.0
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", f"{seek_t:.2f}", "-i", src_v,
                        "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}",
                        "-frames:v", "1", dst_png,
                    ],
                    check=False,
                )

            await asyncio.to_thread(_extract_clean_preview_sync, fg_p, out_png_path)
        if not os.path.exists(out_png_path):
            await asyncio.to_thread(
                render_cutout_preview_png,
                fg_p,
                bg_p,
                out_png_path,
                req.bg_removal_mode or "face_cutout",
                req.chroma_color or "auto",
                float(req.chroma_similarity or 0.28),
                tw,
                th,
                "bottom_center",
            )
        return {
            "status": "success",
            "image_url": f"/media/{out_png}" if os.path.exists(out_png_path) else "",
            "has_frame": os.path.exists(out_png_path),
        }

    return {"status": "success", "image_url": "", "has_frame": False}

@app.post("/api/dispatch")
async def dispatch_task(req: MultiPlatformDispatchRequest):
    task_id = f"task_{uuid.uuid4().hex[:8]}"
    devices = registry.list_all_devices()
    online_dev_ids = [d["device_id"] for d in devices]
    online_count = len(online_dev_ids)

    # Target resolution: dispatch to target device or all devices in fleet.
    # Platform prerequisites (app installed, logged in) are validated dynamically at runtime on the device;
    # if an app is missing, the phone prompts the volunteer with a 1-click action and holds the task in queue.
    if req.target != "all":
        online_dev_ids = [d["device_id"] for d in devices if d["device_id"] == req.target]
        online_count = len(online_dev_ids)

    # 1. Generate AI variations if requested
    ai_variations = []
    if req.use_ai_variations:
        needed = max(online_count, 5)
        try:
            ai_variations = llm_director.generate_fleet_captions(
                topic=req.text or "street art mural transformation",
                platform=req.platform,
                count=needed
            )
        except Exception as e:
            logger.warning(f"AI caption generation failed: {e}")

    media_url = f"/media/{req.media_file}" if req.media_file else None

    target_label = "all devices" if req.target == "all" else req.target
    await add_fleet_activity_log(
        device_id=req.target,
        model=target_label,
        level="INFO",
        message=f"Dispatching [{req.platform.upper()} -> {req.action}] to {target_label} (Task {task_id})...",
        task_id=task_id
    )

    recipient_name = req.recipient_name or ""
    recipient_username = req.recipient_username or ""
    if req.recipient and not recipient_name:
        db = load_fleet_contacts()
        clean_target = req.recipient.replace("+", "").replace("-", "").replace(" ", "").strip()
        for c in db.get("contacts", []):
            cp = c.get("phone", "").replace("+", "").replace("-", "").replace(" ", "").strip()
            if cp and (cp == clean_target or cp.endswith(clean_target) or clean_target.endswith(cp)):
                cname = c.get("name", "").strip()
                if cname and not re.match(r"^[0-9+()\-\s]+$", cname):
                    recipient_name = cname.split()[0]
                    break
    if req.platform in ("instagram", "twitter") and req.recipient:
        recipient_username = req.recipient.replace("@", "").strip()

    # 2. Distributed Sequential WhatsApp Mode across Fleet
    if req.action == "whatsapp_sequence" and req.distribution_mode == "distributed" and req.target == "all":
        contacts_db = load_fleet_contacts()
        all_contacts = contacts_db.get("contacts", [])
        if not online_dev_ids:
            raise HTTPException(status_code=400, detail="No devices currently online in fleet")

        num_devices = len(online_dev_ids)
        chunk_size = max(1, len(all_contacts) // num_devices) if all_contacts else 0
        dispatched_results = {}

        for idx, dev_id in enumerate(online_dev_ids):
            dev_contacts = all_contacts[idx * chunk_size : (idx + 1) * chunk_size] if all_contacts else []
            if idx == num_devices - 1 and all_contacts:
                dev_contacts = all_contacts[idx * chunk_size :]

            dev_text = req.text
            dev_tags = req.hashtags or []
            if ai_variations and idx < len(ai_variations):
                dev_text = ai_variations[idx].get("caption", req.text)
                dev_tags = ai_variations[idx].get("hashtags", dev_tags)

            dev_payload = {
                "type": "execute_task",
                "task_id": f"{task_id}_{dev_id[:4]}",
                "platform": req.platform,
                "action": req.action,
                "text": dev_text,
                "hashtags": dev_tags,
                "media_url": media_url,
                "contacts": dev_contacts,
                "sequence_count": req.sequence_count or len(dev_contacts) or 5,
                "delay_sec": req.delay_sec or 8,
                "recipient": req.recipient,
                "recipient_name": recipient_name,
                "recipient_username": recipient_username,
                "custom_params": req.custom_params or {}
            }
            ok = await registry.dispatch_task_to_device(dev_id, dev_payload)
            dispatched_results[dev_id] = ok

        return {
            "task_id": task_id,
            "mode": "distributed_sequence",
            "dispatched_count": len(dispatched_results),
            "targets": dispatched_results
        }

    # 3. Broadcast with unique AI variation per phone
    if req.target == "all" and req.use_ai_variations and ai_variations:
        dispatched_results = {}
        for idx, dev_id in enumerate(online_dev_ids):
            v = ai_variations[idx % len(ai_variations)]
            dev_payload = {
                "type": "execute_task",
                "task_id": f"{task_id}_{dev_id[:4]}",
                "platform": req.platform,
                "action": req.action,
                "text": v.get("caption", req.text),
                "hashtags": v.get("hashtags", req.hashtags or []),
                "media_url": media_url,
                "recipient": req.recipient,
                "recipient_name": recipient_name,
                "recipient_username": recipient_username,
                "contacts": req.contacts or [],
                "sequence_count": req.sequence_count or 5,
                "delay_sec": req.delay_sec or 8,
                "custom_params": req.custom_params or {}
            }
            ok = await registry.dispatch_task_to_device(dev_id, dev_payload)
            dispatched_results[dev_id] = ok
        return {"task_id": task_id, "dispatched_count": len(dispatched_results), "targets": dispatched_results}

    # 4. Standard broadcast or single-device dispatch
    payload = {
        "type": "execute_task",
        "task_id": task_id,
        "platform": req.platform,
        "action": req.action,
        "text": req.text,
        "hashtags": req.hashtags or [],
        "media_url": media_url,
        "recipient": req.recipient,
        "recipient_name": recipient_name,
        "recipient_username": recipient_username,
        "contacts": req.contacts or [],
        "sequence_count": req.sequence_count or 5,
        "delay_sec": req.delay_sec or 8,
        "custom_params": req.custom_params or {}
    }

    if req.target == "all":
        results = await registry.broadcast_task(payload)
        return {"task_id": task_id, "dispatched_count": len(results), "targets": results}
    elif req.target.startswith("tag:"):
        tag = req.target.split(":", 1)[1]
        results = await registry.broadcast_task(payload, tag=tag)
        return {"task_id": task_id, "dispatched_count": len(results), "targets": results}
    else:
        ok = await registry.dispatch_task_to_device(req.target, payload)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Device '{req.target}' not connected or send failed")
        return {"task_id": task_id, "device_id": req.target, "dispatched": True}

# ==========================================
# FLEET POSTING AUTOMATION QUEUE
# ==========================================
FLEET_QUEUE_FILE = os.path.join(DATA_DIR, "fleet_posting_queue.json")

def load_fleet_queue() -> List[Dict[str, Any]]:
    if not os.path.exists(FLEET_QUEUE_FILE):
        return []
    try:
        with open(FLEET_QUEUE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_fleet_queue(queue: List[Dict[str, Any]]):
    os.makedirs(os.path.dirname(FLEET_QUEUE_FILE), exist_ok=True)
    with open(FLEET_QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump(queue, f, indent=2)

class QueueAddItemRequest(BaseModel):
    video_file: str
    platform: Optional[str] = "whatsapp"
    action: Optional[str] = "whatsapp_status"
    caption: Optional[str] = ""
    hashtags: Optional[List[str]] = []
    recipient: Optional[str] = ""
    target: Optional[str] = "all"

@app.get("/api/fleet/queue")
async def get_fleet_queue():
    q = load_fleet_queue()
    pending = [item for item in q if item.get("status") == "queued"]
    return {
        "status": "success",
        "queue": q,
        "total": len(q),
        "pending": len(pending)
    }

@app.post("/api/fleet/queue/add")
async def add_item_to_fleet_queue(req: QueueAddItemRequest):
    q = load_fleet_queue()
    item_id = f"q_{uuid.uuid4().hex[:8]}"
    item = {
        "id": item_id,
        "video_file": req.video_file,
        "video_url": f"/media/{req.video_file}",
        "platform": req.platform or "whatsapp",
        "action": req.action or "whatsapp_status",
        "caption": req.caption or "",
        "hashtags": req.hashtags or [],
        "recipient": req.recipient or "",
        "target": req.target or "all",
        "status": "queued",
        "created_at": datetime.now().strftime("%H:%M:%S"),
        "dispatched_at": None,
        "completed_at": None,
        "error": None
    }
    q.append(item)
    save_fleet_queue(q)
    return {"status": "success", "item": item, "total": len(q)}

@app.delete("/api/fleet/queue/{item_id}")
async def remove_item_from_fleet_queue(item_id: str):
    q = load_fleet_queue()
    q = [x for x in q if x.get("id") != item_id]
    save_fleet_queue(q)
    return {"status": "success", "removed_id": item_id}

@app.post("/api/fleet/queue/clear")
async def clear_fleet_queue():
    save_fleet_queue([])
    return {"status": "success", "message": "Queue cleared"}

@app.post("/api/fleet/queue/dispatch-next")
async def dispatch_next_queued_item():
    q = load_fleet_queue()
    target_item = None
    target_idx = -1
    for idx, item in enumerate(q):
        if item.get("status") == "queued":
            target_item = item
            target_idx = idx
            break

    if not target_item:
        return {"status": "empty", "message": "No pending items in queue"}

    disp_req = MultiPlatformDispatchRequest(
        platform=target_item.get("platform", "whatsapp"),
        action=target_item.get("action", "whatsapp_status"),
        target=target_item.get("target", "all"),
        media_file=target_item.get("video_file", ""),
        text=target_item.get("caption", ""),
        hashtags=target_item.get("hashtags", []),
        recipient=target_item.get("recipient", "")
    )
    try:
        res = await dispatch_task(disp_req)
        target_item["status"] = "dispatched"
        target_item["task_id"] = res.get("task_id")
        target_item["dispatched_at"] = datetime.now().strftime("%H:%M:%S")
        q[target_idx] = target_item
        save_fleet_queue(q)
        return {"status": "success", "dispatched": target_item, "result": res}
    except Exception as e:
        target_item["status"] = "failed"
        target_item["error"] = str(e)
        q[target_idx] = target_item
        save_fleet_queue(q)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/fleet/queue/run-all")
async def auto_run_entire_queue():
    q = load_fleet_queue()
    pending = [item for item in q if item.get("status") == "queued"]
    if not pending:
        return {"status": "empty", "message": "No queued items to dispatch"}

    async def _runner():
        for item in pending:
            disp_req = MultiPlatformDispatchRequest(
                platform=item.get("platform", "whatsapp"),
                action=item.get("action", "whatsapp_status"),
                target=item.get("target", "all"),
                media_file=item.get("video_file", ""),
                text=item.get("caption", ""),
                hashtags=item.get("hashtags", []),
                recipient=item.get("recipient", "")
            )
            try:
                res = await dispatch_task(disp_req)
                item["status"] = "dispatched"
                item["task_id"] = res.get("task_id")
                item["dispatched_at"] = datetime.now().strftime("%H:%M:%S")
            except Exception as ex:
                item["status"] = "failed"
                item["error"] = str(ex)
            # Safe interval between video posts so phones download and finish auto-touches
            await asyncio.sleep(12)
        # Update queue
        curr_q = load_fleet_queue()
        for idx, it in enumerate(curr_q):
            for done in pending:
                if it.get("id") == done.get("id"):
                    curr_q[idx] = done
        save_fleet_queue(curr_q)

    asyncio.create_task(_runner())
    return {"status": "started", "dispatched_total": len(pending), "message": f"Processing {len(pending)} queued video dispatches in background."}

# ==========================================
# VOLUNTEER INFLUENCER CONTENT CREATOR ENGINE
# ==========================================

VOLUNTEER_JOBS: Dict[str, Dict[str, Any]] = {}


async def _run_volunteer_transform_job(
    job_id: str,
    raw_path: str,
    raw_filename: str,
    device_id: str,
    creator_notes: str,
    style: str,
    platforms: str,
):
    temp_cleanup: List[str] = [raw_path]
    try:
        VOLUNTEER_JOBS[job_id].update({
            "status": "processing",
            "progress": 15,
            "stage": "AI Director analyzing framing & spoken beats..."
        })

        clean_notes = creator_notes.strip()
        is_slum_art = ("slum" in clean_notes.lower()) or not clean_notes
        info = get_media_info(raw_path)
        clip_dur = float(info.get("duration") or 15.0)
        target_dur = min(55.0, max(12.0, clip_dur * 0.85 if clip_dur > 25.0 else clip_dur))

        plan = await asyncio.to_thread(
            llm_director.plan_auto_edit,
            [{"filename": raw_filename, "media_type": "video", "duration": clip_dur, "source_duration": clip_dur}],
            target_dur,
            "balanced",
            None,
            None,
            "Inspirational Documentary Story" if is_slum_art else "Hype & Energetic",
            clean_notes or None,
            "auto_match",
        )

        edited_clips = plan.get("edited_clips") or [{"filename": raw_filename, "media_type": "video", "duration": clip_dur, "reframe_mode": "smart_auto"}]
        clips_to_stitch: List[str] = []
        clip_cfgs: List[Dict[str, Any]] = []

        VOLUNTEER_JOBS[job_id].update({
            "progress": 35,
            "stage": "Tracking subjects (CineCut Vision) & reframing to 9:16..."
        })

        for idx, c in enumerate(edited_clips):
            st = float(c.get("start_trim") or 0.0)
            et = c.get("end_trim")
            if st > 0.05 or (et is not None and float(et) > st):
                trimmed = os.path.join(TEMP_DIR, f"trim_vol_{idx}_{int(time.time())}_{raw_filename}")
                t_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(st)]
                if et is not None and float(et) > st:
                    t_cmd.extend(["-to", str(et)])
                t_cmd.extend(["-i", raw_path, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", trimmed])
                r = await asyncio.to_thread(subprocess.run, t_cmd)
                if r.returncode == 0 and os.path.exists(trimmed):
                    clips_to_stitch.append(trimmed)
                    temp_cleanup.append(trimmed)
                else:
                    clips_to_stitch.append(raw_path)
            else:
                clips_to_stitch.append(raw_path)
            clip_cfgs.append({
                "reframe_mode": c.get("reframe_mode", "smart_auto"),
                "zoom_level": c.get("zoom_level", 1.0),
                "target_x": c.get("target_x"),
                "transition_out": c.get("transition_out"),
            })

        title_cfg = plan.get("title_card")
        credits_cfg = plan.get("end_credits")
        intro_dur = 0.0
        if title_cfg:
            from video_editor.title_credits_renderer import render_title_card_mp4
            tc_dur = float(title_cfg.get("duration", 2.4) or 2.4)
            tc_path = os.path.join(TEMP_DIR, f"title_vol_{job_id}.mp4")
            await asyncio.to_thread(render_title_card_mp4, title_cfg, tc_path, tc_dur, 30)
            clips_to_stitch.insert(0, tc_path)
            clip_cfgs.insert(0, {
                "reframe_mode": "center_crop",
                "zoom_level": 1.0,
                "target_x": 0.5,
                "transition_out": {"type": "fade", "duration": 0.35, "sfx": "whoosh_fast"},
            })
            temp_cleanup.append(tc_path)
            intro_dur = tc_dur

        if credits_cfg:
            from video_editor.title_credits_renderer import render_end_credits_mp4
            ec_dur = float(credits_cfg.get("duration", 3.0) or 3.0)
            ec_path = os.path.join(TEMP_DIR, f"credits_vol_{job_id}.mp4")
            await asyncio.to_thread(render_end_credits_mp4, credits_cfg, ec_path, ec_dur, 30)
            if clip_cfgs:
                clip_cfgs[-1]["transition_out"] = {"type": "fade", "duration": 0.40, "sfx": "none"}
            clips_to_stitch.append(ec_path)
            clip_cfgs.append({"reframe_mode": "center_crop", "zoom_level": 1.0, "target_x": 0.5, "transition_out": {"type": "cut", "duration": 0.0}})
            temp_cleanup.append(ec_path)

        composer = MultiClipComposer(temp_dir=TEMP_DIR)
        stitched_path = os.path.join(TEMP_DIR, f"vol_stitch_{job_id}.mp4")
        video_to_process = await asyncio.to_thread(composer.stitch_clips, clips_to_stitch, stitched_path, clip_cfgs)
        temp_cleanup.append(stitched_path)

        VOLUNTEER_JOBS[job_id].update({
            "progress": 62,
            "stage": "Separating audio stems, mixing music & generating captions..."
        })

        chosen_music = plan.get("music_track") or "keep_original"
        if chosen_music in ("keep_original", "auto_smart", "none"):
            music_path = chosen_music if chosen_music != "none" else None
        else:
            cand_m = os.path.join(MUSIC_DIR, chosen_music)
            music_path = cand_m if os.path.exists(cand_m) else "keep_original"

        wm_name = plan.get("recommended_watermark")
        if not wm_name or wm_name == "none":
            wm_name = "slum_art_website_pill.png"
        wm_path = os.path.join(WATERMARK_DIR, wm_name)
        if not os.path.exists(wm_path):
            wm_path = os.path.join(WATERMARK_DIR, "slum_art_badge.png")
        if not os.path.exists(wm_path):
            wm_path = None

        from main import load_config
        config = load_config()
        editor = VideoEditorPipeline(config, style_name=style or "viral_hyper")

        result = await asyncio.to_thread(
            editor.process_video,
            input_video_path=video_to_process,
            music_track=music_path,
            watermark_path=wm_path,
            enable_blur_in=False,
            enable_fades=True,
            caption_preset=plan.get("recommended_caption_preset") or "slumart",
            caption_font="Impact",
            caption_position="smart",
            caption_custom_lines=plan.get("caption_lines"),
            skip_jump_cuts=len(clips_to_stitch) > 1,
            detect_existing_music=False,
            enable_watermark=(wm_path is not None),
            watermark_position="top_right",
            watermark_width=300,
            watermark_motion="fade_in",
            sfx_cues=plan.get("sfx_cues"),
            intro_splash_duration=intro_dur,
            separate_dialogue_music=True,
            caption_mode=plan.get("recommended_caption_mode") or "speech_only",
        )

        output_name = os.path.basename(result["video_path"])
        hook_text = result.get("hook_text") or plan.get("hook_text", "")
        hashtags = result.get("hashtags") or plan.get("hashtags", ["#SlumArt", "#StreetArt", "#ViralShorts"])
        caption_body = clean_notes if clean_notes else (result.get("caption") or "Story brought to life with AI Studio.")
        full_caption = f"{hook_text}\n\n{caption_body}\n\n{' '.join(hashtags)}" if hook_text else f"{caption_body}\n\n{' '.join(hashtags)}"

        platform_list = [p.strip().lower() for p in platforms.split(",") if p.strip()]
        if not platform_list:
            platform_list = ["instagram", "whatsapp", "youtube"]

        action_mapping = {
            "instagram": "instagram_reel",
            "whatsapp": "whatsapp_status",
            "youtube": "youtube_short",
            "twitter": "twitter_post",
            "x": "twitter_post",
            "tiktok": "tiktok_post",
            "linkedin": "linkedin_post"
        }

        q = load_fleet_queue()
        queued_items = []
        for p in platform_list:
            act = action_mapping.get(p, f"{p}_post")
            item = {
                "id": f"q_vol_{uuid.uuid4().hex[:8]}",
                "video_file": output_name,
                "video_url": f"/media/{output_name}",
                "platform": p,
                "action": act,
                "caption": full_caption,
                "hashtags": hashtags,
                "recipient": "",
                "target": device_id if device_id else "all",
                "status": "queued",
                "creator": device_id,
                "notes": clean_notes,
                "created_at": datetime.now().strftime("%H:%M:%S"),
                "dispatched_at": None,
                "completed_at": None,
                "error": None
            }
            q.append(item)
            queued_items.append(item)
        save_fleet_queue(q)

        if device_id:
            await registry.send_to_device(device_id, {
                "type": "volunteer_video_ready",
                "video_url": f"/media/{output_name}",
                "caption": full_caption,
                "platforms": platform_list,
                "message": f"AI Video Edit Complete! Queued across {len(platform_list)} platforms."
            })

        try:
            first_p = platform_list[0]
            disp_req = MultiPlatformDispatchRequest(
                platform=first_p,
                action=action_mapping.get(first_p, f"{first_p}_post"),
                target=device_id if device_id else "all",
                media_file=output_name,
                text=full_caption,
                hashtags=hashtags
            )
            await dispatch_task(disp_req)
        except Exception as e:
            logger.warning(f"Auto-dispatch of first volunteer post deferred to queue runner: {e}")

        payload = {
            "status": "success",
            "mode": "ai_edit_dispatch",
            "output_video": output_name,
            "video_url": f"/media/{output_name}",
            "download_url": f"/api/editor/download/{output_name}",
            "hook_text": hook_text,
            "caption": full_caption,
            "hashtags": hashtags,
            "queued_count": len(queued_items),
            "platforms": platform_list,
            "progress": 100,
            "stage": "AI Edit Complete & Dispatched",
            "message": f"Transformed into 9:16 short and queued across {len(platform_list)} platform(s)."
        }
        VOLUNTEER_JOBS[job_id].update(payload)
        return payload

    except Exception as ex:
        logger.error(f"Error in volunteer job {job_id}: {ex}", exc_info=True)
        VOLUNTEER_JOBS[job_id].update({
            "status": "error",
            "progress": 0,
            "stage": "Processing failed",
            "error": str(ex),
        })
        return {"status": "error", "detail": str(ex)}
    finally:
        for fn in os.listdir(TEMP_DIR):
            if fn.endswith("_subs.ass") and job_id in fn:
                temp_cleanup.append(os.path.join(TEMP_DIR, fn))
        for p in temp_cleanup:
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass


@app.post("/api/volunteer/upload-and-transform")
async def volunteer_upload_and_transform(
    file: UploadFile = File(...),
    device_id: str = Form(""),
    creator_notes: str = Form(""),
    style: str = Form("viral_slum_art"),
    platforms: str = Form("instagram,whatsapp,youtube,twitter,tiktok,linkedin"),
    mode: str = Form("ai_edit_dispatch"),
    async_job: bool = Form(True),
):
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="No video file provided.")

        orig_ext = os.path.splitext(file.filename)[1].lower() or ".mp4"
        safe_ts = int(time.time())
        short_hex = uuid.uuid4().hex[:6]
        raw_filename = f"phone_{safe_ts}_{short_hex}{orig_ext}"
        dest_dir = TEMP_DIR if mode == "studio_only" else TEMP_DIR
        raw_path = os.path.join(dest_dir, raw_filename)

        total_bytes = 0
        with open(raw_path, "wb") as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                total_bytes += len(chunk)

        logger.info(f"Received phone video: {raw_filename} ({total_bytes} bytes, mode={mode}) from {device_id}")

        if mode == "studio_only":
            folders_data = load_folders_data()
            if "Phone Uploads" not in folders_data.get("folders", []):
                folders_data.setdefault("folders", []).append("Phone Uploads")
            folders_data.setdefault("file_folders", {})[raw_filename] = "Phone Uploads"
            save_folders_data(folders_data)
            info = get_media_info(raw_path)
            return {
                "status": "success",
                "mode": "studio_only",
                "filename": raw_filename,
                "video_url": f"/media/{raw_filename}",
                "duration": info.get("duration", 0.0),
                "size_mb": round(total_bytes / (1024.0 * 1024.0), 2),
                "message": f"Sent {raw_filename} directly to Laptop Studio Media Bin (Phone Uploads).",
            }

        job_id = f"vjob_{safe_ts}_{short_hex}"
        VOLUNTEER_JOBS[job_id] = {
            "job_id": job_id,
            "status": "processing",
            "progress": 10,
            "stage": "Upload received. Starting AI Director...",
            "created_at": time.time(),
        }

        if async_job:
            asyncio.create_task(_run_volunteer_transform_job(
                job_id, raw_path, raw_filename, device_id, creator_notes, style, platforms
            ))
            return {
                "status": "processing",
                "job_id": job_id,
                "message": "Video received on laptop! Polling live AI progress...",
            }

        res = await _run_volunteer_transform_job(
            job_id, raw_path, raw_filename, device_id, creator_notes, style, platforms
        )
        if res.get("status") != "success":
            raise HTTPException(status_code=500, detail=res.get("detail", "Transformation failed"))
        return res
    except HTTPException:
        raise
    except Exception as ex:
        logger.error(f"Error in volunteer_upload_and_transform: {ex}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(ex))


@app.get("/api/volunteer/job/{job_id}")
async def get_volunteer_job_status(job_id: str):
    job = VOLUNTEER_JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Upload job not found")
    return job

@app.get("/api/volunteer/creations")
async def get_volunteer_creations(device_id: Optional[str] = None):
    q = load_fleet_queue()
    if device_id:
        creations = [item for item in q if item.get("creator") == device_id or item.get("target") == device_id]
    else:
        creations = [item for item in q if item.get("creator")]
    return {"status": "success", "creations": creations}

# ==========================================
# ENTERPRISE iMOVIE-GRADE DASHBOARD (ZERO EMOJIS)
# ==========================================

@app.get("/legacy-hub", response_class=HTMLResponse)
@app.head("/legacy-hub", response_class=HTMLResponse)
async def web_dashboard():
    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <title>Slum Art Automation Control Center</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <link rel="preconnect" href="https://fonts.googleapis.com">
        <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
        <link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Montserrat:wght@800;900&family=Inter:wght@700;900&display=swap" rel="stylesheet">
        <style>
            :root {
                --bg: #09090b;
                --panel: #121215;
                --panel-sub: #18181b;
                --border: #27272a;
                --border-focus: #3f3f46;
                --text: #f4f4f5;
                --text-muted: #71717a;
                --accent: #e4e4e7;
                --brand: #2563eb;
                --cyan: #38bdf8;
                --purple: #c084fc;
                --green: #10b981;
                --red: #f43f5e;
            }
            * { box-sizing: border-box; margin: 0; padding: 0; }
            body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", sans-serif; background: var(--bg); color: var(--text); padding: 20px 24px; min-height: 100vh; line-height: 1.5; font-size: 13px; }

            /* Header */
            header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 16px; margin-bottom: 20px; }
            .brand-title { font-size: 15px; font-weight: 700; letter-spacing: 0.5px; text-transform: uppercase; color: var(--text); }
            .brand-sub { font-size: 12px; color: var(--text-muted); margin-top: 2px; }

            .nav-tabs { display: flex; gap: 6px; background: var(--panel-sub); padding: 4px; border-radius: 8px; border: 1px solid var(--border); }
            .nav-tab { padding: 6px 16px; border-radius: 6px; font-size: 12px; font-weight: 600; cursor: pointer; border: none; background: transparent; color: var(--text-muted); transition: all 0.15s; }
            .nav-tab.active { background: #27272a; color: var(--text); }

            /* Session bar */
            .session-bar { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 10px 16px; margin-bottom: 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
            .session-meta { display: flex; gap: 20px; align-items: center; }
            .status-pill { font-size: 11px; font-weight: 600; letter-spacing: 0.3px; display: inline-flex; align-items: center; gap: 6px; }
            .dot { width: 7px; height: 7px; border-radius: 50%; }
            .dot-green { background: var(--green); }
            .dot-red { background: var(--red); }

            /* Studio Grid */
            .grid-studio-top { display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 20px; margin-bottom: 16px; }
            .grid-farm { display: grid; grid-template-columns: 1.1fr 0.9fr; gap: 24px; }
            @media (max-width: 1100px) { .grid-studio-top, .grid-farm { grid-template-columns: 1fr; } }

            .panel { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 18px; position: relative; }
            .panel-header { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 14px; color: var(--accent); padding-bottom: 8px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }

            /* Subtabs inside Media Bin */
            .subtabs {
                display: flex;
                gap: 6px;
                margin-bottom: 14px;
                border-bottom: 1px solid var(--border);
                padding-bottom: 10px;
                flex-wrap: wrap;
            }
            .subtab-btn {
                padding: 6px 13px;
                font-size: 11px;
                font-weight: 600;
                background: #141418;
                border: 1px solid #27272a;
                color: #a1a1aa;
                cursor: pointer;
                border-radius: 6px;
                transition: all 0.15s cubic-bezier(0.16, 1, 0.3, 1);
                user-select: none;
            }
            .subtab-btn:hover {
                background: #1c1c22;
                border-color: #3f3f46;
                color: #f4f4f5;
            }
            .subtab-btn.active {
                background: #27272a;
                color: #ffffff;
                border-color: #52525b;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.2);
            }
            .subtab-btn:active {
                transform: scale(0.98);
            }

            /* Native Drag & Drop Zone */
            .drop-zone { border: 2px dashed #3f3f46; border-radius: 8px; padding: 14px; text-align: center; background: #0c0c0e; cursor: pointer; transition: all 0.2s; margin-bottom: 12px; }
            .drop-zone.dragover { border-color: var(--cyan); background: #081d2e; }
            .drop-zone-title { font-weight: 600; font-size: 12px; color: var(--text); margin-bottom: 2px; }
            .drop-zone-sub { font-size: 11px; color: var(--text-muted); }

            /* Media Pool Grid */
            .filter-pills { display: flex; gap: 6px; margin-bottom: 10px; flex-wrap: wrap; }
            .filter-pill {
                font-size: 11px;
                font-weight: 500;
                padding: 4px 10px;
                border-radius: 6px;
                background: #141418;
                color: #a1a1aa;
                border: 1px solid #27272a;
                cursor: pointer;
                display: inline-flex;
                align-items: center;
                gap: 5px;
                user-select: none;
                transition: all 0.15s cubic-bezier(0.16, 1, 0.3, 1);
            }
            .filter-pill:hover {
                background: #1c1c22;
                border-color: #3f3f46;
                color: #f4f4f5;
            }
            .filter-pill.active {
                background: #27272a;
                color: #ffffff;
                border-color: #52525b;
                font-weight: 600;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.2);
            }
            .filter-pill:active { transform: scale(0.98); }
            .filter-pill.folder-dragover { border-color: var(--cyan); background: #081d2e; color: var(--cyan); transform: scale(1.04); }
            .pill-del-btn { font-size: 13px; font-weight: 700; color: #71717a; border-radius: 2px; padding: 0 2px; cursor: pointer; line-height: 1; }
            .pill-del-btn:hover { color: #ef4444; background: rgba(239, 68, 68, 0.2); }

            .clip-grid { 
                display: grid; 
                grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); 
                gap: 14px; 
                max-height: 480px; 
                overflow-y: auto; 
                padding-right: 6px; 
            }
            .clip-card { 
                background: #0f0f13; 
                border: 1px solid rgba(255, 255, 255, 0.08); 
                border-radius: 10px; 
                overflow: hidden; 
                position: relative; 
                cursor: pointer; 
                display: flex;
                flex-direction: column;
                transition: border-color 0.15s ease; 
                box-shadow: none;
            }
            .clip-card:hover { 
                border-color: #3f3f46; 
                transform: none; 
                box-shadow: none;
            }
            .clip-thumb-wrap { 
                width: 100%; 
                height: 120px; 
                background: #050508; 
                position: relative; 
                overflow: hidden; 
                display: flex; 
                align-items: center; 
                justify-content: center; 
            }
            .clip-thumb-video { width: 100%; height: 100%; object-fit: cover; pointer-events: none; }
            .clip-thumb-img { width: 100%; height: 100%; object-fit: cover; pointer-events: none; }
            .clip-type-pill { 
                position: absolute; 
                top: 6px; 
                left: 6px; 
                font-size: 9px; 
                font-weight: 700; 
                padding: 2px 6px; 
                border-radius: 4px; 
                letter-spacing: 0.5px;
                backdrop-filter: blur(8px);
                z-index: 4;
            }
            .pill-video { background: #1e293b; color: #93c5fd; border: 1px solid #334155; }
            .pill-image { background: #2e1065; color: #d8b4fe; border: 1px solid #4c1d95; }
            .insp-badge {
                display: inline-flex;
                align-items: center;
                font-size: 10px;
                font-weight: 600;
                padding: 2px 7px;
                border-radius: 4px;
                background: #27272a;
                color: #a1a1aa;
                border: 1px solid #3f3f46;
                letter-spacing: 0.3px;
                white-space: nowrap;
            }
            .insp-badge.badge-video { background: #1e293b; color: #93c5fd; border-color: #334155; }
            .insp-badge.badge-image { background: #2e1065; color: #d8b4fe; border-color: #4c1d95; }
            .insp-badge.badge-music { background: #064e3b; color: #6ee7b7; border-color: #065f46; }
            .insp-badge.badge-fx { background: #4a044e; color: #f5d0fe; border-color: #701a75; }
            .clip-time-badge { 
                position: absolute; 
                bottom: 6px; 
                right: 6px; 
                font-size: 10px; 
                font-weight: 700; 
                background: rgba(0,0,0,0.85); 
                backdrop-filter: blur(8px);
                padding: 2px 6px; 
                border-radius: 4px; 
                font-family: ui-monospace, SFMono-Regular, monospace; 
                color: #ffffff; 
                border: 1px solid rgba(255,255,255,0.12);
                z-index: 4;
            }
            .clip-del-badge {
                position: absolute;
                top: 6px;
                right: 6px;
                width: 22px;
                height: 22px;
                border-radius: 50%;
                background: rgba(18, 18, 24, 0.7);
                backdrop-filter: blur(8px);
                border: 1px solid rgba(255, 255, 255, 0.2);
                color: #d4d4d8;
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: pointer;
                transition: all 0.15s ease;
                z-index: 5;
            }
            .clip-del-badge:hover {
                background: #ef4444;
                border-color: #ef4444;
                color: #ffffff;
                transform: scale(1.1);
            }
            .clip-meta-bar { 
                padding: 10px; 
                display: flex; 
                flex-direction: column; 
                gap: 8px; 
                background: #111116; 
                border-top: 1px solid rgba(255, 255, 255, 0.05);
                flex: 1;
            }
            .clip-title-row {
                display: flex;
                align-items: center;
                width: 100%;
            }
            .clip-title-text { 
                font-size: 12px; 
                font-weight: 600; 
                color: #f4f4f5; 
                white-space: nowrap; 
                overflow: hidden; 
                text-overflow: ellipsis; 
                width: 100%;
                line-height: 1.3;
            }
            .clip-folder-row {
                display: flex;
                align-items: center;
                gap: 6px;
                width: 100%;
            }
            .clip-folder-lbl {
                font-size: 10px;
                font-weight: 600;
                text-transform: uppercase;
                letter-spacing: 0.5px;
                color: var(--text-muted);
                flex-shrink: 0;
            }
            .clip-folder-select {
                flex: 1;
                min-width: 0;
                background: #181820;
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 4px;
                color: #d4d4d8;
                font-size: 11px;
                padding: 4px 6px;
                cursor: pointer;
                outline: none;
                transition: border-color 0.15s;
            }
            .clip-folder-select:focus {
                border-color: var(--cyan);
            }
            .clip-actions-row {
                display: flex;
                flex-direction: column;
                gap: 6px;
                margin-top: 4px;
                width: 100%;
            }
            .btn-clip-add {
                width: 100%;
                background: #182234;
                border: 1px solid #2563eb;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 6px 10px;
                border-radius: 6px;
                cursor: pointer;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 6px;
                transition: all 0.15s ease;
                white-space: nowrap;
                box-shadow: none;
            }
            .btn-clip-add:hover {
                background: #2563eb;
                color: #ffffff;
                box-shadow: none;
            }
            .clip-secondary-row {
                display: flex;
                align-items: center;
                gap: 6px;
                width: 100%;
            }
            .btn-clip-preview {
                flex: 1;
                background: rgba(255, 255, 255, 0.06);
                border: 1px solid rgba(255, 255, 255, 0.14);
                color: #d4d4d8;
                font-size: 11px;
                font-weight: 600;
                padding: 6px 8px;
                border-radius: 6px;
                cursor: pointer;
                text-align: center;
                transition: all 0.15s ease;
                white-space: nowrap;
            }
            .btn-clip-preview:hover {
                background: rgba(255, 255, 255, 0.15);
                color: #ffffff;
                border-color: rgba(255, 255, 255, 0.3);
            }
            .btn-clip-del {
                flex: 1;
                background: rgba(239, 68, 68, 0.1);
                border: 1px solid rgba(239, 68, 68, 0.28);
                color: #f87171;
                font-size: 11px;
                font-weight: 600;
                padding: 6px 8px;
                border-radius: 6px;
                cursor: pointer;
                text-align: center;
                transition: all 0.15s ease;
                white-space: nowrap;
            }
            .btn-clip-del:hover {
                background: #ef4444;
                color: #ffffff;
                border-color: #ef4444;
                box-shadow: none;
            }

            /* Forms & Inputs */
            .field { margin-bottom: 12px; }
            label { display: block; font-size: 11px; font-weight: 600; color: var(--text-muted); margin-bottom: 4px; text-transform: uppercase; letter-spacing: 0.4px; }
            input, select, textarea {
                width: 100%;
                padding: 8px 11px;
                background: #0f0f13;
                border: 1px solid var(--border);
                border-radius: 6px;
                color: var(--text);
                font-size: 12px;
                font-family: inherit;
                box-sizing: border-box;
                transition: border-color 0.15s ease, background 0.15s ease;
            }
            input:focus, select:focus, textarea:focus {
                outline: none;
                border-color: #3b82f6;
                background: #14141a;
            }
            textarea { resize: vertical; min-height: 50px; }

            /* Select Dropdowns */
            select {
                appearance: none;
                -webkit-appearance: none;
                background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' fill='none' viewBox='0 0 20 20'%3E%3Cpath stroke='%2371717a' stroke-linecap='round' stroke-linejoin='round' stroke-width='1.5' d='m6 8 4 4 4-4'/%3E%3C/svg%3E");
                background-position: right 10px center;
                background-repeat: no-repeat;
                background-size: 16px 16px;
                padding-right: 32px;
                cursor: pointer;
            }
            select:hover { border-color: #3f3f46; }

            /* Standalone Checkboxes & Radios (Prevent 100% width stretching) */
            input[type="checkbox"], input[type="radio"] {
                width: 16px !important;
                height: 16px !important;
                padding: 0 !important;
                margin: 0 !important;
                cursor: pointer;
                flex-shrink: 0;
                appearance: none;
                -webkit-appearance: none;
                background: #18181b;
                border: 1px solid #3f3f46;
                border-radius: 4px;
                outline: none;
                position: relative;
                display: inline-grid;
                place-content: center;
                transition: background 0.15s ease, border-color 0.15s ease;
            }
            input[type="checkbox"]:hover { border-color: #52525b; }
            input[type="checkbox"]:checked {
                background: #2563eb;
                border-color: #3b82f6;
            }
            input[type="checkbox"]:checked::before {
                content: "";
                width: 8px;
                height: 5px;
                border-left: 2px solid #ffffff;
                border-bottom: 2px solid #ffffff;
                transform: rotate(-45deg) translate(1px, -1px);
            }

            /* Buttons: Modern Tactile Hierarchy */
            .btn {
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 6px;
                width: 100%;
                padding: 8px 14px;
                border: 1px solid var(--border);
                border-radius: 6px;
                font-size: 12px;
                font-weight: 600;
                line-height: 1.25;
                cursor: pointer;
                user-select: none;
                transition: all 0.15s cubic-bezier(0.16, 1, 0.3, 1);
                background: #18181b;
                color: #f4f4f5;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.2);
            }
            .btn:hover { background: #27272a; border-color: #3f3f46; color: #ffffff; }
            .btn:active { transform: scale(0.985); }
            .btn-secondary { background: #141418; color: #d4d4d8; border-color: #27272a; }
            .btn-secondary:hover { background: #222228; border-color: #3f3f46; color: #ffffff; }
            .var-pill {
                display: inline-flex;
                align-items: center;
                background: #18181b;
                color: #38bdf8;
                border: 1px solid #27272a;
                padding: 4px 10px;
                border-radius: 4px;
                font-size: 11px;
                font-family: monospace;
                cursor: pointer;
                transition: all 0.15s ease;
                user-select: none;
            }
            .var-pill:hover {
                background: #27272a;
                border-color: #38bdf8;
                color: #ffffff;
            }
            .btn-cyan, .btn-primary {
                background: #2563eb;
                color: #ffffff;
                border-color: #3b82f6;
                font-weight: 600;
                box-shadow: 0 1px 3px rgba(37, 99, 235, 0.3);
            }
            .btn-cyan:hover, .btn-primary:hover {
                background: #1d4ed8;
                border-color: #60a5fa;
                color: #ffffff;
            }
            .btn-sm { width: auto; padding: 5px 10px; font-size: 11px; font-weight: 500; }

            /* AI Studio Highlight Buttons */
            .btn-ai-action {
                background: #182234;
                color: #93c5fd !important;
                font-weight: 600;
                border: 1px solid #2563eb !important;
                border-radius: 6px;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.2) !important;
                transition: all 0.15s cubic-bezier(0.16, 1, 0.3, 1);
                cursor: pointer;
            }
            .btn-ai-action:hover {
                background: #2563eb;
                color: #ffffff !important;
                border-color: #3b82f6 !important;
            }
            .btn-ai-action:active { transform: scale(0.985); }

            /* Settings Cards & Modern Toggles */
            .settings-card {
                background: #101015;
                border: 1px solid #222228;
                border-radius: 8px;
                padding: 13px 15px;
                margin-bottom: 11px;
                transition: border-color 0.15s ease;
            }
            .settings-card:hover { border-color: #2e2e38; }
            .settings-card-header {
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 14px;
            }
            .settings-card-title {
                font-size: 12px;
                font-weight: 700;
                color: #f4f4f5;
                letter-spacing: -0.1px;
            }
            .settings-card-desc {
                font-size: 11px;
                color: #71717a;
                margin-top: 3px;
                line-height: 1.4;
            }
            .settings-card-body {
                margin-top: 11px;
                padding-top: 11px;
                border-top: 1px solid #1c1c22;
            }
            .settings-row {
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 14px;
                padding: 9px 0;
                border-bottom: 1px solid #181820;
            }
            .settings-row:last-child {
                border-bottom: none;
                padding-bottom: 0;
            }
            .settings-row:first-child {
                padding-top: 0;
            }
            .settings-row-label {
                font-size: 12px;
                font-weight: 600;
                color: #e4e4e7;
            }
            .settings-row-desc {
                font-size: 11px;
                color: #71717a;
                margin-top: 2px;
            }

            /* Premium iOS / Tailwind Toggle Switch */
            .toggle-switch {
                position: relative;
                display: inline-flex;
                align-items: center;
                cursor: pointer;
                user-select: none;
                flex-shrink: 0;
                margin: 0 !important;
            }
            .toggle-switch input[type="checkbox"] {
                position: absolute;
                opacity: 0;
                width: 0 !important;
                height: 0 !important;
                margin: 0 !important;
                padding: 0 !important;
                pointer-events: none;
                appearance: none;
            }
            .toggle-slider {
                position: relative;
                display: inline-block;
                width: 38px;
                height: 22px;
                background-color: #27272a;
                border: 1px solid #3f3f46;
                border-radius: 9999px;
                transition: background-color 0.2s cubic-bezier(0.16, 1, 0.3, 1), border-color 0.2s cubic-bezier(0.16, 1, 0.3, 1);
                flex-shrink: 0;
            }
            .toggle-slider::after {
                content: "";
                position: absolute;
                top: 2px;
                left: 2px;
                width: 16px;
                height: 16px;
                background-color: #a1a1aa;
                border-radius: 50%;
                transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1), background-color 0.2s cubic-bezier(0.16, 1, 0.3, 1);
                box-shadow: 0 1px 3px rgba(0, 0, 0, 0.5);
            }
            .toggle-switch:hover .toggle-slider {
                border-color: #52525b;
            }
            .toggle-switch input:checked + .toggle-slider {
                background-color: #2563eb;
                border-color: #3b82f6;
            }
            .toggle-switch input:checked + .toggle-slider::after {
                transform: translateX(16px);
                background-color: #ffffff;
            }
            .toggle-switch input:focus-visible + .toggle-slider {
                outline: 2px solid #3b82f6;
                outline-offset: 2px;
            }

            /* Badge Pills */
            .badge-pill {
                display: inline-flex;
                align-items: center;
                padding: 2px 7px;
                border-radius: 9999px;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 0.3px;
                text-transform: uppercase;
                flex-shrink: 0;
            }
            .badge-blue {
                background: #1e293b;
                color: #60a5fa;
                border: 1px solid #2563eb;
            }
            .badge-green {
                background: #064e3b;
                color: #6ee7b7;
                border: 1px solid #059669;
            }
            .badge-zinc {
                background: #27272a;
                color: #a1a1aa;
                border: 1px solid #3f3f46;
            }

            /* ========================================================
               21ST.DEV COMPONENT: VIDEO PLAYER (@chetanverma16)
               Framer-Motion & Tailwind inspired Floating Dock Player
               ======================================================== */
            .cv-video-player-root {
                display: flex;
                justify-content: center;
                align-items: center;
                margin-bottom: 14px;
                width: 100%;
            }
            .cv-video-viewport {
                position: relative;
                width: 300px;
                height: 533px;
                background: #09090b;
                border-radius: 20px;
                overflow: hidden;
                border: 1px solid rgba(255, 255, 255, 0.12);
                box-shadow: 0 25px 60px rgba(0, 0, 0, 0.95), 0 0 0 1px rgba(255, 255, 255, 0.05);
                display: flex;
                flex-direction: column;
                justify-content: center;
                align-items: center;
                transition: width 0.35s cubic-bezier(0.16, 1, 0.3, 1), height 0.35s cubic-bezier(0.16, 1, 0.3, 1);
                user-select: none;
            }
            .cv-video-viewport.expanded {
                width: 100%;
                max-width: 460px;
                height: 520px;
            }
            .cv-video-viewport video,
            .cv-video-viewport img {
                width: 100%;
                height: 100%;
                object-fit: cover;
                background: #000;
            }

            /* Center Big Glass Play/Pause Button */
            .cv-big-play-btn {
                position: absolute;
                top: 50%;
                left: 50%;
                transform: translate(-50%, -50%) scale(1);
                width: 56px;
                height: 56px;
                border-radius: 50%;
                background: rgba(18, 18, 24, 0.65);
                backdrop-filter: blur(12px);
                -webkit-backdrop-filter: blur(12px);
                border: 1px solid rgba(255, 255, 255, 0.22);
                color: #ffffff;
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: pointer;
                z-index: 20;
                box-shadow: 0 10px 25px rgba(0, 0, 0, 0.6);
                transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
                opacity: 0.92;
            }
            .cv-big-play-btn:hover {
                transform: translate(-50%, -50%) scale(1.08);
                background: rgba(30, 30, 40, 0.85);
                border-color: rgba(255, 255, 255, 0.4);
                box-shadow: 0 10px 25px rgba(0, 0, 0, 0.6);
            }
            .cv-big-play-btn.playing {
                opacity: 0 !important;
                pointer-events: none !important;
                transform: translate(-50%, -50%) scale(0.8) !important;
            }

            /* Floating Glassmorphic Dock (@chetanverma16 2-Row Design) */
            .cv-floating-dock {
                position: absolute;
                bottom: 12px;
                left: 12px;
                right: 12px;
                background: rgba(15, 15, 20, 0.88);
                backdrop-filter: blur(20px);
                -webkit-backdrop-filter: blur(20px);
                border: 1px solid rgba(255, 255, 255, 0.14);
                border-radius: 16px;
                box-shadow: 0 15px 35px rgba(0, 0, 0, 0.85), inset 0 1px 0 rgba(255, 255, 255, 0.1);
                display: flex;
                flex-direction: column;
                padding: 8px 10px;
                gap: 6px;
                z-index: 30;
                transition: opacity 0.3s ease, transform 0.3s ease;
            }
            .cv-floating-dock.autohide {
                opacity: 0;
                pointer-events: none;
                transform: translateY(8px);
            }
            .cv-video-viewport:hover .cv-floating-dock {
                opacity: 1 !important;
                pointer-events: auto !important;
                transform: translateY(0) !important;
            }

            /* Row 1: Scrubber and Time */
            .cv-dock-row-1 {
                display: flex;
                align-items: center;
                gap: 8px;
                width: 100%;
            }
            .cv-time-cur,
            .cv-time-dur {
                font-family: ui-monospace, SFMono-Regular, monospace;
                font-size: 10px;
                font-weight: 600;
                color: #a1a1aa;
                white-space: nowrap;
                letter-spacing: -0.3px;
                flex-shrink: 0;
            }
            .cv-time-cur {
                color: #e4e4e7;
            }

            /* Row 2: Controls and Options */
            .cv-dock-row-2 {
                display: flex;
                align-items: center;
                justify-content: space-between;
                width: 100%;
            }
            .cv-dock-left,
            .cv-dock-right {
                display: flex;
                align-items: center;
                gap: 6px;
            }

            .cv-dock-btn {
                background: transparent;
                border: none;
                color: #d4d4d8;
                width: 24px;
                height: 24px;
                border-radius: 6px;
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: pointer;
                transition: all 0.15s ease;
                flex-shrink: 0;
            }
            .cv-dock-btn:hover {
                color: #38bdf8;
                background: rgba(255, 255, 255, 0.12);
            }

            /* Scrubber Bar */
            .cv-scrubber-wrap {
                flex: 1;
                height: 18px;
                display: flex;
                align-items: center;
                cursor: pointer;
                position: relative;
                padding: 0 2px;
            }
            .cv-scrubber-bg {
                width: 100%;
                height: 4px;
                background: rgba(255, 255, 255, 0.2);
                border-radius: 9999px;
                position: relative;
                overflow: visible;
                transition: height 0.15s ease;
            }
            .cv-scrubber-wrap:hover .cv-scrubber-bg {
                height: 6px;
            }
            .cv-scrubber-progress {
                height: 100%;
                background: #38bdf8;
                border-radius: 9999px;
                position: absolute;
                left: 0;
                top: 0;
                pointer-events: none;
            }
            .cv-scrubber-thumb {
                position: absolute;
                top: 50%;
                transform: translate(-50%, -50%) scale(0);
                width: 10px;
                height: 10px;
                border-radius: 50%;
                background: #ffffff;
                box-shadow: none;
                pointer-events: none;
                transition: transform 0.15s ease;
            }
            .cv-scrubber-wrap:hover .cv-scrubber-thumb {
                transform: translate(-50%, -50%) scale(1);
            }
            .cv-scrubber-tooltip {
                position: absolute;
                bottom: 22px;
                transform: translateX(-50%);
                background: #09090b;
                border: 1px solid rgba(255, 255, 255, 0.2);
                color: #ffffff;
                font-size: 10px;
                font-family: ui-monospace, monospace;
                padding: 2px 6px;
                border-radius: 4px;
                pointer-events: none;
                opacity: 0;
                transition: opacity 0.15s;
                white-space: nowrap;
                box-shadow: 0 4px 12px rgba(0,0,0,0.8);
                z-index: 40;
            }
            .cv-scrubber-wrap:hover .cv-scrubber-tooltip {
                opacity: 1;
            }

            /* Volume Slider */
            .cv-vol-slider-wrap {
                display: flex;
                align-items: center;
                width: 48px;
            }
            .cv-vol-slider-wrap input[type=range] {
                -webkit-appearance: none;
                appearance: none;
                width: 100%;
                height: 4px;
                background: rgba(255, 255, 255, 0.2);
                border-radius: 2px;
                outline: none;
                cursor: pointer;
            }
            .cv-vol-slider-wrap input[type=range]::-webkit-slider-thumb {
                -webkit-appearance: none;
                appearance: none;
                width: 10px;
                height: 10px;
                border-radius: 50%;
                background: #38bdf8;
                box-shadow: none;
                cursor: pointer;
            }

            /* Speed Pills */
            .cv-speed-group {
                display: flex;
                align-items: center;
                background: rgba(0, 0, 0, 0.4);
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                padding: 1px;
                gap: 1px;
            }
            .cv-speed-btn {
                background: transparent;
                border: none;
                color: #a1a1aa;
                font-family: ui-monospace, SFMono-Regular, monospace;
                font-size: 9px;
                font-weight: 600;
                padding: 2px 5px;
                border-radius: 4px;
                cursor: pointer;
                transition: all 0.15s ease;
                line-height: 1.2;
            }
            .cv-speed-btn:hover {
                color: #ffffff;
                background: rgba(255, 255, 255, 0.1);
            }
            .cv-speed-btn.active {
                color: #38bdf8;
                background: rgba(56, 189, 248, 0.18);
                font-weight: 700;
            }

            .vu-equalizer {
                display: flex;
                align-items: flex-end;
                gap: 2px;
                height: 10px;
                opacity: 0.85;
                flex-shrink: 0;
            }
            .vu-bar {
                width: 2px;
                background: #38bdf8;
                border-radius: 1px;
                height: 3px;
                transition: height 0.1s ease;
            }
            .vu-equalizer.playing .bar-1 { animation: vu-bounce 0.4s infinite ease-in-out alternate; }
            .vu-equalizer.playing .bar-2 { animation: vu-bounce 0.3s infinite ease-in-out alternate 0.1s; }
            .vu-equalizer.playing .bar-3 { animation: vu-bounce 0.5s infinite ease-in-out alternate 0.15s; }
            .vu-equalizer.playing .bar-4 { animation: vu-bounce 0.35s infinite ease-in-out alternate 0.05s; }
            @keyframes vu-bounce {
                0% { height: 2px; background: #10b981; }
                50% { height: 7px; background: #38bdf8; }
                100% { height: 10px; background: #c084fc; }
            }

            /* Live Subtitle Overlay inside Player */
            .player-subtitle-overlay { position: absolute; left: 6%; right: 6%; text-align: center; pointer-events: none; z-index: 25; font-family: 'Impact', sans-serif; font-size: 20px; text-transform: uppercase; line-height: 1.2; text-shadow: 2px 2px 0 #000, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 0 4px 12px rgba(0,0,0,0.9); transition: all 0.2s ease; }
            .sub-pos-bottom { bottom: 18%; top: auto; }
            .sub-pos-top { top: 14%; bottom: auto; }
            .sub-pos-middle { top: 48%; bottom: auto; transform: translateY(-50%); }

            /* Live Watermark Overlay Animation */
            @keyframes watermarkDrift {
                0% { transform: translate(0, 0); }
                50% { transform: translate(-6px, 5px); }
                100% { transform: translate(0, 0); }
            }
            .watermark-drifting {
                animation: watermarkDrift 5s ease-in-out infinite alternate !important;
            }

            /* Live Captions Visual Preview Box in Settings Tab */
            .caption-live-preview-box {
                width: 100%;
                min-height: 85px;
                background: radial-gradient(circle at center, #181824 0%, #08080c 100%);
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 8px;
                position: relative;
                overflow: hidden;
                display: flex;
                align-items: center;
                justify-content: center;
                padding: 14px 16px;
                box-shadow: inset 0 2px 10px rgba(0, 0, 0, 0.7), 0 4px 14px rgba(0, 0, 0, 0.5);
                user-select: none;
            }
            .caption-preview-bg-grid {
                position: absolute;
                inset: 0;
                opacity: 0.08;
                background-image: linear-gradient(rgba(255, 255, 255, 0.3) 1px, transparent 1px),
                                  linear-gradient(90deg, rgba(255, 255, 255, 0.3) 1px, transparent 1px);
                background-size: 16px 16px;
                pointer-events: none;
            }
            .caption-preview-text {
                position: relative;
                z-index: 2;
                text-align: center;
                text-transform: uppercase;
                line-height: 1.25;
                white-space: normal;
                word-break: break-word;
                text-shadow: 2px 2px 0 #000, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 0 4px 14px rgba(0, 0, 0, 0.95);
                transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1);
            }
            .caption-preview-text .preview-word {
                display: inline-block;
                margin: 0 4px;
                cursor: pointer;
                transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1), color 0.2s ease, text-shadow 0.2s ease;
            }
            .caption-preview-text .preview-word.hl-word {
                transform: scale(1.18);
                font-weight: 900;
                z-index: 3;
            }

            /* Music Track Library List in Music & Audio Tab */
            .music-list-container {
                display: flex;
                flex-direction: column;
                gap: 8px;
                margin-top: 10px;
                margin-bottom: 16px;
                max-height: 280px;
                overflow-y: auto;
                padding-right: 4px;
            }
            .music-track-row {
                background: #0f0f14;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                padding: 10px 12px;
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 12px;
                transition: all 0.15s ease;
                user-select: none;
            }
            .music-track-row:hover {
                background: #14141c;
                border-color: rgba(56, 189, 248, 0.4);
                transform: translateY(-1px);
            }
            .music-track-row.active-track {
                border-color: #10b981;
                background: rgba(16, 185, 129, 0.08);
                box-shadow: 0 0 14px rgba(16, 185, 129, 0.15);
            }
            .music-play-btn {
                width: 32px;
                height: 32px;
                border-radius: 50%;
                background: rgba(255, 255, 255, 0.06);
                border: 1px solid rgba(255, 255, 255, 0.15);
                color: #f4f4f5;
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: pointer;
                flex-shrink: 0;
                transition: all 0.15s ease;
            }
            .music-play-btn:hover {
                background: #2563eb;
                color: #ffffff;
                border-color: #3b82f6;
                transform: scale(1.08);
            }
            .music-play-btn.playing {
                background: #2563eb;
                color: #ffffff;
                border-color: #3b82f6;
                box-shadow: none;
            }
            .music-info-col {
                flex: 1;
                min-width: 0;
                display: flex;
                flex-direction: column;
                gap: 2px;
            }
            .music-track-title {
                font-size: 12px;
                font-weight: 700;
                color: #f4f4f5;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
            }
            .music-track-meta {
                display: flex;
                align-items: center;
                gap: 8px;
                font-size: 10px;
                color: var(--text-muted);
            }
            .music-genre-tag {
                font-size: 9px;
                font-weight: 700;
                letter-spacing: 0.5px;
                text-transform: uppercase;
                padding: 1px 5px;
                border-radius: 3px;
                background: rgba(255, 255, 255, 0.08);
                color: #d4d4d8;
            }
            .music-tag-viral { background: rgba(56, 189, 248, 0.2); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.35); }
            .music-tag-phonk { background: rgba(239, 68, 68, 0.2); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.35); }
            .music-tag-lofi { background: rgba(168, 85, 247, 0.2); color: #d8b4fe; border: 1px solid rgba(168, 85, 247, 0.35); }
            .music-tag-cinema { background: rgba(16, 185, 129, 0.2); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); }
            .music-tag-boombap { background: rgba(245, 158, 11, 0.2); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.35); }
            .music-tag-cyber { background: rgba(236, 72, 153, 0.2); color: #f472b6; border: 1px solid rgba(236, 72, 153, 0.35); }

            .sfx-tag-trans { background: rgba(14, 165, 233, 0.2); color: #7dd3fc; border: 1px solid rgba(14, 165, 233, 0.35); }
            .sfx-tag-impact { background: rgba(239, 68, 68, 0.2); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.35); }
            .sfx-tag-foley { background: rgba(245, 158, 11, 0.2); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.35); }
            .sfx-tag-pop { background: rgba(168, 85, 247, 0.2); color: #d8b4fe; border: 1px solid rgba(168, 85, 247, 0.35); }
            .sfx-tag-urban { background: rgba(236, 72, 153, 0.2); color: #f472b6; border: 1px solid rgba(236, 72, 153, 0.35); }
            .sfx-tag-camera { background: rgba(16, 185, 129, 0.2); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); }

            .btn-sfx-add {
                background: rgba(16, 185, 129, 0.15);
                border: 1px solid rgba(16, 185, 129, 0.35);
                color: #6ee7b7;
                font-size: 10px;
                font-weight: 700;
                padding: 4px 8px;
                border-radius: 4px;
                cursor: pointer;
                transition: all 0.15s ease;
                white-space: nowrap;
            }
            .btn-sfx-add:hover {
                background: #10b981;
                color: #000;
            }

            .music-license-pill {
                font-size: 9px;
                font-weight: 700;
                padding: 1px 6px;
                border-radius: 3px;
                background: rgba(16, 185, 129, 0.15);
                color: #6ee7b7;
                border: 1px solid rgba(16, 185, 129, 0.3);
                text-transform: uppercase;
                letter-spacing: 0.3px;
                white-space: nowrap;
            }

            .music-vibe-desc {
                font-size: 11px;
                color: #a1a1aa;
                margin-top: 3px;
                line-height: 1.35;
            }

            .music-eq-container {
                display: flex;
                align-items: flex-end;
                justify-content: center;
                gap: 2px;
                height: 14px;
                width: 14px;
            }
            .music-eq-bar {
                width: 2.5px;
                background: #000;
                border-radius: 1px;
                animation: musicEqAnim 0.7s ease-in-out infinite alternate;
            }
            .music-eq-bar:nth-child(1) { height: 6px; animation-delay: 0.1s; }
            .music-eq-bar:nth-child(2) { height: 13px; animation-delay: 0.3s; }
            .music-eq-bar:nth-child(3) { height: 8px; animation-delay: 0.5s; }
            @keyframes musicEqAnim {
                0% { height: 3px; }
                100% { height: 14px; }
            }

            .btn-music-download {
                background: rgba(56, 189, 248, 0.18);
                border-color: #38bdf8;
                color: #38bdf8;
            }

            .music-actions-col {
                display: flex;
                align-items: center;
                gap: 6px;
                flex-shrink: 0;
            }
            .btn-music-use {
                background: #182234;
                border: 1px solid #2563eb;
                color: #93c5fd;
                font-size: 11px;
                font-weight: 600;
                padding: 5px 10px;
                border-radius: 5px;
                cursor: pointer;
                transition: all 0.15s ease;
                white-space: nowrap;
                box-shadow: none;
            }
            .btn-music-use:hover {
                background: #2563eb;
                color: #ffffff;
                border-color: #3b82f6;
                box-shadow: none;
            }
            .badge-music-active {
                background: #065f46;
                border: 1px solid #10b981;
                color: #a7f3d0;
                font-size: 10px;
                font-weight: 700;
                padding: 4px 8px;
                border-radius: 4px;
                letter-spacing: 0.3px;
                display: inline-flex;
                align-items: center;
                gap: 4px;
                white-space: nowrap;
            }

            /* ========================================================
               21ST.DEV COMPONENT: LINEAR FILTERS (@andrewlu0)
               Shadcn & Linear-inspired interactive filter combobox
               ======================================================== */
            .linear-filter-bar {
                display: flex;
                align-items: center;
                gap: 8px;
                margin-bottom: 12px;
                flex-wrap: wrap;
                background: #0e0e12;
                border: 1px solid var(--border);
                border-radius: 8px;
                padding: 6px 10px;
            }
            .filter-popover-anchor {
                position: relative;
            }
            .linear-filter-trigger {
                display: inline-flex;
                align-items: center;
                gap: 6px;
                height: 26px;
                padding: 0 10px;
                font-size: 11px;
                font-weight: 600;
                color: var(--text-muted);
                background: rgba(255, 255, 255, 0.04);
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                cursor: pointer;
                transition: all 0.15s ease;
            }
            .linear-filter-trigger:hover {
                color: var(--text);
                background: rgba(255, 255, 255, 0.08);
                border-color: rgba(255, 255, 255, 0.18);
            }
            .linear-popover-menu {
                position: absolute;
                top: calc(100% + 4px);
                left: 0;
                width: 220px;
                background: #141418;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 8px;
                box-shadow: 0 12px 30px rgba(0, 0, 0, 0.7);
                padding: 6px;
                z-index: 100;
                user-select: none;
            }
            .popover-search-wrap input {
                width: 100%;
                padding: 5px 8px;
                font-size: 11px;
                background: #0c0c0e;
                border: 1px solid var(--border);
                border-radius: 4px;
                color: var(--text);
                margin-bottom: 6px;
            }
            .popover-group-title {
                font-size: 10px;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.5px;
                color: #71717a;
                padding: 4px 6px;
            }
            .popover-item {
                display: flex;
                align-items: center;
                gap: 8px;
                padding: 5px 8px;
                font-size: 11px;
                font-weight: 500;
                color: #e4e4e7;
                border-radius: 4px;
                cursor: pointer;
                transition: background 0.12s;
            }
            .popover-item:hover {
                background: rgba(56, 189, 248, 0.12);
                color: #38bdf8;
            }
            .popover-separator {
                height: 1px;
                background: rgba(255, 255, 255, 0.08);
                margin: 4px 0;
            }
            .active-filter-tags {
                display: flex;
                align-items: center;
                gap: 6px;
                flex-wrap: wrap;
            }
            .linear-filter-tag {
                display: inline-flex;
                align-items: center;
                gap: 6px;
                height: 24px;
                padding: 0 8px;
                font-size: 11px;
                background: rgba(56, 189, 248, 0.12);
                border: 1px solid rgba(56, 189, 248, 0.3);
                border-radius: 4px;
                color: #38bdf8;
                user-select: none;
            }
            .linear-filter-tag .tag-prefix {
                color: #71717a;
                font-weight: 600;
            }
            .linear-filter-tag .tag-val {
                font-weight: 600;
                color: #f4f4f5;
            }
            .linear-filter-tag .tag-close {
                background: transparent;
                border: none;
                color: #71717a;
                font-size: 12px;
                font-weight: 700;
                cursor: pointer;
                padding: 0 2px;
                line-height: 1;
            }
            .linear-filter-tag .tag-close:hover {
                color: #ef4444;
            }
            .linear-clear-btn {
                background: transparent;
                border: none;
                color: var(--text-muted);
                font-size: 11px;
                cursor: pointer;
                padding: 2px 6px;
                border-radius: 4px;
            }
            .linear-clear-btn:hover {
                color: var(--text);
                background: rgba(255, 255, 255, 0.05);
            }
            .linear-search-wrap {
                flex: 1;
                min-width: 120px;
            }
            .linear-search-wrap input {
                width: 100%;
                height: 26px;
                padding: 0 8px;
                font-size: 11px;
                background: rgba(255, 255, 255, 0.03);
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 6px;
                color: var(--text);
            }
            .linear-actions-right {
                display: flex;
                align-items: center;
                gap: 6px;
                margin-left: auto;
            }

            /* AI Insights Box */
            .ai-block { background: #0c0c0e; border: 1px solid var(--border); border-radius: 6px; padding: 10px 12px; margin-bottom: 12px; }
            .ai-metric-row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; font-size: 11px; color: var(--text-muted); }
            .ai-score { font-family: ui-monospace, monospace; font-weight: 700; color: var(--cyan); }

            /* ==========================================
               THE MULTI-TRACK NLE TIMELINE & INSPECTOR
               ========================================== */
            .timeline-panel { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 14px 18px; margin-top: 4px; }
            
            /* Selected Clip Inspector Bar */
            .clip-inspector { background: var(--panel-sub); border: 1px solid var(--border); border-radius: 6px; padding: 8px 14px; margin-bottom: 12px; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; box-shadow: none; }
            .inspector-info { display: flex; align-items: center; gap: 10px; }
            .inspector-title { font-weight: 600; font-size: 12px; color: #f4f4f5; }
            .inspector-controls { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
            .inspector-input-group { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-muted); }
            .inspector-input-group input[type="number"] { width: 60px; padding: 4px 6px; text-align: center; font-size: 11px; }
            .inspector-input-group input[type="range"] { width: 90px; }

            .timeline-toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
            .timeline-transport { display: flex; align-items: center; gap: 8px; }
            .timecode-display { font-family: ui-monospace, Menlo, monospace; font-size: 13px; font-weight: 600; color: #e4e4e7; background: #0c0c0e; border: 1px solid var(--border); padding: 4px 10px; border-radius: 4px; min-width: 90px; text-align: center; box-shadow: none; }

            /* AI Duration Selector Pills */
            .ai-duration-selector {
                display: inline-flex;
                align-items: center;
                background: #09090c;
                border: 1px solid #27272a;
                border-radius: 6px;
                padding: 2px 4px;
                gap: 2px;
            }
            .dur-label {
                font-size: 10px;
                color: #71717a;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.5px;
                padding: 0 4px;
            }
            .btn-dur-pill {
                background: transparent;
                border: 1px solid transparent;
                color: #a1a1aa;
                font-size: 11px;
                font-weight: 600;
                font-family: ui-monospace, Menlo, monospace;
                padding: 3px 8px;
                border-radius: 4px;
                cursor: pointer;
                transition: all 0.15s ease;
            }
            .btn-dur-pill:hover {
                color: #ffffff;
                background: rgba(255, 255, 255, 0.06);
            }
            .btn-dur-pill.active {
                background: #27272a;
                color: #ffffff;
                border-color: #52525b;
                box-shadow: none;
            }

            /* AI Director Settings Modal */
            .modal-overlay {
                position: fixed;
                top: 0;
                left: 0;
                right: 0;
                bottom: 0;
                background: rgba(0, 0, 0, 0.82);
                backdrop-filter: blur(6px);
                z-index: 9999;
                display: none;
                align-items: center;
                justify-content: center;
                padding: 20px;
            }
            .modal-overlay.active {
                display: flex;
            }
            .ai-modal-card {
                background: #0f1015;
                border: 1px solid #27272a;
                border-radius: 12px;
                width: 100%;
                max-width: 660px;
                max-height: 85vh;
                box-shadow: 0 24px 48px rgba(0, 0, 0, 0.8), 0 0 0 1px #27272a;
                display: flex;
                flex-direction: column;
                overflow: hidden;
            }
            .ai-modal-card label {
                text-transform: none !important;
                font-weight: 400 !important;
                color: #d4d4d8 !important;
                font-size: 11px !important;
            }
            .ai-modal-header {
                display: flex;
                align-items: center;
                justify-content: space-between;
                padding: 16px 20px;
                border-bottom: 1px solid #1e1e24;
                background: #090a0e;
                flex-shrink: 0;
            }
            .ai-modal-title {
                font-size: 14px;
                font-weight: 700;
                letter-spacing: 0.5px;
                color: #fff;
                display: flex;
                align-items: center;
                gap: 8px;
            }
            .ai-modal-close {
                background: none;
                border: none;
                color: #71717a;
                font-size: 18px;
                cursor: pointer;
                padding: 4px 8px;
                border-radius: 4px;
                line-height: 1;
            }
            .ai-modal-close:hover {
                color: #fff;
                background: rgba(255, 255, 255, 0.08);
            }
            .ai-modal-body {
                padding: 18px 20px;
                display: flex;
                flex-direction: column;
                gap: 16px;
                overflow-y: auto;
                flex: 1;
            }
            .ai-setting-section {
                display: flex;
                flex-direction: column;
                gap: 8px;
            }
            .ai-setting-label {
                font-size: 11px;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.5px;
                color: #38bdf8;
                display: flex;
                justify-content: space-between;
                align-items: center;
            }
            .ai-setting-desc {
                font-size: 11px;
                color: #71717a;
                line-height: 1.4;
            }
            .ai-modal-footer {
                padding: 14px 20px;
                border-top: 1px solid #1e1e24;
                background: #090a0e;
                display: flex;
                justify-content: flex-end;
                gap: 10px;
                flex-shrink: 0;
            }
            .pacing-grid {
                display: grid;
                grid-template-columns: repeat(3, 1fr);
                gap: 8px;
            }
            .pacing-card {
                background: #090a0e;
                border: 1px solid #27272a;
                border-radius: 8px;
                padding: 10px;
                cursor: pointer;
                transition: all 0.15s ease;
                display: flex;
                flex-direction: column;
                gap: 4px;
            }
            .pacing-card:hover {
                border-color: #3f3f46;
                background: #12131a;
            }
            .pacing-card.active {
                border-color: #3b82f6;
                background: rgba(37, 99, 235, 0.15);
                box-shadow: none;
            }
            .pacing-title {
                font-size: 12px;
                font-weight: 700;
                color: #fff;
            }
            .pacing-sub {
                font-size: 10px;
                color: #71717a;
                line-height: 1.3;
            }

            .timeline-viewport { background: #070709; border: 1px solid var(--border); border-radius: 8px; overflow-x: auto; position: relative; min-height: 230px; user-select: none; }
            .timeline-ruler { height: 26px; background: #0c0c0e; border-bottom: 1px solid var(--border); position: relative; font-family: ui-monospace, monospace; font-size: 10px; color: var(--text-muted); cursor: pointer; }
            .ruler-tick { position: absolute; bottom: 0; border-left: 1px solid #27272a; height: 8px; padding-left: 3px; font-size: 9px; line-height: 1; pointer-events: none; }
            .ruler-tick.major { height: 16px; border-color: #3f3f46; color: #a1a1aa; }

            /* Playhead Needle */
            .timeline-playhead { position: absolute; top: 0; bottom: 0; width: 2px; background: #60a5fa; z-index: 50; pointer-events: none; box-shadow: none; }
            .playhead-handle { position: absolute; top: 0; left: -7px; width: 16px; height: 16px; background: #60a5fa; clip-path: polygon(0 0, 100% 0, 100% 60%, 50% 100%, 0 60%); pointer-events: auto; cursor: ew-resize; box-shadow: none; }

            /* Track Rows */
            .track-row { display: flex; border-bottom: 1px solid #1a1a1e; height: 58px; position: relative; }
            .track-header { width: 110px; min-width: 110px; background: #0e0e11; border-right: 1px solid var(--border); display: flex; flex-direction: column; justify-content: center; padding: 0 10px; font-size: 11px; font-weight: 600; color: var(--text-muted); z-index: 10; }
            .track-lane { flex: 1; position: relative; background: #070709; overflow: hidden; display: flex; align-items: center; padding: 4px 0; transition: background 0.15s, outline 0.15s; }
            .track-lane.lane-dragover {
                background: rgba(37,99,235,0.18) !important;
                outline: 2px dashed #38bdf8 !important;
                outline-offset: -2px;
            }

            /* Timeline Clip Blocks on V1 */
            .tl-clip-block { 
                height: 48px; 
                border-radius: 6px; 
                margin-right: 0px; 
                display: inline-flex; 
                align-items: center; 
                position: relative; 
                cursor: pointer; 
                min-width: 14px; 
                overflow: hidden; 
                transition: border-color 0.15s, transform 0.15s; 
                border: 1px solid #2563eb; 
                background: linear-gradient(180deg, rgba(37,99,235,0.22) 0%, rgba(15,23,42,0.92) 100%); 
                user-select: none; 
            }
            .tl-clip-block.clip-dragover {
                border-color: #38bdf8 !important;
                box-shadow: 0 0 10px rgba(56,189,248,0.6) !important;
                transform: translateY(-2px);
            }
            .tl-clip-block::before {
                content: '';
                position: absolute;
                top: 0;
                left: 0;
                right: 0;
                height: 3px;
                background: #3b82f6;
            }
            .tl-clip-block.is-image { 
                border-color: #9333ea; 
                background: linear-gradient(180deg, rgba(147,51,234,0.22) 0%, rgba(24,15,35,0.92) 100%); 
            }
            .tl-clip-block.is-image::before {
                background: #c084fc;
            }
            .tl-clip-block.selected { 
                border: 2px solid #60a5fa !important; 
                box-shadow: none !important; 
                z-index: 10; 
            }
            .tl-clip-block.active-playing { 
                border-color: #60a5fa !important; 
                background: linear-gradient(180deg, rgba(56,189,248,0.25) 0%, rgba(15,23,42,0.95) 100%) !important; 
            }
            .tl-clip-block.is-image.active-playing { 
                border-color: #c084fc !important; 
                background: linear-gradient(180deg, rgba(192,132,252,0.25) 0%, rgba(24,15,35,0.95) 100%) !important; 
            }
            
            .tl-clip-inner { flex: 1; padding: 3px 6px; display: flex; flex-direction: column; justify-content: space-between; height: 100%; pointer-events: none; min-width: 0; overflow: hidden; }
            .tl-clip-title { font-size: 11px; font-weight: 600; color: #f4f4f5; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }
            .tl-clip-dur-row { display: flex; justify-content: space-between; align-items: center; gap: 4px; min-width: 0; }
            .tl-clip-dur { font-size: 9px; color: #93c5fd; font-family: ui-monospace, monospace; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
            .tl-clip-del { position: absolute; top: 3px; right: 16px; background: rgba(15,15,18,0.85); border: 1px solid #3f3f46; color: #f87171; font-size: 11px; font-weight: 700; cursor: pointer; z-index: 20; width: 15px; height: 15px; line-height: 13px; text-align: center; border-radius: 50%; opacity: 0; pointer-events: none; transition: opacity 0.15s, background 0.15s; }
            .tl-clip-block:hover .tl-clip-del, .tl-clip-block.selected .tl-clip-del { opacity: 1; pointer-events: auto; }
            .tl-clip-del:hover { color: #fff; background: var(--red); border-color: var(--red); }

            /* NLE Stretch & Trim Edge Handles */
            .tl-trim-handle { position: absolute; top: 0; bottom: 0; width: 12px; z-index: 30; cursor: col-resize; display: flex; align-items: center; justify-content: center; user-select: none; transition: background 0.15s; }
            .tl-trim-handle.handle-left { left: 0; border-top-left-radius: 3px; border-bottom-left-radius: 3px; }
            .tl-trim-handle.handle-right { right: 0; border-top-right-radius: 3px; border-bottom-right-radius: 3px; }
            .tl-trim-handle:hover, .tl-trim-handle.dragging { background: rgba(96, 165, 250, 0.5); }
            .tl-clip-block.is-image .tl-trim-handle:hover, .tl-clip-block.is-image .tl-trim-handle.dragging { background: rgba(192, 132, 252, 0.5); }
            .handle-bar { width: 2px; height: 20px; background: rgba(255, 255, 255, 0.5); border-radius: 1px; pointer-events: none; }
            .tl-trim-handle:hover .handle-bar, .tl-trim-handle.dragging .handle-bar { background: #fff; box-shadow: none; }

            /* Transition Nodes between Clips on Track V1 */
            .tl-trans-node {
                height: 48px;
                min-width: 22px;
                background: #101014;
                border: 1px dashed #3f3f46;
                border-radius: 4px;
                margin: 0 1px;
                display: inline-flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                cursor: pointer;
                flex-shrink: 0;
                z-index: 15;
                transition: all 0.15s ease;
                user-select: none;
                padding: 0 4px;
            }
            .tl-trans-node:hover {
                border-color: #38bdf8;
                background: #181920;
                transform: scale(1.04);
            }
            .tl-trans-node .tl-trans-label {
                font-size: 8px;
                font-weight: 800;
                color: #71717a;
                font-family: ui-monospace, monospace;
                letter-spacing: 0.5px;
                line-height: 1;
            }
            .tl-trans-node.is-active {
                min-width: 52px;
                background: linear-gradient(180deg, rgba(168, 85, 247, 0.28) 0%, rgba(59, 7, 100, 0.6) 100%);
                border: 1px solid #c084fc;
                box-shadow: 0 0 8px rgba(192, 132, 252, 0.25);
            }
            .tl-trans-node.is-active:hover {
                border-color: #e9d5ff;
                box-shadow: 0 0 12px rgba(192, 132, 252, 0.45);
            }
            .tl-trans-node.is-active .tl-trans-label {
                color: #f5d0fe;
                font-size: 8.5px;
                font-weight: 800;
            }
            .tl-trans-node .tl-trans-sub {
                font-size: 7.5px;
                color: #d8b4fe;
                font-family: ui-monospace, monospace;
                margin-top: 2px;
                white-space: nowrap;
            }

            /* Transition Picker Grid in Modal */
            .trans-grid {
                display: grid;
                grid-template-columns: repeat(auto-fill, minmax(130px, 1fr));
                gap: 8px;
            }
            .trans-card {
                background: #141418;
                border: 1px solid #27272a;
                border-radius: 8px;
                padding: 10px;
                cursor: pointer;
                display: flex;
                flex-direction: column;
                align-items: flex-start;
                transition: all 0.15s ease;
            }
            .trans-card:hover {
                background: #1c1c24;
                border-color: #38bdf8;
            }
            .trans-card.selected {
                background: rgba(168, 85, 247, 0.18);
                border: 1.5px solid #c084fc;
                box-shadow: 0 0 10px rgba(192, 132, 252, 0.2);
            }
            .trans-card-title {
                font-size: 11px;
                font-weight: 700;
                color: #fff;
                margin-bottom: 2px;
            }
            .trans-card-desc {
                font-size: 9.5px;
                color: #a1a1aa;
                line-height: 1.25;
            }

            /* Music Waveform Block on A1 */
            .tl-music-block { 
                height: 44px; 
                background: linear-gradient(180deg, rgba(16,185,129,0.22) 0%, rgba(6,35,20,0.92) 100%); 
                border: 1px solid #10b981; 
                border-radius: 6px; 
                display: inline-flex; 
                align-items: center; 
                justify-content: space-between; 
                padding: 0 12px; 
                position: relative; 
                overflow: hidden; 
                cursor: pointer; 
                user-select: none; 
                transition: border-color 0.15s; 
            }
            .tl-music-block::before {
                content: '';
                position: absolute;
                top: 0;
                left: 0;
                right: 0;
                height: 3px;
                background: #34d399;
            }
            .tl-music-block.selected { border: 2px solid #10b981 !important; box-shadow: none !important; z-index: 5; }
            .tl-music-block .tl-trim-handle:hover, .tl-music-block .tl-trim-handle.dragging { background: rgba(16, 185, 129, 0.5); }
            .tl-waveform-sim { 
                position: absolute; 
                inset: 0; 
                opacity: 0.35; 
                background: repeating-linear-gradient(90deg, 
                    #10b981 0px, #10b981 2px, 
                    transparent 2px, transparent 4px,
                    #34d399 4px, #34d399 7px,
                    transparent 7px, transparent 9px); 
                pointer-events: none; 
            }
            .tl-music-title { font-size: 11px; font-weight: 600; color: #a7f3d0; z-index: 2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 65%; }
            .tl-music-duck-badge { font-size: 9px; font-weight: 700; background: #064e3b; color: #6ee7b7; padding: 2px 7px; border-radius: 3px; z-index: 2; white-space: nowrap; display: inline-flex; align-items: center; gap: 4px; border: 1px solid rgba(52,211,153,0.3); }
            .audio-pulse-dot {
                display: inline-block;
                width: 6px;
                height: 6px;
                border-radius: 50%;
                background: #34d399;
                box-shadow: none;
                animation: pulse-dot 1.5s infinite;
            }
            @keyframes pulse-dot {
                0%, 100% { opacity: 1; transform: scale(1); }
                50% { opacity: 0.4; transform: scale(0.8); }
            }

            /* Overlay Block on O1 */
            .tl-overlay-block { 
                height: 38px; 
                background: linear-gradient(180deg, rgba(192,132,252,0.2) 0%, rgba(35,18,45,0.92) 100%); 
                border: 1px solid #c084fc; 
                border-radius: 6px; 
                display: inline-flex; 
                align-items: center; 
                justify-content: space-between; 
                padding: 0 10px; 
                gap: 8px; 
                margin-right: 6px; 
                font-size: 10px; 
                font-weight: 600; 
                color: #e9d5ff; 
                position: relative; 
                cursor: pointer; 
                user-select: none; 
                min-width: 60px;
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
                transition: border-color 0.15s; 
            }
            .tl-overlay-block span {
                white-space: nowrap;
                overflow: hidden;
                text-overflow: ellipsis;
                display: inline-block;
            }
            .tl-overlay-block::before {
                content: '';
                position: absolute;
                top: 0;
                left: 0;
                right: 0;
                height: 3px;
                background: #e879f9;
            }
            .tl-overlay-block.selected { border: 2px solid #c084fc !important; box-shadow: none !important; z-index: 5; }
            .tl-overlay-block .tl-trim-handle:hover, .tl-overlay-block .tl-trim-handle.dragging { background: rgba(192, 132, 252, 0.5); }

            /* Subtitle Lines Editor */
            .sub-line-row { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; background: #0c0c0e; padding: 6px 8px; border-radius: 4px; border: 1px solid var(--border); }
            .sub-time-badge { font-family: ui-monospace, monospace; font-size: 10px; color: var(--cyan); background: #081d2e; padding: 2px 6px; border-radius: 3px; cursor: pointer; }

            /* Tables & Feeds */
            table { width: 100%; border-collapse: collapse; }
            th, td { padding: 8px 12px; text-align: left; font-size: 12px; border-bottom: 1px solid var(--border); }
            th { color: var(--text-muted); text-transform: uppercase; font-size: 10px; font-weight: 600; background: var(--panel-sub); }

            .terminal { background: #050506; border: 1px solid var(--border); border-radius: 6px; padding: 10px; font-family: ui-monospace, Menlo, monospace; font-size: 11px; height: 160px; overflow-y: auto; color: #a1a1aa; }
            .term-line { margin-bottom: 2px; }
            .term-time { color: #52525b; margin-right: 6px; }

            .alert-info-box { background: #091a28; border: 1px solid #1e3a5f; border-radius: 6px; padding: 12px 16px; margin-bottom: 18px; font-size: 12px; color: #93c5fd; }
        </style>
    </head>
    <body>

        <header>
            <div>
                <div class="brand-title">Slum Art Autonomous Production Hub</div>
                <div class="brand-sub">Apple iMovie-Grade Timeline Studio with Local AI Co-Pilot & Auto-Captions</div>
            </div>
            <div style="display: flex; align-items: center; gap: 12px;">
                <a href="/download/SlumArtFleetAgent.apk" download id="header-apk-btn" style="text-decoration: none; display: inline-flex; align-items: center; gap: 6px; padding: 6px 14px; background: #18181b; border: 1px solid #27272a; border-radius: 6px; font-size: 11px; font-weight: 600; color: #f4f4f5; transition: all 0.15s;">
                    <span style="display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: #10b981;"></span>
                    Download Agent APK (2.1 MB)
                </a>
                <div class="nav-tabs">
                    <button class="nav-tab active" id="tab-studio-btn" onclick="switchTab('studio')">Timeline Studio</button>
                    <button class="nav-tab" id="tab-farm-btn" onclick="switchTab('farm')">Device Fleet (<span id="fleet-count">0</span>)</button>
                </div>
            </div>
        </header>

        <!-- Chrome Session Status -->
        <div class="session-bar">
            <div class="session-meta">
                <span style="font-weight: 600; font-size: 11px; text-transform: uppercase; color: var(--text-muted);">Chrome Session Status</span>
                <div class="status-pill">
                    <span id="dot-ig" class="dot dot-red"></span>
                    <span>Instagram: <span id="lbl-ig">Checking</span></span>
                </div>
                <div class="status-pill">
                    <span id="dot-yt" class="dot dot-red"></span>
                    <span>Google/YouTube: <span id="lbl-yt">Checking</span></span>
                </div>
            </div>
            <div style="display: flex; gap: 8px;">
                <button class="btn btn-secondary btn-sm" onclick="openChrome()">Launch Chrome to Authenticate</button>
                <button class="btn btn-secondary btn-sm" onclick="checkAuth()">Verify Session</button>
            </div>
        </div>

        <!-- VIEW 1: VIDEO STUDIO -->
        <div id="view-studio">
            
            <div class="grid-studio-top">
                
                <!-- Left Panel: Media Bin / Online Music / Styles / Captions -->
                <div class="panel">
                    
                    <div class="subtabs">
                        <button class="subtab-btn active" id="st-pool" onclick="switchSubTab('pool')">Clips & Photos</button>
                        <button class="subtab-btn" id="st-caps" onclick="switchSubTab('caps')">Auto-Captions & Fonts</button>
                        <button class="subtab-btn" id="st-music" onclick="switchSubTab('music')">Music & SFX</button>
                        <button class="subtab-btn" id="st-style" onclick="switchSubTab('style')">Style & Branding</button>
                    </div>

                    <!-- SUBTAB 1: CLIPS & PHOTOS POOL -->
                    <div id="subtab-content-pool">
                        
                        <!-- Drag & Drop Zone -->
                        <div class="drop-zone" id="drop-zone" onclick="document.getElementById('file-upload-input').click()">
                            <div class="drop-zone-title">Drag & drop videos and photos from Finder / Desktop</div>
                            <div class="drop-zone-sub">Supports MP4, MOV, JPG, PNG, WEBP (auto-added to timeline)</div>
                            <input type="file" id="file-upload-input" accept="video/*,image/*" multiple style="display: none;" onchange="handleNativeUpload(this.files, currentFolder !== 'all' ? currentFolder : null); this.value = '';">
                        </div>

                        <!-- Agent YouTube Clipper -->
                        <div style="background: #101014; border: 1px solid #27272a; border-radius: 6px; padding: 8px 12px; margin-bottom: 10px; display: flex; gap: 8px; align-items: center;">
                            <span style="font-size: 11px; font-weight: 700; color: #ef4444; white-space: nowrap;">YouTube Clipper:</span>
                            <input type="text" id="yt-clip-input" placeholder="Paste YouTube link or keywords (e.g. street art mural shorts)" style="flex: 1; background: #18181b; border: 1px solid #27272a; border-radius: 4px; padding: 4px 8px; font-size: 11px; color: #f4f4f5;">
                            <input type="number" id="yt-clip-dur" value="5" min="2" max="15" title="Seconds" style="width: 44px; background: #18181b; border: 1px solid #27272a; border-radius: 4px; padding: 4px; font-size: 11px; color: #f4f4f5;">
                            <span style="font-size: 11px; color: var(--text-muted);">s</span>
                            <button class="btn btn-secondary btn-sm" id="btn-clip-yt" onclick="clipFromYouTube()" style="white-space: nowrap;">
                                Clip & Add 9:16
                            </button>
                        </div>

                        <!-- Linear-Style Dynamic Filter System (@andrewlu0/components/filters on 21st.dev) -->
                        <div class="linear-filter-bar" id="linear-filter-bar">
                            <!-- Popover Trigger -->
                            <div class="filter-popover-anchor">
                                <button class="linear-filter-trigger" id="btn-filter-popover" type="button" onclick="event.stopPropagation(); toggleFilterPopover(event)">
                                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <line x1="4" y1="6" x2="20" y2="6"></line>
                                        <line x1="8" y1="12" x2="16" y2="12"></line>
                                        <line x1="11" y1="18" x2="13" y2="18"></line>
                                    </svg>
                                    <span>Filter</span>
                                </button>

                                <!-- Linear Command Popover Menu -->
                                <div class="linear-popover-menu" id="filter-popover-menu" style="display: none;" onclick="event.stopPropagation()">
                                    <div class="popover-search-wrap">
                                        <input type="text" id="filter-search-input" placeholder="Search filter options..." oninput="handleFilterMenuSearch(this.value)">
                                    </div>
                                    <div class="popover-groups" id="filter-popover-groups">
                                        <div class="popover-group-title">Folders</div>
                                        <div class="popover-item" onclick="applyLinearFilter('folder', 'all')">
                                            <span>All Folders</span>
                                        </div>
                                        <div class="popover-item" onclick="applyLinearFilter('folder', 'YouTube & Web')">
                                            <span>YouTube & Web</span>
                                        </div>
                                        <div class="popover-item" onclick="applyLinearFilter('folder', 'Exported Renders')">
                                            <span>Exported Renders</span>
                                        </div>
                                        <div class="popover-item" onclick="applyLinearFilter('folder', 'Footage')">
                                            <span>Footage</span>
                                        </div>
                                        <div class="popover-item" onclick="applyLinearFilter('folder', 'Photos')">
                                            <span>Photos</span>
                                        </div>

                                        <div class="popover-separator"></div>

                                        <div class="popover-group-title">Media Type</div>
                                        <div class="popover-item" onclick="applyLinearFilter('type', 'video')">
                                            <span style="font-size:9px; font-weight:700; color:var(--cyan); background:rgba(56,189,248,0.2); padding:1px 4px; border-radius:3px;">VIDEO</span> Videos Only
                                        </div>
                                        <div class="popover-item" onclick="applyLinearFilter('type', 'image')">
                                            <span style="font-size:9px; font-weight:700; color:var(--purple); background:rgba(192,132,252,0.2); padding:1px 4px; border-radius:3px;">PHOTO</span> Photos Only
                                        </div>

                                        <div class="popover-separator"></div>

                                        <div class="popover-group-title">Duration</div>
                                        <div class="popover-item" onclick="applyLinearFilter('duration', 'short')">
                                            <span>Under 3s (Short)</span>
                                        </div>
                                        <div class="popover-item" onclick="applyLinearFilter('duration', 'medium')">
                                            <span>3s - 8s (Medium)</span>
                                        </div>
                                        <div class="popover-item" onclick="applyLinearFilter('duration', 'long')">
                                            <span>Over 8s (Long)</span>
                                        </div>
                                    </div>
                                </div>
                            </div>

                            <!-- Active Filter Tags (Linear style) -->
                            <div class="active-filter-tags" id="active-filter-tags"></div>

                            <!-- Clear button -->
                            <button class="linear-clear-btn" id="btn-clear-filters" type="button" onclick="clearAllFilters()" style="display: none;">
                                Clear
                            </button>

                            <!-- Search Input -->
                            <div class="linear-search-wrap">
                                <input type="text" id="clip-search-bar" placeholder="Search footage..." oninput="handleClipSearch(this.value)">
                            </div>

                            <!-- Folder Actions -->
                            <div class="linear-actions-right">
                                <button class="btn btn-secondary btn-sm" onclick="promptCreateFolder()">+ Folder</button>
                                <button class="btn btn-secondary btn-sm" id="btn-delete-folder" style="color:#ef4444; display:none;" onclick="deleteCurrentFolder()">Delete</button>
                                <button class="btn btn-secondary btn-sm" style="color:var(--red);" onclick="clearCurrentFolder()">Clear</button>
                            </div>
                        </div>

                        <!-- Hover-to-Play Cards Grid -->
                        <div class="clip-grid" id="clip-grid">
                            <div style="grid-column: 1 / -1; color: var(--text-muted); text-align: center; padding: 24px;">Loading local footage & photos...</div>
                        </div>

                    </div>

                    <!-- SUBTAB 2: AUTO-CAPTIONS & VIRAL FONTS -->
                    <div id="subtab-content-caps" style="display: none;">
                        
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                            <button class="btn btn-cyan btn-sm" id="btn-transcribe" onclick="generateAutoCaptions()" style="padding: 6px 14px;">
                                Auto-Generate Captions with CineCut Speech AI
                            </button>
                            <span id="transcribe-status" style="font-size: 11px; color: var(--text-muted);">Ready to transcribe</span>
                        </div>

                        <!-- AI Video Placement Indicator -->
                        <div id="caps-placement-box" style="background: #081d2e; border: 1px solid #1e3a5f; padding: 8px 12px; border-radius: 6px; font-size: 11px; color: #7dd3fc; margin-bottom: 12px; display: none;">
                            <b>AI Video Inspection:</b> <span id="caps-placement-text">Bottom region has visual art/hands. Placed at TOP.</span>
                        </div>

                        <!-- Placement Options -->
                        <div class="field">
                            <label>Caption Position on Video (Smart AI or Manual)</label>
                            <div style="display: flex; gap: 6px; margin-top: 4px;">
                                <button class="filter-pill active" id="pos-smart" onclick="setCaptionPosition('smart')">Smart Auto (AI)</button>
                                <button class="filter-pill" id="pos-top" onclick="setCaptionPosition('top')">Top</button>
                                <button class="filter-pill" id="pos-middle" onclick="setCaptionPosition('middle')">Middle</button>
                                <button class="filter-pill" id="pos-bottom" onclick="setCaptionPosition('bottom')">Bottom</button>
                            </div>
                        </div>

                        <!-- Caption Trigger Mode -->
                        <div class="field" style="margin-top: 10px;">
                            <label>Caption Trigger Mode</label>
                            <div style="display: flex; gap: 6px; margin-top: 4px;">
                                <button class="filter-pill active" id="capmode-speech" onclick="setCaptionMode('speech_only')">Speech-Only (Captions only when someone speaks)</button>
                                <button class="filter-pill" id="capmode-continuous" onclick="setCaptionMode('continuous')">Continuous Story Beats</button>
                            </div>
                        </div>

                        <!-- Font Style Preset -->
                        <div class="field">
                            <label>Viral Font Style Preset</label>
                            <select id="select-caption-preset" onchange="applyCaptionPreset()">
                                <option value="hormozi" selected>Hormozi Viral (Impact + Vivid Yellow Word Pop)</option>
                                <option value="slumart">Slum Art Official (Website Amber Gold + White)</option>
                                <option value="mrbeast">MrBeast Hype (Arial Black + Neon Yellow/Cyan)</option>
                                <option value="tiktok">TikTok Clean (Montserrat / Helvetica + White & Cyan)</option>
                                <option value="cinematic">Cinematic Minimal (Futura / Inter + Emerald)</option>
                            </select>
                        </div>

                        <!-- Custom Font Family & Size -->
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 12px;">
                            <div>
                                <label>Font Family</label>
                                <select id="select-caption-font" onchange="updateLiveSubtitleStyle()">
                                    <option value="Impact" selected>Impact (Bold Punch)</option>
                                    <option value="Arial Black">Arial Black (Heavy)</option>
                                    <option value="Montserrat">Montserrat (Modern TikTok)</option>
                                    <option value="Bebas Neue">Bebas Neue (Tall Condensed)</option>
                                    <option value="Helvetica Neue">Helvetica Neue (Clean)</option>
                                    <option value="Futura">Futura (Cinematic)</option>
                                    <option value="Arial">Arial (Standard)</option>
                                </select>
                            </div>
                            <div>
                                <label>Font Size (<span id="lbl-font-size">48px</span>)</label>
                                <input type="range" id="input-caption-size" min="28" max="68" value="48" oninput="updateLiveSubtitleStyle()">
                            </div>
                        </div>

                        <!-- Color pickers -->
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 12px;">
                            <div>
                                <label>Base Text Color</label>
                                <input type="color" id="color-caption-base" value="#ffffff" onchange="updateLiveSubtitleStyle()" style="height: 32px; padding: 2px;">
                            </div>
                            <div>
                                <label>Active Word Highlight</label>
                                <input type="color" id="color-caption-hl" value="#ffff00" onchange="updateLiveSubtitleStyle()" style="height: 32px; padding: 2px;">
                            </div>
                        </div>

                        <!-- Live Caption Style Preview Box (Viral Word-Pop) -->
                        <div style="margin-top: 14px; margin-bottom: 14px; background: #0c0c10; border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 12px;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                <label style="margin: 0; color: var(--cyan); font-weight: 700; font-size: 11px; letter-spacing: 0.5px;">Live Caption Preview & Word Pop</label>
                                <div style="display: flex; gap: 6px; align-items: center;">
                                    <span style="font-size: 10px; color: var(--text-muted);">Word Cycle:</span>
                                    <button class="filter-pill active" id="btn-toggle-word-anim" type="button" onclick="toggleCaptionWordAnim()" style="padding: 1px 8px; font-size: 10px;">
                                        Cycling
                                    </button>
                                </div>
                            </div>

                            <!-- Live Display Canvas -->
                            <div class="caption-live-preview-box" id="caption-live-preview-box">
                                <div class="caption-preview-bg-grid"></div>
                                <div class="caption-preview-text" id="caption-preview-text">
                                    <span class="preview-word">TRANSFORMING</span>
                                    <span class="preview-word hl-word" id="demo-hl-word">THIS</span>
                                    <span class="preview-word">VIRAL</span>
                                    <span class="preview-word">STREET</span>
                                    <span class="preview-word">ART</span>
                                </div>
                            </div>

                            <!-- Interactive Sample Text Input -->
                            <div style="display: flex; align-items: center; gap: 8px; margin-top: 8px;">
                                <span style="font-size: 10px; color: var(--text-muted); white-space: nowrap;">Sample Text:</span>
                                <input type="text" id="caption-sample-input" value="TRANSFORMING THIS VIRAL STREET ART" oninput="updateCaptionSampleText(this.value)" placeholder="Type custom words to preview styling..." style="font-size: 11px; padding: 4px 8px; height: 26px; background: #141419; border: 1px solid #27272a; border-radius: 4px; color: #f4f4f5;">
                            </div>
                        </div>

                        <!-- Transcript Editor List -->
                        <div style="margin-top: 14px;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                <label style="margin: 0;">Interactive Transcript Editor (Click word to seek / edit text):</label>
                                <button class="btn btn-secondary btn-sm" onclick="addCaptionLine()">+ Add Line</button>
                            </div>
                            <div id="caps-lines-container" style="max-height: 180px; overflow-y: auto;">
                                <div style="color: var(--text-muted); font-size: 11px; padding: 8px; text-align: center;">Click 'Auto-Generate Captions' above or add lines.</div>
                            </div>
                        </div>

                    </div>

                    <!-- SUBTAB 3: MUSIC & SOUND EFFECTS (SFX) -->
                    <div id="subtab-content-music" style="display: none;">
                        
                        <!-- Top Audio Mode Switcher: Music vs SFX -->
                        <div style="display: flex; gap: 8px; margin-bottom: 12px; background: #0c0c10; padding: 4px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.08);">
                            <button class="filter-pill active" id="btn-audio-mode-music" type="button" onclick="switchAudioMode('music')" style="flex: 1; text-align: center; padding: 6px 12px; font-weight: 700;">
                                Background Music (31)
                            </button>
                            <button class="filter-pill" id="btn-audio-mode-sfx" type="button" onclick="switchAudioMode('sfx')" style="flex: 1; text-align: center; padding: 6px 12px; font-weight: 700;">
                                Sound Effects & Foley (16)
                            </button>
                        </div>

                        <!-- PANEL 1: BACKGROUND MUSIC TRACKS -->
                        <div id="audio-panel-music">
                            <!-- Top Bar: Active Track Card & Custom Upload -->
                            <div style="background: #101016; border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 12px; margin-bottom: 14px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 8px;">
                                    <div style="display: flex; align-items: center; gap: 8px;">
                                        <span style="font-size: 11px; font-weight: 700; color: #a7f3d0; text-transform: uppercase; letter-spacing: 0.5px;">Active Track A1:</span>
                                        <span id="active-music-badge-title" style="font-size: 12px; font-weight: 700; color: #ffffff;">Viral Hype Beat</span>
                                        <span class="tl-music-duck-badge">Auto-Ducked Under Speech</span>
                                    </div>
                                    <div style="display: flex; gap: 6px;">
                                        <button class="btn btn-secondary btn-sm" type="button" onclick="document.getElementById('music-upload-input').click()" style="width: auto; padding: 4px 10px;">
                                            + Upload Audio
                                        </button>
                                        <button class="btn btn-secondary btn-sm" type="button" onclick="clearTimelineMusic()" style="width: auto; padding: 4px 10px; color: #f87171;">
                                            No Music
                                        </button>
                                    </div>
                                    <input type="file" id="music-upload-input" accept="audio/*" multiple style="display: none;" onchange="handleNativeMusicUpload(this.files); this.value = '';">
                                </div>

                                <!-- Dedicated Preview Audio Element with Styled Dark Filter -->
                                <audio id="music-preview" controls style="width: 100%; height: 32px; filter: invert(0.9) hue-rotate(180deg); margin-top: 4px;"></audio>
                            </div>

                            <!-- Hidden select for form bindings & backwards compat -->
                            <select id="select-music-track" onchange="updateTimelineMusic()" style="display: none;"></select>

                            <!-- Music View Switcher Tabs -->
                            <div style="display: flex; gap: 6px; margin-bottom: 12px; align-items: center;">
                                <button class="filter-pill active" id="btn-music-view-online" type="button" onclick="switchMusicView('online')">
                                    Online Unlicensed Music Library (<span id="online-music-count">31</span>)
                                </button>
                                <button class="filter-pill" id="btn-music-view-local" type="button" onclick="switchMusicView('local')">
                                    Local Downloaded Tracks (<span id="local-music-count">0</span>)
                                </button>
                            </div>

                            <!-- 1. ONLINE UNLICENSED CATALOG VIEW (ACTIVE BY DEFAULT) -->
                            <div id="music-view-online-container">
                                
                                <!-- Search & Quick Filter Controls -->
                                <div style="display: flex; gap: 8px; margin-bottom: 10px; align-items: center;">
                                    <div style="flex: 1; position: relative;">
                                        <input type="text" id="online-music-search" placeholder="Search 31+ unlicensed tracks (e.g. boom bap, phonk, chill lofi, reveal, meme)..." oninput="handleOnlineMusicSearch(this.value)" style="width: 100%; background: #141419; border: 1px solid #27272a; border-radius: 6px; padding: 7px 10px; font-size: 12px; color: #f4f4f5;">
                                    </div>
                                    <button class="btn btn-secondary btn-sm" type="button" onclick="clearOnlineMusicSearch()" style="width: auto; padding: 6px 12px;">Clear</button>
                                </div>

                                <!-- Genre Filter Pills -->
                                <div style="display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px;">
                                    <button class="filter-pill active" id="pill-genre-all" type="button" onclick="filterOnlineCatalogGenre('all')">All Genres</button>
                                    <button class="filter-pill" id="pill-genre-boombap" type="button" onclick="filterOnlineCatalogGenre('boombap')">Street Boom-Bap</button>
                                    <button class="filter-pill" id="pill-genre-phonk" type="button" onclick="filterOnlineCatalogGenre('phonk')">Viral Phonk & Bass</button>
                                    <button class="filter-pill" id="pill-genre-lofi" type="button" onclick="filterOnlineCatalogGenre('lofi')">Lo-Fi Chill & Vinyl</button>
                                    <button class="filter-pill" id="pill-genre-cinematic" type="button" onclick="filterOnlineCatalogGenre('cinematic')">Cinematic Reveal</button>
                                    <button class="filter-pill" id="pill-genre-tiktok" type="button" onclick="filterOnlineCatalogGenre('tiktok')">Viral TikTok / Meme</button>
                                    <button class="filter-pill" id="pill-genre-cyber" type="button" onclick="filterOnlineCatalogGenre('cyber')">Cyberpunk & Synth</button>
                                </div>

                                <!-- Curated Online Tracks List -->
                                <div class="music-list-container" id="online-music-catalog-list" style="max-height: 380px;">
                                    <div style="color: var(--text-muted); padding: 16px; text-align: center; font-size: 11px;">Loading online music catalog...</div>
                                </div>
                            </div>

                            <!-- 2. LOCAL DOWNLOADED TRACKS VIEW (TOGGLED) -->
                            <div id="music-view-local-container" style="display: none;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                    <label style="margin: 0; color: var(--cyan); font-weight: 700; font-size: 11px; letter-spacing: 0.5px;">
                                        Available Local Music Tracks (<span id="music-track-count">0</span>)
                                    </label>
                                    <span style="font-size: 10px; color: var(--text-muted);">Stored locally in assets/music/</span>
                                </div>

                                <!-- Full Interactive Local Music List -->
                                <div class="music-list-container" id="music-tracks-list">
                                    <div style="color: var(--text-muted); padding: 12px; text-align: center; font-size: 11px;">Loading music library...</div>
                                </div>
                            </div>

                            <!-- 3. EXTENDED ONLINE SEARCH (ACCORDION / YOUTUBE) -->
                            <details style="margin-top: 14px; background: #0c0c10; border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 10px 12px;">
                                <summary style="font-size: 11px; color: #7dd3fc; font-weight: 700; cursor: pointer; user-select: none;">
                                    Need More Tracks? Search Extended Web & YouTube Royalty-Free Audio
                                </summary>
                                <div style="display: flex; gap: 8px; margin-top: 10px;">
                                    <input type="text" id="music-query" placeholder="e.g. phonk beat, chill lofi, dark trap, cinematic" style="flex: 1; background: #141419; border: 1px solid #27272a; border-radius: 4px; padding: 6px 10px; font-size: 12px; color: #f4f4f5;">
                                    <button class="btn btn-secondary btn-sm" id="btn-search-music" type="button" onclick="searchOnlineMusic()" style="width: auto; padding: 6px 14px;">Search Web</button>
                                </div>
                                <div id="music-results" style="margin-top: 10px; max-height: 180px; overflow-y: auto;"></div>
                            </details>
                        </div>

                        <!-- PANEL 2: SOUND EFFECTS & FOLEY (SFX) -->
                        <div id="audio-panel-sfx" style="display: none;">
                            
                            <!-- SFX Active Status & Auto-Action Tools -->
                            <div style="background: #101016; border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; padding: 12px; margin-bottom: 14px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 8px;">
                                    <div style="display: flex; align-items: center; gap: 8px;">
                                        <span style="font-size: 11px; font-weight: 700; color: #7dd3fc; text-transform: uppercase; letter-spacing: 0.5px;">SFX Stager:</span>
                                        <span id="active-sfx-preview-title" style="font-size: 12px; font-weight: 700; color: #ffffff;">Ready to preview</span>
                                        <span id="sfx-cues-badge" style="font-size: 10px; background: rgba(16, 185, 129, 0.2); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.35); padding: 1px 6px; border-radius: 4px;">0 cues on timeline</span>
                                    </div>
                                    <div style="display: flex; gap: 6px;">
                                        <button class="btn btn-cyan btn-sm" type="button" onclick="autoAddWhooshesToCuts()" style="padding: 4px 10px; font-size: 11px;">
                                            Auto-Add Whooshes to Cuts
                                        </button>
                                        <button class="btn btn-secondary btn-sm" id="btn-toggle-word-sfx" type="button" onclick="toggleWordPopSfx()" style="padding: 4px 10px; font-size: 11px;">
                                            Word Pop SFX: ON
                                        </button>
                                        <button class="btn btn-secondary btn-sm" type="button" onclick="clearTimelineSfx()" style="padding: 4px 10px; font-size: 11px; color: #f87171;">
                                            Clear SFX
                                        </button>
                                    </div>
                                </div>
                                <audio id="sfx-preview-audio" controls style="width: 100%; height: 32px; filter: invert(0.9) hue-rotate(180deg); margin-top: 4px;"></audio>
                            </div>

                            <!-- Search SFX Input -->
                            <div style="display: flex; gap: 8px; margin-bottom: 10px; align-items: center;">
                                <div style="flex: 1; position: relative;">
                                    <input type="text" id="sfx-search-input" placeholder="Search 16 sound effects (whoosh, spray can, boom, pop, vinyl, shutter)..." oninput="handleSfxSearch(this.value)" style="width: 100%; background: #141419; border: 1px solid #27272a; border-radius: 6px; padding: 7px 10px; font-size: 12px; color: #f4f4f5;">
                                </div>
                                <button class="btn btn-secondary btn-sm" type="button" onclick="clearSfxSearch()" style="width: auto; padding: 6px 12px;">Clear</button>
                            </div>

                            <!-- Category Filter Pills -->
                            <div style="display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px;">
                                <button class="filter-pill active" id="pill-sfx-all" type="button" onclick="filterSfxCategory('all')">All SFX (16)</button>
                                <button class="filter-pill" id="pill-sfx-transitions" type="button" onclick="filterSfxCategory('transitions')">Transitions</button>
                                <button class="filter-pill" id="pill-sfx-impacts" type="button" onclick="filterSfxCategory('impacts')">Impacts & Booms</button>
                                <button class="filter-pill" id="pill-sfx-foley" type="button" onclick="filterSfxCategory('foley')">Street Art Foley</button>
                                <button class="filter-pill" id="pill-sfx-pops" type="button" onclick="filterSfxCategory('pops')">Word Pops & Clicks</button>
                                <button class="filter-pill" id="pill-sfx-urban" type="button" onclick="filterSfxCategory('urban')">Urban & Vinyl</button>
                                <button class="filter-pill" id="pill-sfx-camera" type="button" onclick="filterSfxCategory('camera')">Camera & Reveal</button>
                            </div>

                            <!-- SFX List Container -->
                            <div class="music-list-container" id="sfx-catalog-list" style="max-height: 380px;">
                                <div style="color: var(--text-muted); padding: 16px; text-align: center; font-size: 11px;">Loading sound effects...</div>
                            </div>
                        </div>

                    </div>

                    <!-- SUBTAB 4: STYLE & BRANDING -->
                    <div id="subtab-content-style" style="display: none;">
                        
                        <!-- Style Template Card -->
                        <div class="settings-card">
                            <div class="settings-card-header">
                                <div>
                                    <div class="settings-card-title">Editing Style Template</div>
                                    <div class="settings-card-desc">Color grading, micro-contrast, vignette, and pacing curve</div>
                                </div>
                                <span class="badge-pill badge-blue" id="active-style-badge">7 Profiles</span>
                            </div>
                            <div style="margin-top: 10px;">
                                <select id="select-style-template" class="input-control" onchange="updateStyleTemplateDetails(this.value)" style="font-weight: 600; font-size: 11px;"></select>
                            </div>
                            <div id="style-preview-box" style="margin-top: 8px; padding: 9px 12px; background: #0c0c10; border: 1px solid #1c1c22; border-radius: 6px; font-size: 11px; color: #a1a1aa; line-height: 1.45;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 3px;">
                                    <span style="color: #60a5fa; font-weight: 600;" id="style-meta-title">Urban Street Art</span>
                                    <span style="color: #71717a; font-family: ui-monospace, monospace; font-size: 10px;" id="style-meta-asl">ASL: 2.2s • 155 WPM</span>
                                </div>
                                <div style="color: #d4d4d8; font-size: 11px;" id="style-meta-desc">Vivid spray saturation, crisp texture contrast, and dynamic viral pacing</div>
                            </div>
                        </div>

                        <!-- Brand Logo Watermark Section -->
                        <div class="settings-card">
                            <div class="settings-card-header">
                                <div>
                                    <div class="settings-card-title">Brand Watermark / Logo Badge</div>
                                    <div class="settings-card-desc">Overlay custom brand logo on compiled video (off by default)</div>
                                </div>
                                <label class="toggle-switch" title="Toggle Brand Watermark Overlay">
                                    <input type="checkbox" id="chk-watermark" onchange="toggleWatermarkControls()">
                                    <span class="toggle-slider"></span>
                                </label>
                            </div>
                            
                            <div id="watermark-controls-wrap" class="settings-card-body" style="display: none;">
                                
                                <!-- 1. Visual Watermark Badge Preview Box -->
                                <div id="watermark-preview-box" style="display: flex; align-items: center; gap: 12px; background: #0c0c10; border: 1px solid #1c1c22; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px;">
                                    <div style="width: 120px; height: 46px; background: repeating-conic-gradient(#18181f 0% 25%, #0e0e12 0% 50%) 50% / 10px 10px; border: 1px solid #27272a; border-radius: 6px; display: flex; align-items: center; justify-content: center; padding: 4px; overflow: hidden; flex-shrink: 0;">
                                        <img id="watermark-preview-img" src="" alt="Badge Preview" style="max-width: 100%; max-height: 100%; object-fit: contain; opacity: 0; display: none;">
                                    </div>
                                    <div style="flex: 1; min-width: 0;">
                                        <div style="display: flex; align-items: center; gap: 6px;">
                                            <span id="watermark-preview-name" style="font-weight: 700; font-size: 11px; color: #f4f4f5; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">No Watermark</span>
                                            <span class="badge-pill badge-zinc" id="watermark-preview-tag" style="font-size: 9px; padding: 1px 5px;">INACTIVE</span>
                                        </div>
                                        <div id="watermark-preview-meta" style="font-size: 10px; color: #71717a; margin-top: 2px;">
                                            Watermark disabled by default
                                        </div>
                                    </div>
                                    <button type="button" id="btn-del-custom-watermark" onclick="deleteActiveCustomWatermark()" title="Delete this custom watermark" style="display: none; background: #271418; border: 1px solid rgba(239, 68, 68, 0.4); color: #f87171; border-radius: 4px; padding: 3px 8px; font-size: 10px; cursor: pointer; flex-shrink: 0;">
                                        Delete
                                    </button>
                                </div>

                                <div class="field" style="margin-bottom: 8px;">
                                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 3px;">
                                        <label style="font-size: 10px; color: #a1a1aa; margin-bottom: 0;">Logo Badge Variant:</label>
                                        <button type="button" class="btn btn-secondary btn-sm" onclick="toggleCustomWatermarkForm()" style="padding: 2px 8px; font-size: 10px; border-color: #3f3f46;">
                                            + Upload Custom Logo
                                        </button>
                                    </div>
                                    <select id="select-watermark" class="input-control" style="width: 100%; font-size: 11px;" onchange="updateWatermarkSettings()"></select>
                                </div>

                                <!-- Expandable Custom Watermark Upload Form -->
                                <div id="custom-watermark-upload-form" style="display: none; background: #0c0c10; border: 1px solid #27272a; border-radius: 6px; padding: 10px 12px; margin-bottom: 10px;">
                                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                        <span style="font-size: 11px; font-weight: 700; color: #f4f4f5;">Upload Custom Watermark / Logo</span>
                                        <span style="font-size: 10px; color: #71717a;">PNG (alpha), JPG, WEBP</span>
                                    </div>
                                    <div style="display: flex; flex-direction: column; gap: 8px;">
                                        <div>
                                            <label style="font-size: 10px; color: #a1a1aa; margin-bottom: 2px;">Logo Display Name:</label>
                                            <input type="text" id="input-custom-watermark-name" placeholder="e.g. My Studio Watermark, Underground Tag" style="padding: 6px 8px; font-size: 11px;">
                                        </div>
                                        <div>
                                            <label style="font-size: 10px; color: #a1a1aa; margin-bottom: 2px;">Select Image File:</label>
                                            <input type="file" id="input-custom-watermark-file" accept="image/png,image/jpeg,image/webp" style="padding: 4px; font-size: 11px;">
                                        </div>
                                        <div style="display: flex; justify-content: flex-end; gap: 6px; margin-top: 4px;">
                                            <button type="button" class="btn btn-secondary btn-sm" onclick="toggleCustomWatermarkForm()" style="font-size: 10px; padding: 4px 10px;">Cancel</button>
                                            <button type="button" class="btn btn-cyan btn-sm" id="btn-submit-custom-watermark" onclick="submitCustomWatermark()" style="font-size: 10px; padding: 4px 12px;">Upload & Apply</button>
                                        </div>
                                        <div id="custom-watermark-status" style="font-size: 10px; color: #71717a;"></div>
                                    </div>
                                </div>

                                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 8px;">
                                    <div>
                                        <label style="font-size: 10px; color: #a1a1aa; margin-bottom: 3px;">Placement Anchor:</label>
                                        <select id="select-watermark-pos" class="input-control" style="width: 100%; font-size: 11px;" onchange="updateWatermarkSettings()">
                                            <option value="top_right" selected>Top Right (44px)</option>
                                            <option value="top_left">Top Left (44px)</option>
                                            <option value="bottom_right">Bottom Right (240px)</option>
                                            <option value="bottom_left">Bottom Left (240px)</option>
                                        </select>
                                    </div>
                                    <div>
                                        <label style="font-size: 10px; color: #a1a1aa; margin-bottom: 3px;">Display Size:</label>
                                        <select id="select-watermark-size" class="input-control" style="width: 100%; font-size: 11px;" onchange="updateWatermarkSettings()">
                                            <option value="280" selected>Standard (280px)</option>
                                            <option value="220">Compact (220px)</option>
                                            <option value="340">Bold Large (340px)</option>
                                        </select>
                                    </div>
                                </div>

                                <!-- 2. Motion & AI Behavior (Static, Drift, Corner Hop, AI Adaptive) -->
                                <div>
                                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 3px;">
                                        <label style="font-size: 10px; color: #a1a1aa; margin-bottom: 0;">Motion & AI Behavior:</label>
                                        <span class="badge-pill badge-green" id="watermark-motion-badge" style="font-size: 9px; padding: 1px 5px;">AI DYNAMIC</span>
                                    </div>
                                    <select id="select-watermark-motion" class="input-control" style="width: 100%; font-size: 11px;" onchange="updateWatermarkSettings()">
                                        <option value="fade_in" selected>Smooth Fade-In & Hold (Website Brand Reveal)</option>
                                        <option value="ai_adaptive">AI Auto-Adaptive (Drift & Cut-Aware Corner Hop)</option>
                                        <option value="static">Static (Continuous Fixed Corner)</option>
                                        <option value="drift">Subtle Motion (Organic Cinematic Drift)</option>
                                        <option value="interval_hop">Moving Every Few Frames (Periodic 5s Corner Hop)</option>
                                        <option value="pulse_reveal">Smooth Fade Lifecycle (Fade In & End Out)</option>
                                    </select>
                                    <div id="watermark-motion-hint" style="font-size: 10px; color: #71717a; margin-top: 4px; line-height: 1.35;">
                                        AI dynamically shifts corner position and drifts across shots to avoid covering faces or captions.
                                    </div>
                                </div>

                            </div>
                        </div>

                        <!-- Audio Stem Separation & Detection Config -->
                        <div class="settings-card">
                            <div class="settings-card-header" style="margin-bottom: 10px;">
                                <div>
                                    <div style="display: flex; align-items: center; gap: 6px;">
                                        <span class="settings-card-title">AI Dialogue / Music Separation</span>
                                        <span class="badge-pill badge-cyan">HDEMUCS AI</span>
                                    </div>
                                    <div class="settings-card-desc">Separates clean spoken dialogue from baked-in footage music, discards the old underscore, and mixes your soundtrack cleanly underneath.</div>
                                </div>
                                <label class="toggle-switch" title="Toggle AI Vocal/Music Stem Separation">
                                    <input type="checkbox" id="chk-separate-stems" checked>
                                    <span class="toggle-slider"></span>
                                </label>
                            </div>
                            <div class="settings-card-header" style="padding-top: 8px; border-top: 1px solid #1e1e26;">
                                <div>
                                    <div style="display: flex; align-items: center; gap: 6px;">
                                        <span class="settings-card-title">Skip Music if Footage Overloaded</span>
                                        <span class="badge-pill badge-green">AI Guard</span>
                                    </div>
                                    <div class="settings-card-desc">Optional: suppresses your Track A1 music if non-separated raw footage audio exceeds -10.5dB.</div>
                                </div>
                                <label class="toggle-switch" title="Toggle Smart Audio Detection">
                                    <input type="checkbox" id="chk-auto-music-detect">
                                    <span class="toggle-slider"></span>
                                </label>
                            </div>
                        </div>

                        <!-- Transitions & Pacing Card -->
                        <div class="settings-card">
                            <div class="settings-card-title" style="margin-bottom: 2px;">Transitions & Polish</div>
                            <div class="settings-card-desc" style="margin-bottom: 8px;">Hook intro effects and audio/video boundary smoothing</div>

                            <div class="settings-row">
                                <div>
                                    <div class="settings-row-label">Cinematic Blur-In Intro</div>
                                    <div class="settings-row-desc">0.45s atmospheric boxblur opening for viewer retention</div>
                                </div>
                                <label class="toggle-switch" title="Toggle Blur-In Intro">
                                    <input type="checkbox" id="chk-blur" checked>
                                    <span class="toggle-slider"></span>
                                </label>
                            </div>

                            <div class="settings-row">
                                <div>
                                    <div class="settings-row-label">Smooth Audio & Video Fades</div>
                                    <div class="settings-row-desc">Studio-grade fade-in at start and fade-out at tail</div>
                                </div>
                                <label class="toggle-switch" title="Toggle Fades">
                                    <input type="checkbox" id="chk-fades" checked>
                                    <span class="toggle-slider"></span>
                                </label>
                            </div>
                        </div>

                    </div>

                </div>

                <!-- Right Panel: Dual 9:16 Video Player with Live Subtitle Overlay & Diagnostics -->
                <div class="panel">
                    <div class="panel-header">
                        <span>Preview & Local AI Insights</span>
                        <span id="player-label" style="font-size: 11px; color: var(--cyan); font-family: ui-monospace, monospace; max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">9:16 VERTICAL</span>
                    </div>

                    <!-- Chetan Verma (@chetanverma16) Floating Dock Video Player -->
                    <div class="cv-video-player-root" id="cv-video-player-container">
                        <div class="cv-video-viewport" id="cv-player-viewport" onmouseenter="handlePlayerMouseMove()" onmousemove="handlePlayerMouseMove()" onmouseleave="handlePlayerMouseLeave()" onclick="togglePlayTimeline()">

                            <!-- Empty State placeholder when no clips or media loaded -->
                            <div id="player-empty-state" style="display: flex; flex-direction: column; align-items: center; justify-content: center; width: 100%; height: 100%; color: var(--text-muted); text-align: center; padding: 20px; user-select: none;">
                                <div style="font-size: 26px; font-weight: 700; opacity: 0.25; letter-spacing: 2px; margin-bottom: 6px;">[ 9:16 ]</div>
                                <div style="font-size: 13px; font-weight: 600; color: #a1a1aa;">No Video / Image Loaded</div>
                                <div style="font-size: 11px; color: #71717a; margin-top: 4px;">Click "+ Add" on clips in Media Bin or run AI Auto-Edit.</div>
                            </div>

                            <video id="player" playsinline preload="auto" style="display: none; width: 100%; height: 100%; object-fit: cover; pointer-events: none;"></video>
                            <img id="player-img" style="display: none; width: 100%; height: 100%; object-fit: cover; background: #000; pointer-events: none;" src="" alt="Photo preview">
                            
                            <!-- Live Subtitle Overlay on Video Player -->
                            <div class="player-subtitle-overlay sub-pos-bottom" id="player-sub-overlay" style="display: none;"></div>

                            <!-- Live Watermark Overlay on Video Player -->
                            <div id="player-watermark-overlay" style="display: none; position: absolute; top: 16px; right: 16px; z-index: 20; pointer-events: none; transition: all 0.35s cubic-bezier(0.16, 1, 0.3, 1);">
                                <img id="player-watermark-img" src="" alt="Watermark overlay" style="width: 78px; height: auto; opacity: 0; filter: drop-shadow(0 2px 6px rgba(0,0,0,0.7)); display: none;">
                            </div>

                            <!-- Center Big Glass Play/Pause Button (@chetanverma16) -->
                            <button class="cv-big-play-btn" id="cv-big-play" type="button" onclick="event.stopPropagation(); togglePlayTimeline();" title="Play / Pause">
                                <svg id="cv-big-icon-play" width="22" height="22" viewBox="0 0 24 24" fill="currentColor">
                                    <polygon points="6 3 20 12 6 21 6 3"></polygon>
                                </svg>
                                <svg id="cv-big-icon-pause" width="22" height="22" viewBox="0 0 24 24" fill="currentColor" style="display:none;">
                                    <rect x="6" y="4" width="4" height="16"></rect>
                                    <rect x="14" y="4" width="4" height="16"></rect>
                                </svg>
                            </button>

                            <!-- Floating Glassmorphic Dock (@chetanverma16 2-Row Layout) -->
                            <div class="cv-floating-dock" id="cv-controls-dock" onclick="event.stopPropagation()">
                                <!-- Row 1: Time, Fluid Full-Width Scrubber Track, Duration -->
                                <div class="cv-dock-row-1">
                                    <span class="cv-time-cur" id="player-time-cur">00:00</span>
                                    <div class="cv-scrubber-wrap" id="cv-scrubber-track" onmousedown="startScrubbing(event)" onmousemove="updateScrubTooltip(event)" onmouseleave="hideScrubTooltip()">
                                        <div class="cv-scrubber-bg">
                                            <div class="cv-scrubber-progress" id="cv-scrubber-fill" style="width: 0%;"></div>
                                            <div class="cv-scrubber-thumb" id="cv-scrubber-thumb" style="left: 0%;"></div>
                                        </div>
                                        <div class="cv-scrubber-tooltip" id="cv-scrubber-tooltip">00:00</div>
                                    </div>
                                    <span class="cv-time-dur" id="player-time-dur">00:00</span>
                                </div>

                                <!-- Row 2: Play/Pause, Mute & Volume Slider, Speed Pills, Frame Expand -->
                                <div class="cv-dock-row-2">
                                    <div class="cv-dock-left">
                                        <button class="cv-dock-btn" type="button" onclick="togglePlayTimeline()" id="cv-btn-play-toggle" title="Play / Pause (Space)">
                                            <svg id="cv-icon-play" width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                                                <polygon points="6 3 20 12 6 21 6 3"></polygon>
                                            </svg>
                                            <svg id="cv-icon-pause" width="14" height="14" viewBox="0 0 24 24" fill="currentColor" style="display:none;">
                                                <rect x="6" y="4" width="4" height="16"></rect>
                                                <rect x="14" y="4" width="4" height="16"></rect>
                                            </svg>
                                        </button>

                                        <button class="cv-dock-btn" type="button" onclick="toggleMute()" id="cv-btn-mute" title="Mute / Unmute">
                                            <svg id="cv-icon-vol" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                                <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                                                <path d="M19.07 4.93a10 10 0 0 1 0 14.14M15.54 8.46a5 5 0 0 1 0 7.07"></path>
                                            </svg>
                                            <svg id="cv-icon-muted" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="display:none;">
                                                <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                                                <line x1="23" y1="9" x2="17" y2="15"></line>
                                                <line x1="17" y1="9" x2="23" y2="15"></line>
                                            </svg>
                                        </button>

                                        <div class="cv-vol-slider-wrap">
                                            <input type="range" id="cv-vol-slider" min="0" max="1" step="0.05" value="1" oninput="setPlayerVolume(this.value)" title="Volume">
                                        </div>
                                    </div>

                                    <div class="cv-dock-right">
                                        <div class="cv-speed-group">
                                            <button class="cv-speed-btn" type="button" onclick="setPlaybackSpeed(0.5)" id="speed-btn-05">0.5x</button>
                                            <button class="cv-speed-btn active" type="button" onclick="setPlaybackSpeed(1.0)" id="speed-btn-10">1x</button>
                                            <button class="cv-speed-btn" type="button" onclick="setPlaybackSpeed(1.5)" id="speed-btn-15">1.5x</button>
                                            <button class="cv-speed-btn" type="button" onclick="setPlaybackSpeed(2.0)" id="speed-btn-20">2x</button>
                                        </div>

                                        <button class="cv-dock-btn" type="button" id="cv-btn-download" style="display:none;" title="Download Rendered Video (MP4)">
                                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                                                <polyline points="7 10 12 15 17 10"></polyline>
                                                <line x1="12" y1="15" x2="12" y2="3"></line>
                                            </svg>
                                        </button>
                                        <button class="cv-dock-btn" type="button" onclick="togglePlayerFrameMode()" id="cv-btn-expand" title="Toggle Frame Width">
                                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                                <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"></path>
                                            </svg>
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>

                    <div class="ai-block">
                        <div class="ai-metric-row">
                            <span>LOCAL AI HOOK (CINECUT 3B)</span>
                            <span class="ai-score" id="diag-score">RETENTION: -- / 100</span>
                        </div>
                        <div id="diag-hook" style="font-weight: 600; color: var(--text); margin-bottom: 6px;">"No video analyzed yet"</div>
                        <div style="font-size: 11px; color: var(--text-muted); border-top: 1px solid var(--border); padding-top: 6px;">
                            <span>Reasoning: </span><span id="diag-reason" style="color: #a1a1aa;">Add footage to timeline to generate AI hook and retention analysis.</span>
                        </div>
                        <button class="btn btn-secondary btn-sm" id="btn-run-director" onclick="runAiDirector()" style="width: 100%; margin-top: 8px;">Run Local AI Director (CineCut 3B)</button>
                    </div>

                    <div class="field">
                        <label>Synthesized Caption & Viral Hashtags</label>
                        <textarea id="diag-caption" readonly style="color: var(--text-muted);" placeholder="Captions and viral hashtags will generate after AI analysis..."></textarea>
                    </div>

                    <button class="btn btn-secondary" onclick="transferToFleet()">
                        Transfer Output to Device Farm Fleet ->
                    </button>
                    <button type="button" class="btn" onclick="openAddToQueueModal()" style="width: 100%; margin-top: 8px; justify-content: center; align-items: center; gap: 8px; background: #2563eb; color: #ffffff; font-weight: 700; border: none; padding: 10px 16px; border-radius: 6px;">
                        Queue Video for APK Fleet Auto-Posting
                    </button>
                    <a id="btn-download-rendered" class="btn" href="#" download="" style="display:none; width: 100%; margin-top: 8px; justify-content: center; align-items: center; gap: 8px; background: #059669; border: 1px solid #10b981; color: #ffffff; font-weight: 700; text-decoration: none; padding: 10px 16px; border-radius: 6px;">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                        Download Rendered Video (MP4)
                    </a>

                    <!-- FLEET POSTING QUEUE PANEL (EDITOR VIEW) -->
                    <div class="ai-block" style="margin-top: 14px; background: #0c0c0e; border: 1px solid #27272a; padding: 12px; border-radius: 8px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                            <span style="font-size: 11px; font-weight: 700; text-transform: uppercase; color: #e4e4e7; letter-spacing: 0.5px;">Fleet Posting Queue</span>
                            <span id="queue-count-badge" style="font-size: 10px; font-weight: 700; background: #1e1b4b; color: #a5b4fc; padding: 2px 8px; border-radius: 4px; border: 1px solid #4338ca;">0 PENDING</span>
                        </div>
                        <div id="queue-items-container" style="max-height: 180px; overflow-y: auto; font-size: 11px; margin-bottom: 8px; display: flex; flex-direction: column; gap: 6px;">
                            <div style="color: #71717a; text-align: center; padding: 12px 0;">No videos queued yet. Click "Queue Video" to add.</div>
                        </div>
                        <div style="display: flex; gap: 6px; flex-wrap: wrap;">
                            <button type="button" class="btn btn-sm" onclick="dispatchNextQueueItem()" style="flex: 1; min-width: 100px; background: #10b981; border: none; color: #ffffff; font-size: 11px; font-weight: 600;">Dispatch Next</button>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="autoDispatchQueue()" style="flex: 1; min-width: 100px; font-size: 11px;">Auto-Post All</button>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="clearPostingQueue()" style="color: var(--red); font-size: 11px;" title="Clear finished items">Clear</button>
                        </div>
                    </div>
                </div>

            </div>

            <!-- LOWER PANEL: THE FULL NLE MULTI-TRACK TIMELINE & INSPECTOR -->
            <div class="timeline-panel">
                
                <!-- SELECTED CLIP INSPECTOR (iMovie-Style Controls) -->
                <div class="clip-inspector" id="clip-inspector">
                    <div class="inspector-info">
                        <span id="insp-type-pill" class="insp-badge" style="display: none;"></span>
                        <span class="inspector-title" id="insp-title">Timeline empty. Add media or run AI Auto-Edit below.</span>
                    </div>

                    <div class="inspector-controls">
                        <!-- Controls for Video -->
                        <div id="insp-video-controls" style="display: flex; align-items: center; gap: 10px;">
                            <div class="inspector-input-group">
                                <span>Start:</span>
                                <input type="number" id="insp-trim-start" min="0" step="0.1" value="0.0" oninput="updateSelectedClipStart(this.value)">
                                <span>s</span>
                            </div>
                            <div class="inspector-input-group">
                                <span>End:</span>
                                <input type="number" id="insp-trim-end" min="0.3" step="0.1" value="6.0" oninput="updateSelectedClipEnd(this.value)">
                                <span>s</span>
                            </div>
                            <div class="inspector-input-group">
                                <span>Duration:</span>
                                <input type="number" id="insp-clip-dur" min="0.3" step="0.1" value="6.0" oninput="updateSelectedClipDur(this.value)">
                                <span>s</span>
                                <span id="insp-source-dur-hint" style="font-size: 11px; color: #94a3b8; font-weight: 600; margin-left: 4px;"></span>
                            </div>
                            <div class="inspector-input-group">
                                <span>Speed:</span>
                                <select id="insp-speed" style="width: 60px; padding: 3px 6px;" onchange="updateSelectedClipSpeed()">
                                    <option value="0.5">0.5x</option>
                                    <option value="1.0" selected>1.0x</option>
                                    <option value="1.5">1.5x</option>
                                    <option value="2.0">2.0x</option>
                                </select>
                            </div>
                            <div class="inspector-input-group" title="Target-aware 1080p zoom & reframing for 9:16 vertical short form content">
                                <span style="color: #38bdf8; font-weight: 700;">Target Reframe:</span>
                                <select id="insp-reframe" style="padding: 3px 6px; font-size: 11px; background: #18181b; color: #f4f4f5; border: 1px solid #3f3f46; border-radius: 4px;" onchange="updateSelectedClipReframe(this.value)">
                                    <option value="smart_auto" selected>Smart Auto (AI Subject Focus)</option>
                                    <option value="center">Center Target (1080p Fill)</option>
                                    <option value="left">Left Target (Focus Left)</option>
                                    <option value="right">Right Target (Focus Right)</option>
                                    <option value="fit_blur">Fit Wide (Ambient Blur)</option>
                                </select>
                            </div>
                            <div class="inspector-input-group" title="Zoom in on the target for high-retention short form pacing">
                                <span style="color: #38bdf8; font-weight: 700;">Zoom:</span>
                                <select id="insp-zoom" style="padding: 3px 6px; font-size: 11px; background: #18181b; color: #f4f4f5; border: 1px solid #3f3f46; border-radius: 4px;" onchange="updateSelectedClipZoom(this.value)">
                                    <option value="1.0" selected>1.0x (Standard Fill)</option>
                                    <option value="1.15">1.15x (Punch-In)</option>
                                    <option value="1.30">1.30x (Close-Up Focus)</option>
                                    <option value="push_in">Dynamic Push-In (Retention)</option>
                                </select>
                            </div>
                            <div class="inspector-input-group" title="Clip Role for AI Sequencing and Music Ducking">
                                <span style="color: #a855f7; font-weight: 700;">Role:</span>
                                <select id="insp-video-role" style="padding: 3px 6px; font-size: 11px; background: #18181b; color: #f4f4f5; border: 1px solid #3f3f46; border-radius: 4px;" onchange="updateSelectedClipRole(this.value)">
                                    <option value="body">Body (Action)</option>
                                    <option value="intro_splash">Intro Splash</option>
                                    <option value="outro_splash">Outro CTA</option>
                                </select>
                            </div>
                        </div>

                        <!-- Controls for Image -->
                        <div id="insp-image-controls" style="display: none; align-items: center; gap: 10px;">
                            <div class="inspector-input-group">
                                <span>Duration:</span>
                                <input type="range" id="insp-img-slider" min="0.5" max="30" step="0.5" value="3.0" oninput="updateImageDuration(this.value)" style="width: 90px;">
                                <input type="number" id="insp-img-num" min="0.5" max="30" step="0.5" value="3.0" oninput="updateImageDuration(this.value)" style="width: 55px; padding: 3px 6px;">
                                <span>s</span>
                            </div>
                            <label class="checkbox-label" style="display: flex; align-items: center; gap: 4px; font-size: 11px; cursor: pointer;">
                                <input type="checkbox" id="insp-ken-burns" checked onchange="updateKenBurns(this.checked)">
                                <span>Ken Burns Motion</span>
                            </label>
                            <div class="inspector-input-group" title="Image Role for AI Sequencing and Music Ducking">
                                <span style="color: #a855f7; font-weight: 700;">Role:</span>
                                <select id="insp-image-role" style="padding: 3px 6px; font-size: 11px; background: #18181b; color: #f4f4f5; border: 1px solid #3f3f46; border-radius: 4px;" onchange="updateSelectedClipRole(this.value)">
                                    <option value="body">Body (Photo)</option>
                                    <option value="intro_splash">Intro Splash</option>
                                    <option value="outro_splash">Outro CTA</option>
                                </select>
                            </div>
                        </div>

                        <!-- Controls for Music (Track A1) -->
                        <div id="insp-music-controls" style="display: none; align-items: center; gap: 10px;">
                            <div class="inspector-input-group">
                                <span>Start:</span>
                                <input type="number" id="insp-music-start" min="0" step="0.1" value="0.0" oninput="updateMusicStartFromInspector(this.value)" style="width: 55px; padding: 3px 6px;">
                                <span>s</span>
                            </div>
                            <div class="inspector-input-group">
                                <span>Duration:</span>
                                <input type="number" id="insp-music-dur" min="1.0" step="0.1" value="10.0" oninput="updateMusicDurFromInspector(this.value)" style="width: 55px; padding: 3px 6px;">
                                <span>s</span>
                            </div>
                            <button class="btn btn-secondary btn-sm" onclick="fitMusicToTimeline()">Fit to Video Duration</button>
                            <button class="btn btn-secondary btn-sm" onclick="deleteSelectedTimelineItem()" style="color: var(--red);" title="Remove music from timeline (Shortcut: Del)">Delete Music (Del)</button>
                        </div>

                        <!-- Controls for Blur Intro (Track O1) -->
                        <div id="insp-blur-controls" style="display: none; align-items: center; gap: 10px;">
                            <div class="inspector-input-group">
                                <span>Blur Duration:</span>
                                <input type="number" id="insp-blur-dur" min="0.1" max="5.0" step="0.05" value="0.45" oninput="updateBlurDurFromInspector(this.value)" style="width: 60px; padding: 3px 6px;">
                                <span>s</span>
                            </div>
                            <button class="btn btn-secondary btn-sm" onclick="switchSubTab('style')">Open Style Settings</button>
                            <button class="btn btn-secondary btn-sm" onclick="deleteSelectedTimelineItem()" style="color: var(--red);" title="Remove blur effect (Shortcut: Del)">Delete Blur-In (Del)</button>
                        </div>

                        <!-- Action Buttons -->
                        <div style="display: flex; gap: 6px; margin-left: 10px;" id="insp-actions">
                            <button class="btn btn-secondary btn-sm" onclick="splitSelectedClipAtPlayhead()" title="Cut / Split clip at playhead (Shortcut: S)">Cut / Split</button>
                            <button class="btn btn-secondary btn-sm" onclick="duplicateSelectedClip()" title="Duplicate clip">Clone</button>
                            <button class="btn btn-secondary btn-sm" onclick="moveSelectedClip(-1)" title="Move clip earlier">&larr;</button>
                            <button class="btn btn-secondary btn-sm" onclick="moveSelectedClip(1)" title="Move clip later">&rarr;</button>
                            <button class="btn btn-secondary btn-sm" onclick="deleteSelectedTimelineItem()" style="color: var(--red);" title="Remove clip from timeline (Shortcut: Del)">Delete Clip (Del)</button>
                        </div>
                    </div>
                </div>

                <!-- Timeline Transport & Tools -->
                <div class="timeline-toolbar">
                    <div class="timeline-transport">
                        <button class="btn btn-secondary btn-sm" onclick="rewindTimeline()">|&lt; 0:00</button>
                        <button class="btn btn-secondary btn-sm" id="btn-play-pause" onclick="togglePlayTimeline()">Play (Space)</button>
                        <div class="timecode-display" id="timeline-timecode">00:00.0</div>
                    </div>

                    <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap;">
                        <!-- Target Video Duration Pills -->
                        <div class="ai-duration-selector" title="Select target duration for AI auto-edit">
                            <span class="dur-label">Target:</span>
                            <button type="button" class="btn-dur-pill" id="dur-pill-15" onclick="setAiTargetDuration(15)">15s</button>
                            <button type="button" class="btn-dur-pill active" id="dur-pill-30" onclick="setAiTargetDuration(30)">30s</button>
                            <button type="button" class="btn-dur-pill" id="dur-pill-60" onclick="setAiTargetDuration(60)">60s</button>
                            <button type="button" class="btn-dur-pill" id="dur-pill-custom" onclick="openAiSettingsModal()">Custom</button>
                        </div>

                        <!-- AI Auto-Edit Action Button with dynamic duration badge -->
                        <button class="btn btn-ai-action btn-sm" id="btn-ai-auto-edit" onclick="triggerAiAutoEdit()" title="Run Local AI Director to auto-cut clips, pace Ken Burns, duck audio, and generate hooks">
                            AI Auto-Edit Timeline (30s)
                        </button>

                        <!-- Settings Modal Trigger -->
                        <button class="btn btn-secondary btn-sm" id="btn-ai-settings-open" onclick="openAiSettingsModal()" title="Configure AI Auto-Edit Settings: Duration, Pacing Mode, Media Bin Filling, Ken Burns, Ducking">
                            AI Settings...
                        </button>

                        <span style="font-size: 11px; color: var(--text-muted); margin-left: 4px;">Scale:</span>
                        <button class="btn btn-secondary btn-sm" onclick="zoomTimeline(-6)">-</button>
                        <button class="btn btn-secondary btn-sm" onclick="zoomTimeline(6)">+</button>
                        <button class="btn btn-secondary btn-sm" onclick="clearTimeline()" title="Clear all clips from timeline">Clear</button>
                        <span id="timeline-summary" style="font-size: 11px; color: #e4e4e7; margin-left: 8px; font-family: ui-monospace, monospace; font-weight: 600;">0 clips • 0.0s total</span>
                    </div>

                    <div style="min-width: 220px;">
                        <button class="btn btn-cyan" id="btn-compile" onclick="compileTimeline()" style="background: #2563eb; color: #ffffff; font-weight: 600; border: 1px solid #3b82f6; border-radius: 6px; box-shadow: none;">
                            Compile & Render Timeline
                        </button>
                    </div>
                </div>

                <!-- Timeline Tracks Viewport -->
                <div class="timeline-viewport" id="timeline-viewport" onclick="seekTimelineFromClick(event)">
                    
                    <!-- Playhead needle -->
                    <div class="timeline-playhead" id="timeline-playhead" style="left: 110px;">
                        <div class="playhead-handle" onmousedown="startDragPlayhead(event)"></div>
                    </div>

                    <!-- Ruler -->
                    <div class="timeline-ruler" id="timeline-ruler"></div>

                    <!-- Track 1: V1 Video & Photo Storyline -->
                    <div class="track-row" id="track-v1">
                        <div class="track-header">
                            <span>TRACK V1</span>
                            <span style="font-size: 9px; color: var(--cyan);">Footages & Photos</span>
                        </div>
                        <div class="track-lane" id="lane-v1" ondragover="onLaneDragOver(event)" ondragleave="onLaneDragLeave(event)" ondrop="onLaneDrop(event)"></div>
                    </div>

                    <!-- Track 2: A1 Music Track -->
                    <div class="track-row" id="track-a1">
                        <div class="track-header">
                            <span>TRACK A1</span>
                            <span style="font-size: 9px; color: var(--green);">Music (Ducked)</span>
                        </div>
                        <div class="track-lane" id="lane-a1">
                            <div id="tl-music-empty" style="display: none; align-items: center; padding-left: 14px; font-size: 11px; color: var(--text-muted); height: 100%;">No background music assigned (or timeline empty)</div>
                            <div class="tl-music-block" id="tl-music-item" onclick="selectTrackBlock('music')">
                                <div class="tl-trim-handle handle-left" title="Drag to adjust music start" onmousedown="startTrimMusic(event, 'left')">
                                    <div class="handle-bar"></div>
                                </div>
                                <div class="tl-waveform-sim"></div>
                                <div style="display: flex; align-items: center; justify-content: space-between; width: 100%; z-index: 2; pointer-events: none; padding: 0 4px;">
                                    <span class="tl-music-title" id="tl-music-title">lofi_chill_vibe.mp3</span>
                                    <span class="tl-music-duck-badge" id="tl-music-dur-badge">Auto-Ducked Under Speech</span>
                                </div>
                                <div class="tl-trim-handle handle-right" title="Drag to lengthen or shorten music duration" onmousedown="startTrimMusic(event, 'right')">
                                    <div class="handle-bar"></div>
                                </div>
                            </div>
                        </div>
                    </div>

                    <!-- Track 3: O1 Overlays & Subtitles -->
                    <div class="track-row" id="track-o1">
                        <div class="track-header">
                            <span>TRACK O1</span>
                            <span style="font-size: 9px; color: #c084fc;">AI Overlays</span>
                        </div>
                        <div class="track-lane" id="lane-o1">
                            <div id="tl-overlay-empty" style="display: none; align-items: center; padding-left: 14px; font-size: 11px; color: var(--text-muted); height: 100%;">No overlays active</div>
                            <div class="tl-overlay-block" id="tl-blur-item" onclick="selectTrackBlock('blur')" style="width: 120px;">
                                <span id="tl-blur-label">Blur-In (0.45s)</span>
                                <div class="tl-trim-handle handle-right" title="Drag to adjust blur duration" onmousedown="startTrimBlur(event)">
                                    <div class="handle-bar"></div>
                                </div>
                            </div>
                            <div class="tl-overlay-block" id="tl-caption-block" onclick="selectTrackBlock('captions')" style="flex: 1;">
                                <div class="tl-trim-handle handle-left" title="Drag to adjust caption start" onmousedown="startTrimCaptions(event, 'left')">
                                    <div class="handle-bar"></div>
                                </div>
                                <span id="tl-caption-label">Dynamic Auto-Captions (Top Placement)</span>
                                <div class="tl-trim-handle handle-right" title="Drag to adjust caption end" onmousedown="startTrimCaptions(event, 'right')">
                                    <div class="handle-bar"></div>
                                </div>
                            </div>
                            <div class="tl-overlay-block" id="tl-watermark-item" onclick="selectTrackBlock('watermark')" style="width: 130px;">
                                <span>Watermark Logo</span>
                            </div>
                        </div>
                    </div>

                </div>

            </div>

        </div>

        <!-- VIEW 2: DEVICE FLEET -->
        <div id="view-farm" style="display: none;">
            
            <!-- APK DOWNLOAD & AUTO-CONNECT BANNER -->
            <div class="panel" style="margin-bottom: 20px; border-left: 3px solid #10b981;">
                <div style="display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 20px;">
                    <div style="flex: 1; min-width: 320px;">
                        <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 8px; flex-wrap: wrap;">
                            <span style="font-size: 15px; font-weight: 700; color: #f4f4f5; text-transform: uppercase; letter-spacing: 0.5px;">SlumArt Android Fleet Agent APK</span>
                            <span style="font-size: 10px; font-weight: 700; background: #064e3b; color: #34d399; padding: 2px 8px; border-radius: 4px; border: 1px solid #059669;">v2.0 READY</span>
                            <span id="tunnel-badge" style="font-size: 10px; font-weight: 700; background: #18181b; color: #a1a1aa; padding: 2px 8px; border-radius: 4px; border: 1px solid #27272a;">LOCAL WIFI ONLY</span>
                            <span style="font-size: 11px; color: #71717a;" id="apk-size-label">2.1 MB</span>
                        </div>
                        <p style="font-size: 12px; color: #a1a1aa; margin-bottom: 14px; line-height: 1.6;">
                            Install this agent on any Android phone (Android 8 through 14) for autonomous social media dispatching across Instagram (Reels/Stories/DMs), WhatsApp (Messages/Status), X/Twitter, LinkedIn, and YouTube Shorts. <b>Pre-configured to auto-connect directly to this server on startup with zero configuration required.</b>
                        </p>

                        <!-- WORLDWIDE PUBLIC TUNNEL CONTROLS -->
                        <div style="background: #121215; border: 1px solid #27272a; border-radius: 8px; padding: 12px; margin-bottom: 16px;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 8px;">
                                <div style="display: flex; align-items: center; gap: 6px;">
                                    <span id="tunnel-dot" style="display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #71717a;"></span>
                                    <span style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; color: #e4e4e7;">Worldwide Remote Connection (Cloudflare Tunnel)</span>
                                </div>
                                <div style="display: flex; gap: 6px;" id="tunnel-btn-wrap">
                                    <button type="button" class="btn" id="btn-tunnel-toggle" onclick="togglePublicTunnel()" style="width: auto; padding: 5px 12px; font-size: 11px; background: #2563eb; border: none;">
                                        Connect Public Tunnel
                                    </button>
                                    <button type="button" class="btn" id="btn-tunnel-restart" onclick="restartPublicTunnel()" style="width: auto; padding: 5px 12px; font-size: 11px; background: #27272a; border: 1px solid #3f3f46; display: none;">
                                        Generate New Link
                                    </button>
                                </div>
                            </div>
                            <div style="font-size: 11px; color: #a1a1aa; line-height: 1.4;" id="tunnel-status-text">
                                Public tunnel offline. Devices must be on the same local WiFi. Click "Connect Public Tunnel" to safely enable worldwide remote connectivity over 4G/5G mobile networks.
                            </div>
                        </div>

                        <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 14px;">
                            <a id="btn-download-apk-link" href="/download/SlumArtFleetAgent.apk" download class="btn" style="width: auto; padding: 9px 20px; font-size: 12px; font-weight: 600; background: #10b981; border: none; text-decoration: none; display: inline-flex; align-items: center; gap: 8px;">
                                Download SlumArtFleetAgent.apk
                            </a>
                            <a href="/instructions" target="_blank" class="btn" style="width: auto; padding: 9px 18px; font-size: 12px; font-weight: 600; background: #6366f1; border: none; text-decoration: none; color: #ffffff; display: inline-flex; align-items: center; gap: 8px;">
                                Volunteer Setup Guide (Screenshots &amp; Steps)
                            </a>
                            <button type="button" class="btn" onclick="copyApkDownloadLink()" style="width: auto; padding: 9px 16px; font-size: 12px; background: #27272a; border: 1px solid #3f3f46; color: #f4f4f5;">
                                Copy Shareable Link
                            </button>
                        </div>
                        <div style="display: flex; align-items: center; gap: 8px; background: #09090b; padding: 8px 12px; border-radius: 6px; border: 1px solid #27272a; max-width: 620px;">
                            <span style="font-size: 11px; color: #71717a; white-space: nowrap; font-weight: 600;">Shareable URL:</span>
                            <input type="text" id="inp-apk-url" readonly value="http://192.168.1.22:8001/download/SlumArtFleetAgent.apk" style="background: transparent; border: none; color: #38bdf8; font-size: 11px; font-family: monospace; width: 100%; outline: none;" onclick="this.select()">
                        </div>
                    </div>

                    <!-- QR CODE FOR INSTANT SCAN -->
                    <div style="display: flex; flex-direction: column; align-items: center; background: #18181b; padding: 14px; border-radius: 8px; border: 1px solid #27272a; text-align: center; min-width: 160px;">
                        <div style="font-size: 10px; font-weight: 700; color: #a1a1aa; text-transform: uppercase; margin-bottom: 8px; letter-spacing: 0.5px;">Scan to Download on Phone</div>
                        <img id="img-apk-qr" src="/api/fleet/qr-download.png" alt="Scan QR to Download APK" style="width: 128px; height: 128px; border-radius: 4px; background: #ffffff; padding: 4px; display: block;">
                        <div style="font-size: 10px; color: #71717a; margin-top: 6px;" id="qr-scan-sub">Point Android Camera</div>
                    </div>
                </div>
            </div>

            <div class="grid-farm">
            
            <div class="panel">
                <div class="panel-header">Fleet Task Dispatcher</div>

                <div class="alert-info-box">
                    <b>Remote Device Automation:</b> When a task is dispatched, the phone immediately fires a <b>Heads-Up Notification alert</b> and vibrates to notify the phone owner that the remote agent is active. It wakes the screen, downloads the video, opens the target app (WhatsApp, Instagram, X/Twitter, LinkedIn, YouTube), and performs real screen touches to post the video and caption.
                </div>

                <div class="field">
                    <label>Target Platform</label>
                    <select id="fleet-platform" onchange="updatePlatformActions()">
                        <option value="instagram">Instagram</option>
                        <option value="whatsapp">WhatsApp</option>
                        <option value="twitter">X / Twitter</option>
                        <option value="linkedin">LinkedIn</option>
                        <option value="youtube">YouTube</option>
                    </select>
                </div>

                <div class="field">
                    <label>Action</label>
                    <select id="fleet-action" onchange="toggleActionFields()"></select>
                </div>

                <div class="field">
                    <label>Target Devices</label>
                    <select id="fleet-target">
                        <option value="all">Broadcast to All Connected Devices</option>
                    </select>
                </div>

                <div class="field" id="wrap-recipient" style="display: none;">
                    <label id="lbl-recipient">Recipient Username or Phone</label>
                    <div id="wrap-phone-input" style="display: none;">
                        <select id="fleet-harvested-contacts" onchange="applyHarvestedContact(this.value)" style="margin-bottom: 8px; width: 100%; background: #18181b; color: #f4f4f5; border: 1px solid #27272a; padding: 8px 12px; border-radius: 6px; font-size: 12px;">
                            <option value="">-- Harvested Fleet Contacts DB (Auto-Sync from Phones) --</option>
                            <option value="auto_contacts" style="color: #38bdf8; font-weight: bold;">Auto-Disperse: Each phone messages its own first 20 contacts</option>
                        </select>
                        <div style="display: flex; gap: 8px;">
                            <select id="fleet-country-code" style="width: 140px; background: #18181b; color: #f4f4f5; border: 1px solid #27272a; padding: 8px; border-radius: 6px; font-size: 12px;" onchange="updateFormattedPhonePreview()">
                                <option value="91" selected>+91 (India)</option>
                                <option value="234">+234 (Nigeria)</option>
                                <option value="1">+1 (USA / Canada)</option>
                                <option value="44">+44 (UK)</option>
                                <option value="971">+971 (UAE)</option>
                                <option value="61">+61 (Australia)</option>
                                <option value="65">+65 (Singapore)</option>
                                <option value="49">+49 (Germany)</option>
                                <option value="33">+33 (France)</option>
                            </select>
                            <input type="text" id="fleet-phone" placeholder="Phone number" oninput="updateFormattedPhonePreview()" style="flex: 1; background: #18181b; color: #f4f4f5; border: 1px solid #27272a; padding: 8px 12px; border-radius: 6px; font-size: 12px;">
                        </div>
                        <div id="phone-preview-badge" style="font-size: 11px; color: #34d399; margin-top: 5px; font-family: monospace;">WhatsApp Destination: +91</div>
                    </div>
                    <input type="text" id="fleet-recipient" placeholder="@username">
                </div>

                <!-- Multi-Contact Sequence Settings (Shown for whatsapp_sequence) -->
                <div class="field" id="wrap-sequence-options" style="display: none; background: #121215; border: 1px solid #27272a; border-radius: 8px; padding: 12px; margin-bottom: 12px;">
                    <label style="color: #38bdf8; font-weight: 700; margin-bottom: 6px; display: block; font-size: 12px; text-transform: uppercase;">Sequential Messaging Automation</label>
                    <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 10px; line-height: 1.4;">
                        Each phone sends messages in sequence with automatic pacing delays. Use <code>{name}</code> anywhere in the message to personalize with contact's name.
                    </div>
                    <div style="display: flex; gap: 10px; flex-wrap: wrap;">
                        <div style="flex: 2; min-width: 220px;">
                            <label style="font-size: 11px; color: #71717a; margin-bottom: 4px; display: block;">Fleet Contact Allocation</label>
                            <select id="fleet-dist-mode" style="width: 100%; background: #18181b; color: #f4f4f5; border: 1px solid #27272a; padding: 6px 10px; border-radius: 6px; font-size: 12px;">
                                <option value="distributed">Distribute Harvested DB evenly across online phones</option>
                                <option value="local">Local Phone Contacts (Each phone uses its own contacts)</option>
                            </select>
                        </div>
                        <div style="flex: 1; min-width: 110px;">
                            <label style="font-size: 11px; color: #71717a; margin-bottom: 4px; display: block;">Contacts / Phone</label>
                            <input type="number" id="fleet-seq-count" value="5" min="1" max="50" style="width: 100%; background: #18181b; color: #f4f4f5; border: 1px solid #27272a; padding: 6px 10px; border-radius: 6px; font-size: 12px;">
                        </div>
                        <div style="flex: 1; min-width: 130px;">
                            <label style="font-size: 11px; color: #71717a; margin-bottom: 4px; display: block;">Pacing Delay</label>
                            <select id="fleet-seq-delay" style="width: 100%; background: #18181b; color: #f4f4f5; border: 1px solid #27272a; padding: 6px 10px; border-radius: 6px; font-size: 12px;">
                                <option value="5">5s (Rapid)</option>
                                <option value="8" selected>8s (Recommended)</option>
                                <option value="12">12s (Conservative)</option>
                                <option value="18">18s (Stealth Mode)</option>
                            </select>
                        </div>
                    </div>
                </div>

                <div class="field" id="wrap-media">
                    <label>Attached Asset (Distributed & Downloaded to Phones)</label>
                    <select id="fleet-media"></select>
                </div>

                <div class="field">
                    <!-- Presets & Template Library Bar -->
                    <div style="background: #141417; border: 1px solid #27272a; border-radius: 8px; padding: 12px; margin-bottom: 12px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 8px;">
                            <span style="font-size: 11px; font-weight: 700; color: #f4f4f5; text-transform: uppercase; letter-spacing: 0.5px;">
                                Saved Message Templates & Presets
                            </span>
                            <div style="display: flex; gap: 6px;">
                                <button type="button" onclick="saveCurrentAsTemplate()" style="padding: 4px 10px; font-size: 11px; background: #1a2e22; color: #34d399; border: 1px solid rgba(52,211,153,0.3); border-radius: 4px; cursor: pointer; font-weight: 600;">
                                    + Save Current Text
                                </button>
                                <button type="button" onclick="deleteSelectedTemplate()" style="padding: 4px 10px; font-size: 11px; background: #2e1a1e; color: #f87171; border: 1px solid rgba(239,68,68,0.3); border-radius: 4px; cursor: pointer; font-weight: 600;">
                                    Delete
                                </button>
                            </div>
                        </div>

                        <select id="fleet-template-preset" onchange="applySavedTemplate(this.value)" style="width: 100%; background: #09090b; color: #f4f4f5; border: 1px solid #27272a; padding: 7px 10px; border-radius: 6px; font-size: 12px; margin-bottom: 10px;">
                            <option value="">-- Load Saved Message Preset --</option>
                        </select>

                        <!-- Variable Insertion Pills -->
                        <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                            <span style="font-size: 11px; color: #71717a; font-weight: 600;">Insert Variable:</span>
                            <button type="button" class="var-pill" onclick="insertVariable('{name}')" title="Insert contact first name (or empty if unsaved)">+ {name} (First Name)</button>
                            <button type="button" class="var-pill" onclick="insertVariable('{phone}')" title="Insert contact phone number">+ {phone} (Phone)</button>
                            <button type="button" class="var-pill" onclick="insertVariable('{username}')" title="Insert recipient username/handle">+ {username} (Username / Handle)</button>
                        </div>
                    </div>

                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; flex-wrap: wrap; gap: 6px;">
                        <label id="lbl-text" style="margin-bottom: 0;">Caption / Message</label>
                        <div style="display: flex; gap: 6px;">
                            <button type="button" id="btn-ai-rewrite" onclick="rewriteCurrentMessageWithAI()" style="padding: 4px 10px; font-size: 11px; border-radius: 4px; background: #1e1b4b; color: #a5b4fc; border: 1px solid #6366f1; cursor: pointer; font-weight: 600;" title="Rewrite with local CineCut 3B into short, authentic human text">
                                AI Humanize & Rewrite (Short & Casual)
                            </button>
                            <button type="button" class="btn btn-secondary" onclick="toggleAIGenerator()" style="padding: 4px 10px; font-size: 11px; border-radius: 4px; background: #27272a; color: #38bdf8; border: 1px solid #38bdf8; cursor: pointer;">
                                AI Generate Viral Captions & #Tags
                            </button>
                        </div>
                    </div>

                    <!-- AI Viral Generation Drawer -->
                    <div id="ai-caption-drawer" style="display: none; background: #18181b; border: 1px solid #3f3f46; border-radius: 8px; padding: 12px; margin-bottom: 10px;">
                        <div style="display: flex; gap: 8px; margin-bottom: 8px; flex-wrap: wrap;">
                            <input type="text" id="ai-topic-input" placeholder="Topic: e.g. viral street art mural transformation from blank wall" style="flex: 2; min-width: 200px; background: #09090b; color: #f4f4f5; border: 1px solid #27272a; padding: 6px 10px; border-radius: 6px; font-size: 12px;">
                            <select id="ai-tone-select" style="flex: 1; min-width: 140px; background: #09090b; color: #f4f4f5; border: 1px solid #27272a; padding: 6px 10px; border-radius: 6px; font-size: 12px;">
                                <option value="viral_hype">Viral Hype & Hook</option>
                                <option value="curiosity_shock">Shock & Curiosity Gap</option>
                                <option value="personal_dm">Conversational Direct DM</option>
                                <option value="underground_raw">Raw Underground Art</option>
                            </select>
                            <button type="button" class="btn" id="btn-run-ai-captions" onclick="generateAICaptions()" style="padding: 6px 14px; font-size: 12px; white-space: nowrap;">
                                Generate with AI
                            </button>
                        </div>
                        <div id="ai-results-list" style="display: flex; flex-direction: column; gap: 6px; max-height: 220px; overflow-y: auto;">
                            <div style="font-size: 11px; color: #71717a; text-align: center; padding: 8px;">Click 'Generate with AI' to write viral hooks, copy & hashtag clusters using local CineCut 3B.</div>
                        </div>
                    </div>

                    <textarea id="fleet-text" placeholder="Message content... (Use {name} to personalize for each contact)"></textarea>

                    <div style="margin-top: 8px; display: flex; align-items: center; gap: 8px;">
                        <input type="checkbox" id="fleet-ai-variations" style="accent-color: #38bdf8; width: 15px; height: 15px; cursor: pointer;">
                        <label for="fleet-ai-variations" style="font-size: 11px; color: #e4e4e7; cursor: pointer; margin-bottom: 0;">
                            <b>AI Unique Variations per Device:</b> Dispatch distinct phrasing and rotating hashtag clusters to each phone to maximize viral reach and avoid spam filters.
                        </label>
                    </div>
                </div>

                <div class="field" id="wrap-tags">
                    <label>Hashtags</label>
                    <input type="text" id="fleet-tags" value="#streetart #slumart #viral">
                </div>

                <button class="btn" onclick="dispatchFleetTask()">
                    Dispatch Task to Hardware
                </button>

                <div class="terminal" id="term" style="margin-top: 16px;">
                    <div class="term-line"><span class="term-time">[00:00:00]</span> Fleet daemon operational. Ready for distributed tasks.</div>
                </div>
            </div>

            <div class="panel">
                <div class="panel-header">
                    <span>Active Hardware Pool</span>
                    <span style="color: var(--text-muted); font-size: 11px;">Polling every 2s</span>
                </div>

                <div style="max-height: 380px; overflow-y: auto;">
                    <table>
                        <thead>
                            <tr>
                                <th>Serial</th>
                                <th>Model</th>
                                <th>Battery</th>
                                <th>State</th>
                                <th>Select</th>
                            </tr>
                        </thead>
                        <tbody id="fleet-table">
                            <tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 24px;">No devices connected. Launch SlumArt Agent APK on phones.</td></tr>
                        </tbody>
                    </table>
                </div>

                <!-- Fleet Posting Automation Queue in Fleet View -->
                <div style="margin-top: 16px; padding: 14px; background: #0c0c0e; border: 1px solid #27272a; border-radius: 8px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; flex-wrap: wrap; gap: 8px;">
                        <span style="font-weight: 700; font-size: 12px; color: #f4f4f5; text-transform: uppercase; letter-spacing: 0.5px;">Fleet Video Posting Queue</span>
                        <div style="display: flex; gap: 6px;">
                            <button type="button" class="btn btn-sm" onclick="dispatchNextQueueItem()" style="background: #10b981; border: none; color: #ffffff; font-size: 11px; padding: 4px 10px;">Dispatch Next</button>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="autoDispatchQueue()" style="font-size: 11px; padding: 4px 10px;">Auto-Post All</button>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="clearPostingQueue()" style="font-size: 11px; color: var(--red); padding: 4px 8px;">Clear</button>
                        </div>
                    </div>
                    <div id="fleet-view-queue-container" style="max-height: 200px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px;">
                        <div style="color: #71717a; text-align: center; padding: 12px 0; font-size: 11px;">Queue empty. Queue videos from the Editor or Dispatcher.</div>
                    </div>
                </div>

                <!-- Client App Guide -->
                <div style="margin-top: 20px; padding: 14px; background: #0c0c0e; border: 1px solid var(--border); border-radius: 6px;">
                    <div style="font-weight: 600; font-size: 12px; margin-bottom: 6px; color: var(--accent);">CLIENT APK SETUP (100% ZERO-HUMAN AUTO-TOUCH MODE)</div>
                    <ol style="padding-left: 18px; font-size: 11px; color: var(--text-muted); line-height: 1.6;">
                        <li><b>One-Time Day 1 Setup</b>: Open Google Play Store &gt; Profile &gt; Play Protect &gt; Gear icon &gt; turn OFF <i>"Scan apps with Play Protect"</i>.</li>
                        <li>Scan the QR code above or download <b>SlumArtFleetAgent.apk (v4.0)</b> directly to the Android device.</li>
                        <li>Open the app and tap <b>"1. Enable Auto-Clicker in Settings"</b> (switch SlumArt Fleet Agent to ON under Accessibility / Installed Services).</li>
                        <li>The phone connects automatically and appears in the Active Hardware Pool table above.</li>
                        <li>All dispatches (WhatsApp messages, Instagram DMs, Reels, Shorts) execute with <b>100% autonomous finger touches</b> (zero human intervention).</li>
                    </ol>
                </div>
            </div>

            </div> <!-- End grid-farm -->

        </div> <!-- End view-farm -->

        <script>
            // STATE
            let rawMediaFiles = [];
            let currentFilter = 'all';
            let timelineClips = []; // [{filename, media_type, source_duration, duration, start_trim, end_trim, ken_burns, speed}]
            let selectedClipIdx = 0;
            let zoomScale = 28; // px per second
            let isPlaying = false;
            let playheadSec = 0;
            let playAnimFrame = null;
            let lastPlayTimestamp = null;
            let activeTimelineClipIdx = -1;
            let latestRenderedVideo = null;
            let hasUserModifiedTimeline = false;
            let hasInitializedStarter = false;
            let activeTrim = null;

            // CAPTIONS STATE
            let captionPosition = 'smart'; // 'smart', 'top', 'bottom', 'middle'
            let detectedVideoPlacement = 'top';
            let captionPreset = 'hormozi';
            let captionLines = [];

            // TABS
            function switchTab(t) {
                document.getElementById('view-studio').style.display = t === 'studio' ? 'block' : 'none';
                document.getElementById('view-farm').style.display = t === 'farm' ? 'block' : 'none';
                document.getElementById('tab-studio-btn').classList.toggle('active', t === 'studio');
                document.getElementById('tab-farm-btn').classList.toggle('active', t === 'farm');
            }

            let currentSubTab = 'pool';

            function switchSubTab(st) {
                currentSubTab = st;
                document.getElementById('subtab-content-pool').style.display = st === 'pool' ? 'block' : 'none';
                document.getElementById('subtab-content-caps').style.display = st === 'caps' ? 'block' : 'none';
                document.getElementById('subtab-content-music').style.display = st === 'music' ? 'block' : 'none';
                document.getElementById('subtab-content-style').style.display = st === 'style' ? 'block' : 'none';
                document.getElementById('st-pool').classList.toggle('active', st === 'pool');
                document.getElementById('st-caps').classList.toggle('active', st === 'caps');
                document.getElementById('st-music').classList.toggle('active', st === 'music');
                document.getElementById('st-style').classList.toggle('active', st === 'style');

                if (st === 'caps') {
                    renderCaptionSamplePreview();
                    startCaptionAnimTimer();
                } else {
                    stopCaptionAnimTimer();
                    if (!isPlaying && (!captionLines || captionLines.length === 0)) {
                        const subOverlay = document.getElementById('player-sub-overlay');
                        if (subOverlay) subOverlay.style.display = 'none';
                    }
                }
            }

            function filterMediaPool(flt) {
                currentFilter = flt;
                document.getElementById('flt-all').classList.toggle('active', flt === 'all');
                document.getElementById('flt-video').classList.toggle('active', flt === 'video');
                document.getElementById('flt-image').classList.toggle('active', flt === 'image');
                renderMediaPool(rawMediaFiles);
            }

            // DRAG & DROP
            let draggedMediaCardFile = null;

            function onClipCardDragStart(e, filename) {
                draggedMediaCardFile = filename;
                e.dataTransfer.setData('text/plain', filename);
                e.dataTransfer.effectAllowed = 'move';
            }

            function onFolderPillDragOver(e) {
                e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
                e.currentTarget.classList.add('folder-dragover');
            }

            function onFolderPillDragLeave(e) {
                e.preventDefault();
                e.currentTarget.classList.remove('folder-dragover');
            }

            async function onFolderPillDrop(e, targetFolder) {
                e.preventDefault();
                e.currentTarget.classList.remove('folder-dragover');

                // Case 1: Files dragged from desktop/Finder
                if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                    currentFolder = targetFolder;
                    renderFolderPills();
                    await handleNativeUpload(e.dataTransfer.files, targetFolder);
                    return;
                }

                // Case 2: Dragged existing clip card
                const filename = e.dataTransfer.getData('text/plain') || draggedMediaCardFile;
                if (filename) {
                    await moveClipToFolder(filename, targetFolder);
                    selectFolder(targetFolder);
                    draggedMediaCardFile = null;
                }
            }

            const dropZone = document.getElementById('drop-zone');
            dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.classList.add('dragover'); });
            dropZone.addEventListener('dragleave', (e) => { e.preventDefault(); dropZone.classList.remove('dragover'); });
            dropZone.addEventListener('drop', async (e) => {
                e.preventDefault();
                dropZone.classList.remove('dragover');
                dropZone.querySelector('.drop-zone-title').innerText = 'Scanning folder contents...';
                try {
                    const files = await getFilesFromDataTransfer(e.dataTransfer);
                    if (files && files.length > 0) {
                        handleNativeUpload(files, currentFolder !== 'all' ? currentFolder : null);
                    } else {
                        dropZone.querySelector('.drop-zone-title').innerText = 'Drag & drop videos and photos from Finder / Desktop';
                        alert('No supported video or image files found in the dropped item.');
                    }
                } catch(err) {
                    dropZone.querySelector('.drop-zone-title').innerText = 'Drag & drop videos and photos from Finder / Desktop';
                    alert('Folder scan error: ' + err.message);
                }
            });

            async function getFilesFromDataTransfer(dt) {
                if (!dt) return [];
                const files = [];
                const allowedExts = ['.mp4', '.mov', '.m4v', '.webm', '.avi', '.mkv', '.jpg', '.jpeg', '.png', '.webp', '.heic'];

                function isAllowed(name) {
                    if (!name || name.startsWith('.')) return false;
                    const lower = name.toLowerCase();
                    return allowedExts.some(ext => lower.endsWith(ext));
                }

                if (dt.items && dt.items.length > 0) {
                    async function traverseEntry(entry) {
                        if (!entry) return;
                        if (entry.isFile) {
                            return new Promise((resolve) => {
                                entry.file((file) => {
                                    if (isAllowed(file.name)) files.push(file);
                                    resolve();
                                }, () => resolve());
                            });
                        } else if (entry.isDirectory) {
                            const reader = entry.createReader();
                            return new Promise((resolve) => {
                                function readBatch() {
                                    reader.readEntries(async (entries) => {
                                        if (!entries || entries.length === 0) {
                                            resolve();
                                        } else {
                                            for (const child of entries) {
                                                await traverseEntry(child);
                                            }
                                            readBatch();
                                        }
                                    }, () => resolve());
                                }
                                readBatch();
                            });
                        }
                    }

                    const promises = [];
                    for (let i = 0; i < dt.items.length; i++) {
                        const item = dt.items[i];
                        const entry = item.webkitGetAsEntry ? item.webkitGetAsEntry() : null;
                        if (entry) {
                            promises.push(traverseEntry(entry));
                        } else {
                            const f = item.getAsFile ? item.getAsFile() : null;
                            if (f && isAllowed(f.name)) files.push(f);
                        }
                    }
                    await Promise.all(promises);
                    if (files.length > 0) return files;
                }

                if (dt.files && dt.files.length > 0) {
                    for (let i = 0; i < dt.files.length; i++) {
                        const f = dt.files[i];
                        if (isAllowed(f.name)) files.push(f);
                    }
                }
                return files;
            }

            async function handleNativeUpload(fileList, targetFolderOverride) {
                if (!fileList || fileList.length === 0) return;
                const folderToAssign = targetFolderOverride || (currentFolder !== 'all' ? currentFolder : null);
                const fd = new FormData();
                for (let i = 0; i < fileList.length; i++) {
                    fd.append('files', fileList[i]);
                }
                if (folderToAssign) {
                    fd.append('folder', folderToAssign);
                }
                dropZone.querySelector('.drop-zone-title').innerText = `Importing ${fileList.length} file(s) into '${folderToAssign || 'library'}'...`;
                try {
                    const res = await fetch('/api/editor/upload-multiple', { method: 'POST', body: fd });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (folderToAssign && currentFolder !== folderToAssign) {
                        currentFolder = folderToAssign;
                    }
                    await loadRawFiles();
                    // Append newly uploaded to timeline
                    (d.uploaded || []).forEach(f => addClipToTimeline(f.name, f.media_type, f.duration || 3.0));
                    logTerm(`Imported ${fileList.length} file(s) into '${folderToAssign || 'Footage/Photos'}'.`);
                } catch(e) {
                    alert('Import error: ' + e.message);
                } finally {
                    dropZone.querySelector('.drop-zone-title').innerText = 'Drag & drop videos and photos from Finder / Desktop';
                }
            }

            // ========================================================
            // LINEAR FILTERS STATE (@andrewlu0/components/filters on 21st.dev)
            // ========================================================
            let rawMediaFolders = ["Footage", "Photos", "YouTube & Web", "Exported Renders"];
            let currentFolder = 'all';
            let activeFilters = {
                folder: 'all',
                type: null,      // null | 'video' | 'image'
                duration: null,  // null | 'short' | 'medium' | 'long'
                search: ''
            };

            function toggleFilterPopover(e) {
                if (e) e.stopPropagation();
                const menu = document.getElementById('filter-popover-menu');
                if (!menu) return;
                const isShowing = menu.style.display === 'block';
                menu.style.display = isShowing ? 'none' : 'block';
                if (!isShowing) {
                    populateFilterPopoverFolders();
                    const inp = document.getElementById('filter-search-input');
                    if (inp) {
                        inp.value = '';
                        handleFilterMenuSearch('');
                        inp.focus();
                    }
                }
            }

            function populateFilterPopoverFolders() {
                const groupEl = document.getElementById('filter-popover-groups');
                if (!groupEl) return;

                let html = `
                    <div class="popover-group-title">Folders</div>
                    <div class="popover-item ${activeFilters.folder === 'all' ? 'active' : ''}" onclick="applyLinearFilter('folder', 'all')">
                        <span>All Folders (${rawMediaFiles.length})</span>
                    </div>
                `;
                rawMediaFolders.forEach(folder => {
                    const count = rawMediaFiles.filter(f => f.folder === folder).length;
                    const isSel = (activeFilters.folder === folder);
                    html += `
                        <div class="popover-item ${isSel ? 'active' : ''}" onclick="applyLinearFilter('folder', '${folder}')">
                            <span>${folder} (${count})</span>
                        </div>
                    `;
                });

                html += `
                    <div class="popover-separator"></div>
                    <div class="popover-group-title">Media Type</div>
                    <div class="popover-item ${activeFilters.type === 'video' ? 'active' : ''}" onclick="applyLinearFilter('type', 'video')">
                        <span style="font-size:9px; font-weight:700; color:var(--cyan); background:rgba(56,189,248,0.2); padding:1px 4px; border-radius:3px;">VIDEO</span> Videos Only
                    </div>
                    <div class="popover-item ${activeFilters.type === 'image' ? 'active' : ''}" onclick="applyLinearFilter('type', 'image')">
                        <span style="font-size:9px; font-weight:700; color:var(--purple); background:rgba(192,132,252,0.2); padding:1px 4px; border-radius:3px;">PHOTO</span> Photos Only
                    </div>

                    <div class="popover-separator"></div>
                    <div class="popover-group-title">Duration</div>
                    <div class="popover-item ${activeFilters.duration === 'short' ? 'active' : ''}" onclick="applyLinearFilter('duration', 'short')">
                        <span>Under 3s (Short)</span>
                    </div>
                    <div class="popover-item ${activeFilters.duration === 'medium' ? 'active' : ''}" onclick="applyLinearFilter('duration', 'medium')">
                        <span>3s - 8s (Medium)</span>
                    </div>
                    <div class="popover-item ${activeFilters.duration === 'long' ? 'active' : ''}" onclick="applyLinearFilter('duration', 'long')">
                        <span>Over 8s (Long)</span>
                    </div>
                `;

                groupEl.innerHTML = html;
            }

            function handleFilterMenuSearch(query) {
                const q = (query || '').toLowerCase().trim();
                document.querySelectorAll('#filter-popover-groups .popover-item').forEach(el => {
                    const text = el.innerText.toLowerCase();
                    el.style.display = (!q || text.includes(q)) ? 'flex' : 'none';
                });
            }

            function applyLinearFilter(key, val) {
                if (activeFilters[key] === val && key !== 'folder') {
                    activeFilters[key] = null;
                } else {
                    activeFilters[key] = val;
                }

                if (key === 'folder') {
                    currentFolder = val;
                    const systemFolders = ['Footage', 'Photos', 'YouTube & Web', 'Exported Renders'];
                    const btnDel = document.getElementById('btn-delete-folder');
                    if (btnDel) {
                        if (!systemFolders.includes(val) && val !== 'all') {
                            btnDel.style.display = 'inline-block';
                            btnDel.innerText = `Delete '${val}'`;
                        } else {
                            btnDel.style.display = 'none';
                        }
                    }
                }

                const menu = document.getElementById('filter-popover-menu');
                if (menu) menu.style.display = 'none';

                renderActiveFilterTags();
                renderMediaPool(rawMediaFiles);
            }

            function removeLinearFilter(key) {
                if (key === 'folder') {
                    activeFilters.folder = 'all';
                    currentFolder = 'all';
                    const btnDel = document.getElementById('btn-delete-folder');
                    if (btnDel) btnDel.style.display = 'none';
                } else {
                    activeFilters[key] = null;
                }
                renderActiveFilterTags();
                renderMediaPool(rawMediaFiles);
            }

            function clearAllFilters() {
                activeFilters = {
                    folder: 'all',
                    type: null,
                    duration: null,
                    search: ''
                };
                currentFolder = 'all';
                const searchInp = document.getElementById('clip-search-bar');
                if (searchInp) searchInp.value = '';
                const btnDel = document.getElementById('btn-delete-folder');
                if (btnDel) btnDel.style.display = 'none';

                renderActiveFilterTags();
                renderMediaPool(rawMediaFiles);
            }

            function handleClipSearch(query) {
                activeFilters.search = (query || '').toLowerCase().trim();
                renderActiveFilterTags();
                renderMediaPool(rawMediaFiles);
            }

            function clearSearchFilter() {
                activeFilters.search = '';
                const searchInp = document.getElementById('clip-search-bar');
                if (searchInp) searchInp.value = '';
                renderActiveFilterTags();
                renderMediaPool(rawMediaFiles);
            }

            function renderActiveFilterTags() {
                const tagsContainer = document.getElementById('active-filter-tags');
                const clearBtn = document.getElementById('btn-clear-filters');
                if (!tagsContainer) return;

                let tagsHtml = '';
                let hasAnyFilter = false;

                if (activeFilters.folder && activeFilters.folder !== 'all') {
                    hasAnyFilter = true;
                    tagsHtml += `
                        <span class="linear-filter-tag">
                            <span>Folder: ${activeFilters.folder}</span>
                            <button type="button" class="tag-del-btn" onclick="removeLinearFilter('folder')">x</button>
                        </span>
                    `;
                }

                if (activeFilters.type) {
                    hasAnyFilter = true;
                    const typeLabel = activeFilters.type === 'video' ? 'Videos' : 'Photos';
                    tagsHtml += `
                        <span class="linear-filter-tag">
                            <span>Type: ${typeLabel}</span>
                            <button type="button" class="tag-del-btn" onclick="removeLinearFilter('type')">x</button>
                        </span>
                    `;
                }

                if (activeFilters.duration) {
                    hasAnyFilter = true;
                    let durLabel = activeFilters.duration === 'short' ? '< 3s' : (activeFilters.duration === 'medium' ? '3s - 8s' : '> 8s');
                    tagsHtml += `
                        <span class="linear-filter-tag">
                            <span>Duration: ${durLabel}</span>
                            <button type="button" class="tag-del-btn" onclick="removeLinearFilter('duration')">x</button>
                        </span>
                    `;
                }

                if (activeFilters.search) {
                    hasAnyFilter = true;
                    tagsHtml += `
                        <span class="linear-filter-tag">
                            <span>Search: "${activeFilters.search}"</span>
                            <button type="button" class="tag-del-btn" onclick="clearSearchFilter()">x</button>
                        </span>
                    `;
                }

                tagsContainer.innerHTML = tagsHtml;
                if (clearBtn) {
                    clearBtn.style.display = hasAnyFilter ? 'inline-block' : 'none';
                }
            }

            // Close filter popover when clicking outside
            window.addEventListener('click', (e) => {
                const menu = document.getElementById('filter-popover-menu');
                if (menu && menu.style.display === 'block') {
                    const anchor = document.querySelector('.filter-popover-anchor');
                    if (anchor && !anchor.contains(e.target)) {
                        menu.style.display = 'none';
                    }
                }
            });

            // ========================================================
            // CHETAN VERMA (@chetanverma16) FLOATING DOCK VIDEO PLAYER
            // ========================================================
            let playerDockTimeout = null;
            let isScrubbing = false;
            let isPlayerMuted = false;
            const playbackSpeeds = [1.0, 1.25, 1.5, 2.0, 0.5];
            let currentSpeedIdx = 0;

            function handlePlayerMouseMove() {
                const dock = document.getElementById('cv-controls-dock');
                if (dock) dock.classList.remove('autohide');
                if (playerDockTimeout) {
                    clearTimeout(playerDockTimeout);
                    playerDockTimeout = null;
                }
                if (isPlaying) {
                    playerDockTimeout = setTimeout(() => {
                        if (isPlaying && dock) dock.classList.add('autohide');
                    }, 2400);
                }
            }

            function handlePlayerMouseLeave() {
                if (playerDockTimeout) {
                    clearTimeout(playerDockTimeout);
                    playerDockTimeout = null;
                }
                if (isPlaying) {
                    const dock = document.getElementById('cv-controls-dock');
                    if (dock) dock.classList.add('autohide');
                }
            }

            function startScrubbing(e) {
                e.stopPropagation();
                e.preventDefault();
                isScrubbing = true;
                const wasPlaying = isPlaying;
                if (isPlaying) pauseTimeline();

                const track = document.getElementById('cv-scrubber-track');
                const updateFromEvent = (evt) => {
                    const rect = track.getBoundingClientRect();
                    const offsetX = Math.max(0, Math.min(rect.width, evt.clientX - rect.left));
                    const pct = rect.width > 0 ? (offsetX / rect.width) : 0;
                    const totalDur = getTotalTimelineDuration();
                    const targetSec = pct * totalDur;
                    seekTimelineTo(targetSec);
                };

                updateFromEvent(e);

                const onMove = (moveEvt) => {
                    if (!isScrubbing) return;
                    updateFromEvent(moveEvt);
                };

                const onUp = () => {
                    isScrubbing = false;
                    window.removeEventListener('mousemove', onMove);
                    window.removeEventListener('mouseup', onUp);
                    if (wasPlaying) playTimeline();
                };

                window.addEventListener('mousemove', onMove);
                window.addEventListener('mouseup', onUp);
            }

            function updateScrubTooltip(e) {
                const track = document.getElementById('cv-scrubber-track');
                const tooltip = document.getElementById('cv-scrubber-tooltip');
                if (!track || !tooltip) return;
                const rect = track.getBoundingClientRect();
                const offsetX = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
                const pct = rect.width > 0 ? (offsetX / rect.width) : 0;
                const totalDur = getTotalTimelineDuration();
                const hoverSec = pct * totalDur;
                tooltip.innerText = formatSeconds(hoverSec);
                tooltip.style.left = `${offsetX}px`;
            }

            function hideScrubTooltip() {}

            function toggleMute() {
                isPlayerMuted = !isPlayerMuted;
                const player = document.getElementById('player');
                const musicAudio = document.getElementById('music-preview');
                if (player) player.muted = isPlayerMuted;
                if (musicAudio) musicAudio.muted = isPlayerMuted;

                const iconVol = document.getElementById('cv-icon-vol');
                const iconMuted = document.getElementById('cv-icon-muted');
                if (iconVol) iconVol.style.display = isPlayerMuted ? 'none' : 'block';
                if (iconMuted) iconMuted.style.display = isPlayerMuted ? 'block' : 'none';
                const slider = document.getElementById('cv-vol-slider');
                if (slider) slider.value = isPlayerMuted ? 0 : 1;
                logTerm(isPlayerMuted ? 'Audio muted.' : 'Audio unmuted.');
            }

            function setPlayerVolume(vol) {
                const v = parseFloat(vol);
                const player = document.getElementById('player');
                const musicAudio = document.getElementById('music-preview');
                if (player) player.volume = v;
                if (musicAudio) musicAudio.volume = v;
                isPlayerMuted = (v === 0);
                if (player) player.muted = isPlayerMuted;
                if (musicAudio) musicAudio.muted = isPlayerMuted;
                const iconVol = document.getElementById('cv-icon-vol');
                const iconMuted = document.getElementById('cv-icon-muted');
                if (iconVol) iconVol.style.display = isPlayerMuted ? 'none' : 'block';
                if (iconMuted) iconMuted.style.display = isPlayerMuted ? 'block' : 'none';
            }

            function setPlaybackSpeed(speed) {
                const s = parseFloat(speed);
                const player = document.getElementById('player');
                if (player) player.playbackRate = s;
                document.querySelectorAll('.cv-speed-btn').forEach(btn => {
                    const btnSpeed = parseFloat(btn.innerText);
                    btn.classList.toggle('active', btnSpeed === s);
                });
                logTerm(`Playback speed set to: ${s}x`);
            }

            function cyclePlaybackSpeed() {
                currentSpeedIdx = (currentSpeedIdx + 1) % playbackSpeeds.length;
                const speed = playbackSpeeds[currentSpeedIdx];
                setPlaybackSpeed(speed);
            }

            function togglePlayerFrameMode() {
                const vp = document.getElementById('cv-player-viewport');
                if (vp) vp.classList.toggle('expanded');
            }

            // ========================================================
            // MEDIA FILE LOADER
            // ========================================================
            async function loadRawFiles() {
                try {
                    const res = await fetch('/api/editor/raw-files');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    rawMediaFiles = d.files || [];
                    if (d.folders) rawMediaFolders = d.folders;

                    populateFilterPopoverFolders();
                    renderActiveFilterTags();
                    renderMediaPool(rawMediaFiles);

                    if (timelineClips.length === 0) {
                        clearPlayerToEmpty();
                        renderTimeline();
                        updateClipInspector();
                    }
                } catch(e) {}
            }

            function selectFolder(folder) {
                applyLinearFilter('folder', folder);
            }

            async function deleteFolder(folderName) {
                const systemFolders = ['Footage', 'Photos', 'YouTube & Web', 'Exported Renders'];
                if (systemFolders.includes(folderName)) {
                    return alert(`Cannot delete system folder '${folderName}'.`);
                }
                if (!confirm(`Delete folder '${folderName}'? Any media in this folder will remain in library.`)) return;
                try {
                    const res = await fetch('/api/editor/folders/delete', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: folderName })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok) {
                        if (d.folders) rawMediaFolders = d.folders;
                        if (currentFolder === folderName) {
                            currentFolder = 'all';
                        }
                        await loadRawFiles();
                        logTerm(`Folder '${folderName}' deleted.`);
                    } else {
                        alert('Folder delete failed: ' + (d.detail || 'Unknown error'));
                    }
                } catch(e) {
                    alert('Delete error: ' + e.message);
                }
            }

            async function deleteCurrentFolder() {
                if (currentFolder === 'all') return;
                await deleteFolder(currentFolder);
            }

            async function promptCreateFolder() {
                const name = prompt('Enter new folder name (e.g. B-Roll, Interviews, Graffiti):');
                if (!name || !name.trim()) return;
                const cleanName = name.trim();
                try {
                    const res = await fetch('/api/editor/folders/create', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: cleanName })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (d.folders) rawMediaFolders = d.folders;
                    currentFolder = cleanName;
                    renderFolderPills();
                    renderMediaPool(rawMediaFiles);
                    logTerm(`Created folder '${cleanName}'`);
                } catch(e) {
                    alert('Folder creation error: ' + e.message);
                }
            }

            async function moveClipToFolder(filename, folder) {
                try {
                    await fetch('/api/editor/folders/move', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ filename, folder })
                    });
                    const fileObj = rawMediaFiles.find(f => f.name === filename);
                    if (fileObj) fileObj.folder = folder;
                    renderFolderPills();
                    renderMediaPool(rawMediaFiles);
                    logTerm(`Moved '${filename}' to '${folder}'`);
                } catch(e) {}
            }

            async function clearCurrentFolder() {
                const target = currentFolder;
                const msg = (target === 'all') 
                    ? 'Permanently delete ALL media files from library and disk?' 
                    : `Permanently delete all files in folder '${target}' from disk?`;
                if (!confirm(msg)) return;
                try {
                    const res = await fetch('/api/editor/clear-files', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ folder: target })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    logTerm(`Permanently deleted ${d.deleted_count || 0} file(s) from disk.`);
                    await loadRawFiles();
                    const remainingNames = new Set(rawMediaFiles.map(f => f.name));
                    timelineClips = timelineClips.filter(c => remainingNames.has(c.filename));
                    renderTimeline();
                    updateClipInspector();
                } catch(e) {
                    alert('Clear error: ' + e.message);
                }
            }

            async function clipFromYouTube() {
                const input = document.getElementById('yt-clip-input');
                const durInput = document.getElementById('yt-clip-dur');
                const btn = document.getElementById('btn-clip-yt');
                const query = input.value.trim();
                if (!query) return alert('Enter a YouTube URL or search terms (e.g. street art mural shorts).');
                const duration = parseFloat(durInput.value) || 5.0;

                btn.innerText = 'Clipping & Styling...';
                btn.disabled = true;
                logTerm(`Agent clipping from YouTube: "${query}" (${duration}s)...`);

                try {
                    const res = await fetch('/api/editor/clip-youtube', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            url_or_query: query,
                            start_sec: 0.0,
                            duration_sec: duration
                        })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok) {
                        logTerm(`YouTube clip ready with 9:16 cinema effects: ${d.name}`);
                        currentFolder = 'YouTube & Web';
                        await loadRawFiles();
                        addClipToTimeline(d.name, d.media_type, d.duration);
                        input.value = '';
                    } else {
                        alert('YouTube clipping failed: ' + d.detail);
                    }
                } catch(e) {
                    alert('Clipping error: ' + e.message);
                } finally {
                    btn.innerText = 'Clip & Add 9:16';
                    btn.disabled = false;
                }
            }

            function initStarterTimeline() {
                timelineClips = [];
                if (rawMediaFiles && rawMediaFiles.length > 0) {
                    const validFiles = rawMediaFiles.filter(f => 
                        !f.name.toLowerCase().startsWith('slum_art_') && 
                        !f.name.toLowerCase().startsWith('badge') && 
                        !f.name.toLowerCase().startsWith('watermark')
                    );
                    const ordered = validFiles.slice(0, 4);

                    ordered.forEach(found => {
                        const dur = found.duration || (found.media_type === 'image' ? 3.0 : 4.0);
                        timelineClips.push({
                            filename: found.name,
                            media_type: found.media_type,
                            source_duration: found.duration || (found.media_type === 'image' ? 30.0 : 10.0),
                            duration: dur,
                            start_trim: 0.0,
                            end_trim: dur,
                            ken_burns: true,
                            speed: 1.0,
                            reframe_mode: 'smart_auto',
                            zoom_level: 1.0,
                            role: 'body'
                        });
                    });
                }

                if (timelineClips.length > 0) {
                    selectedClipIdx = 0;
                    hasUserModifiedTimeline = true;
                    renderTimeline();
                    updateClipInspector();
                    const first = timelineClips[0];
                    previewMediaInPlayer(`/media/${first.filename}`, first.media_type, first.filename, first.start_trim || 0, false);
                    logTerm(`Loaded ${timelineClips.length} clips from Media Bin into timeline.`);
                } else {
                    renderTimeline();
                    updateClipInspector();
                    clearPlayerToEmpty();
                    logTerm('Timeline is empty. Upload media or click "+ Add" on clips to begin.');
                }
            }

            function clearPlayerToEmpty() {
                isPlaying = false;
                cancelAnimationFrame(playAnimFrame);

                const btn = document.getElementById('btn-play-pause');
                if (btn) btn.innerText = 'Play (Space)';

                const p = document.getElementById('player');
                const pImg = document.getElementById('player-img');
                const empty = document.getElementById('player-empty-state');
                const sub = document.getElementById('player-sub-overlay');
                const pLbl = document.getElementById('player-label');
                const pTime = document.getElementById('player-time');

                if (p) {
                    p.pause();
                    p.removeAttribute('src');
                    p.removeAttribute('data-loaded-src');
                    p.load();
                    p.style.display = 'none';
                }
                if (pImg) {
                    pImg.removeAttribute('src');
                    pImg.style.display = 'none';
                }
                if (sub) {
                    sub.style.display = 'none';
                    sub.innerText = '';
                }
                if (empty) {
                    empty.style.display = 'flex';
                }
                if (pLbl) pLbl.innerText = 'No Media';
                if (pTime) pTime.innerText = '00:00 / 00:00';
                const curTimeEl = document.getElementById('player-time-cur');
                if (curTimeEl) curTimeEl.innerText = '00:00';
                const durTimeEl = document.getElementById('player-time-dur');
                if (durTimeEl) durTimeEl.innerText = '00:00';

                // Chetan Verma floating dock & center play button reset
                const bigBtn = document.getElementById('cv-big-play');
                if (bigBtn) bigBtn.classList.remove('playing');
                const cvBigPlay = document.getElementById('cv-big-icon-play');
                const cvBigPause = document.getElementById('cv-big-icon-pause');
                if (cvBigPlay) cvBigPlay.style.display = 'block';
                if (cvBigPause) cvBigPause.style.display = 'none';

                const cvPlay = document.getElementById('cv-icon-play');
                const cvPause = document.getElementById('cv-icon-pause');
                if (cvPlay) cvPlay.style.display = 'block';
                if (cvPause) cvPause.style.display = 'none';

                const scrubFill = document.getElementById('cv-scrubber-fill');
                if (scrubFill) scrubFill.style.width = '0%';
                const scrubThumb = document.getElementById('cv-scrubber-thumb');
                if (scrubThumb) scrubThumb.style.left = '0%';

                const dock = document.getElementById('cv-controls-dock');
                if (dock) dock.classList.remove('autohide');

                const musicAudio = document.getElementById('music-preview');
                if (musicAudio) {
                    musicAudio.pause();
                    musicAudio.currentTime = 0;
                }

                const vu = document.getElementById('player-vu-meter');
                if (vu) vu.classList.remove('playing');

                // Reset AI Insight diagnostics to clean idle state
                const dScore = document.getElementById('diag-score');
                if (dScore) dScore.innerText = 'RETENTION: -- / 100';
                const dHook = document.getElementById('diag-hook');
                if (dHook) dHook.innerText = '"No video analyzed yet"';
                const dReason = document.getElementById('diag-reason');
                if (dReason) dReason.innerText = 'Add footage to the timeline to generate AI hook and retention analysis.';
                const dCap = document.getElementById('diag-caption');
                if (dCap) dCap.value = '';
            }

            function resetToDemoTimeline() {
                clearTimeline();
            }

            function resetTimeline() {
                clearTimeline();
            }

            function renderMediaPool(files) {
                const grid = document.getElementById('clip-grid');
                if (!grid) return;
                let filtered = files || [];

                // 1. Filter by Folder
                if (activeFilters.folder && activeFilters.folder !== 'all') {
                    filtered = filtered.filter(f => f.folder === activeFilters.folder);
                }

                // 2. Filter by Media Type
                if (activeFilters.type) {
                    filtered = filtered.filter(f => f.media_type === activeFilters.type);
                }

                // 3. Filter by Duration
                if (activeFilters.duration) {
                    if (activeFilters.duration === 'short') {
                        filtered = filtered.filter(f => (f.duration || 3) < 3.0);
                    } else if (activeFilters.duration === 'medium') {
                        filtered = filtered.filter(f => (f.duration || 3) >= 3.0 && (f.duration || 3) <= 8.0);
                    } else if (activeFilters.duration === 'long') {
                        filtered = filtered.filter(f => (f.duration || 3) > 8.0);
                    }
                }

                // 4. Filter by Search Query
                if (activeFilters.search) {
                    filtered = filtered.filter(f => f.name.toLowerCase().includes(activeFilters.search));
                }

                if (filtered.length === 0) {
                    const folderLabel = activeFilters.folder !== 'all' ? `folder '${activeFilters.folder}'` : 'library';
                    grid.innerHTML = `<div style="grid-column:1/-1; color:var(--text-muted); text-align:center; padding:32px 16px; font-size:12px;">
                        No media matching current filters in ${folderLabel}. Drop videos/photos above or use YouTube Clipper.
                        <div style="margin-top:10px;">
                            <button class="btn btn-secondary btn-sm" onclick="clearAllFilters()">Reset Filters</button>
                        </div>
                    </div>`;
                    return;
                }

                grid.innerHTML = filtered.map((f, i) => {
                    const isImg = f.media_type === 'image';
                    const folderOptions = rawMediaFolders.map(fo => 
                        `<option value="${fo}" ${f.folder === fo ? 'selected' : ''}>${fo}</option>`
                    ).join('');

                    return `
                        <div class="clip-card" draggable="true" ondragstart="onClipCardDragStart(event, '${f.name}')" ondblclick="addClipToTimeline('${f.name}', '${f.media_type}', ${f.duration || 3.0})" onclick="previewMediaInPlayer('${f.url}', '${f.media_type}', '${f.name}')" title="Double click to add to timeline or drag directly onto the timeline track">
                            <div class="clip-thumb-wrap" 
                                 onmouseenter="${isImg ? '' : 'playClipHover(this)'}" 
                                 onmouseleave="${isImg ? '' : 'stopClipHover(this)'}">
                                ${isImg ? 
                                    `<img class="clip-thumb-img" src="${f.url}" alt="${f.name}">` : 
                                    `<video class="clip-thumb-video" poster="${f.thumb_url || ''}" src="${f.url}#t=0.5" muted loop preload="metadata" playsinline></video>`
                                }
                                <span class="clip-type-pill ${isImg ? 'pill-image' : 'pill-video'}">${isImg ? 'PHOTO' : 'VIDEO'}</span>
                                <span class="clip-time-badge">${formatSeconds(f.duration)}</span>
                                <button class="clip-del-badge" type="button" title="Delete permanently from disk" onclick="event.stopPropagation(); deleteClip('${f.name}')">
                                    <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5">
                                        <line x1="18" y1="6" x2="6" y2="18"></line>
                                        <line x1="6" y1="6" x2="18" y2="18"></line>
                                    </svg>
                                </button>
                            </div>
                            <div class="clip-meta-bar">
                                <div class="clip-title-row">
                                    <span class="clip-title-text" title="${f.name}">${f.name}</span>
                                </div>
                                <div class="clip-folder-row" onclick="event.stopPropagation();">
                                    <span class="clip-folder-lbl">Folder</span>
                                    <select class="clip-folder-select" onchange="moveClipToFolder('${f.name}', this.value)">
                                        ${folderOptions}
                                    </select>
                                </div>
                                <div class="clip-actions-row" onclick="event.stopPropagation();">
                                    <button class="btn-clip-add" type="button" onclick="addClipToTimeline('${f.name}', '${f.media_type}', ${f.duration || 3.0})">+ Add to Timeline</button>
                                    <div class="clip-secondary-row">
                                        <button class="btn-clip-preview" type="button" onclick="previewMediaInPlayer('${f.url}', '${f.media_type}', '${f.name}')">Preview</button>
                                        <button class="btn-clip-del" type="button" title="Delete permanently from disk" onclick="deleteClip('${f.name}')">Delete File</button>
                                    </div>
                                </div>
                            </div>
                        </div>
                    `;
                }).join('');
            }

            function playClipHover(wrap) {
                const vid = wrap.querySelector('video');
                if (vid) vid.play().catch(e => {});
            }

            function stopClipHover(wrap) {
                const vid = wrap.querySelector('video');
                if (vid) {
                    vid.pause();
                    vid.currentTime = 0;
                }
            }

            function previewMediaInPlayer(url, type, title, startTrim, autoPlay = false) {
                const empty = document.getElementById('player-empty-state');
                if (empty) empty.style.display = 'none';

                const p = document.getElementById('player');
                const pImg = document.getElementById('player-img');
                const pLbl = document.getElementById('player-label');

                if (type === 'image') {
                    if (p) {
                        p.style.display = 'none';
                        p.pause();
                    }
                    if (pImg) {
                        pImg.style.display = 'block';
                        pImg.src = url;
                    }
                    if (pLbl) pLbl.innerText = `PHOTO: ${title}`;
                } else {
                    if (pImg) pImg.style.display = 'none';
                    if (p) {
                        p.style.display = 'block';
                        const seekTarget = (startTrim !== undefined && startTrim !== null) ? Math.max(0.01, startTrim) : 0.01;
                        if (p.getAttribute('data-loaded-src') !== url) {
                            p.setAttribute('data-loaded-src', url);
                            p.src = url;
                            p.load();
                            p.currentTime = seekTarget;
                        } else if (startTrim !== undefined && startTrim !== null) {
                            p.currentTime = seekTarget;
                        }
                        if (autoPlay && isPlaying) {
                            p.play().catch(e => {});
                        } else if (!isPlaying) {
                            p.pause();
                        }
                        if (selectedClipIdx >= 0 && selectedClipIdx < timelineClips.length) {
                            applyPlayerTargetZoom(timelineClips[selectedClipIdx]);
                        }
                    }
                    if (pLbl) pLbl.innerText = `VIDEO: ${title}`;
                }
            }

            async function deleteClip(filename) {
                if (!confirm(`Permanently delete '${filename}' from disk? This cannot be undone.`)) return;
                try {
                    const res = await fetch('/api/editor/delete-file', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ filename })
                    });
                    if (res.ok) {
                        hasUserModifiedTimeline = true;
                        timelineClips = timelineClips.filter(c => c.filename !== filename);
                        if (selectedClipIdx >= timelineClips.length) selectedClipIdx = Math.max(0, timelineClips.length - 1);
                        await loadRawFiles();
                        renderTimeline();
                        updateClipInspector();
                        if (timelineClips.length === 0) {
                            clearPlayerToEmpty();
                        } else if (selectedClipIdx >= 0 && timelineClips[selectedClipIdx]) {
                            const sc = timelineClips[selectedClipIdx];
                            previewMediaInPlayer(`/media/${sc.filename}`, sc.media_type, sc.filename, sc.start_trim || 0, false);
                        }
                        logTerm(`Permanently deleted '${filename}' from disk.`);
                    } else {
                        alert('Delete failed.');
                    }
                } catch(e) {
                    alert('Delete error: ' + e.message);
                }
            }

            async function clearMediaPool() {
                await clearCurrentFolder();
            }

            // ==========================================
            // CAPTIONS & SUBTITLE ENGINE
            // ==========================================

            function setCaptionPosition(pos) {
                captionPosition = pos;
                document.getElementById('pos-smart').classList.toggle('active', pos === 'smart');
                document.getElementById('pos-top').classList.toggle('active', pos === 'top');
                document.getElementById('pos-middle').classList.toggle('active', pos === 'middle');
                document.getElementById('pos-bottom').classList.toggle('active', pos === 'bottom');

                updateLiveSubtitleStyle();
            }

            function applyCaptionPreset() {
                const preset = document.getElementById('select-caption-preset').value;
                captionPreset = preset;
                const fontSel = document.getElementById('select-caption-font');
                const sizeInp = document.getElementById('input-caption-size');
                const baseCol = document.getElementById('color-caption-base');
                const hlCol = document.getElementById('color-caption-hl');

                if (preset === 'hormozi') {
                    fontSel.value = 'Impact';
                    sizeInp.value = 48;
                    baseCol.value = '#ffffff';
                    hlCol.value = '#ffff00';
                } else if (preset === 'slumart') {
                    fontSel.value = 'Impact';
                    sizeInp.value = 50;
                    baseCol.value = '#ffffff';
                    hlCol.value = '#f59e0b';
                } else if (preset === 'mrbeast') {
                    fontSel.value = 'Arial Black';
                    sizeInp.value = 52;
                    baseCol.value = '#ffff00';
                    hlCol.value = '#00ffff';
                } else if (preset === 'tiktok') {
                    fontSel.value = 'Montserrat';
                    sizeInp.value = 44;
                    baseCol.value = '#ffffff';
                    hlCol.value = '#38bdf8';
                } else if (preset === 'cinematic') {
                    fontSel.value = 'Futura';
                    sizeInp.value = 40;
                    baseCol.value = '#f4f4f5';
                    hlCol.value = '#10b981';
                }

                updateLiveSubtitleStyle();
            }

            let isCaptionAnimActive = true;
            let captionAnimInterval = null;
            let currentHlWordIdx = 1;
            let sampleCaptionWords = ["TRANSFORMING", "THIS", "VIRAL", "STREET", "ART"];

            function updateCaptionSampleText(val) {
                const clean = (val || '').trim();
                sampleCaptionWords = clean.length > 0 ? clean.split(/\\s+/) : ["VIRAL", "ART"];
                if (currentHlWordIdx >= sampleCaptionWords.length) currentHlWordIdx = 0;
                renderCaptionSamplePreview();
            }

            function renderCaptionSamplePreview() {
                const box = document.getElementById('caption-preview-text');
                if (!box) return;
                const font = document.getElementById('select-caption-font').value;
                const size = parseInt(document.getElementById('input-caption-size').value, 10);
                const baseCol = document.getElementById('color-caption-base').value;
                const hlCol = document.getElementById('color-caption-hl').value;

                box.style.fontFamily = `"${font}", Impact, sans-serif`;
                box.style.fontSize = `${Math.max(18, Math.round(size * 0.52))}px`;
                box.style.color = baseCol;

                box.innerHTML = sampleCaptionWords.map((word, idx) => {
                    const isHl = (idx === currentHlWordIdx);
                    const colorStyle = isHl ? `color: ${hlCol}; text-shadow: 2px 2px 0 #000, -2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 0 0 16px ${hlCol};` : `color: ${baseCol};`;
                    return `<span class="preview-word ${isHl ? 'hl-word' : ''}" style="${colorStyle}" onclick="selectPreviewWord(${idx})">${word}</span>`;
                }).join(' ');

                // Also update on video player if on caps tab and not playing
                if (currentSubTab === 'caps' && !isPlaying) {
                    const subOverlay = document.getElementById('player-sub-overlay');
                    if (subOverlay && (!captionLines || captionLines.length === 0)) {
                        subOverlay.style.display = 'block';
                        subOverlay.style.fontFamily = `"${font}", Impact, sans-serif`;
                        subOverlay.style.fontSize = `${Math.round(size * 0.55)}px`;
                        subOverlay.style.color = baseCol;
                        let effPos = captionPosition === 'smart' ? detectedVideoPlacement : captionPosition;
                        subOverlay.className = `player-subtitle-overlay sub-pos-${effPos}`;
                        subOverlay.innerHTML = sampleCaptionWords.map((word, idx) => {
                            const isHl = (idx === currentHlWordIdx);
                            const c = isHl ? `color:${hlCol}; font-weight:900; transform:scale(1.15); display:inline-block; text-shadow:2px 2px 0 #000,-2px -2px 0 #000,2px -2px 0 #000,-2px 2px 0 #000,0 0 14px ${hlCol};` : `color:${baseCol}; display:inline-block;`;
                            return `<span style="${c}">${word}</span>`;
                        }).join(' ');
                    }
                }
            }

            function selectPreviewWord(idx) {
                currentHlWordIdx = idx;
                renderCaptionSamplePreview();
            }

            function toggleCaptionWordAnim() {
                isCaptionAnimActive = !isCaptionAnimActive;
                const btn = document.getElementById('btn-toggle-word-anim');
                if (btn) {
                    btn.innerText = isCaptionAnimActive ? 'Cycling' : 'Paused';
                    btn.classList.toggle('active', isCaptionAnimActive);
                }
                if (isCaptionAnimActive) {
                    startCaptionAnimTimer();
                } else {
                    stopCaptionAnimTimer();
                }
            }

            function startCaptionAnimTimer() {
                if (captionAnimInterval) clearInterval(captionAnimInterval);
                captionAnimInterval = setInterval(() => {
                    if (!isCaptionAnimActive || sampleCaptionWords.length === 0) return;
                    currentHlWordIdx = (currentHlWordIdx + 1) % sampleCaptionWords.length;
                    renderCaptionSamplePreview();
                    if (typeof isWordPopSfxEnabled !== 'undefined' && isWordPopSfxEnabled) {
                        try {
                            const snd = new Audio('/sounds/bubble_word_pop.mp3');
                            snd.volume = 0.25;
                            snd.play().catch(e => {});
                        } catch(e) {}
                    }
                }, 900);
            }

            function stopCaptionAnimTimer() {
                if (captionAnimInterval) {
                    clearInterval(captionAnimInterval);
                    captionAnimInterval = null;
                }
            }

            function updateLiveSubtitleStyle() {
                const overlay = document.getElementById('player-sub-overlay');
                const font = document.getElementById('select-caption-font').value;
                const size = document.getElementById('input-caption-size').value;
                const baseCol = document.getElementById('color-caption-base').value;
                const hlCol = document.getElementById('color-caption-hl').value;
                document.getElementById('lbl-font-size').innerText = `${size}px`;

                overlay.style.fontFamily = `"${font}", Impact, sans-serif`;
                overlay.style.fontSize = `${Math.round(size * 0.55)}px`; // scaled for preview
                overlay.style.color = baseCol;

                // Position class
                let effPos = captionPosition;
                if (effPos === 'smart') {
                    effPos = detectedVideoPlacement;
                }

                overlay.className = `player-subtitle-overlay sub-pos-${effPos}`;

                // Update timeline label
                document.getElementById('tl-caption-label').innerText = `Dynamic Auto-Captions (${font} • ${effPos.toUpperCase()} Placement)`;

                renderCaptionSamplePreview();
            }

            async function generateAutoCaptions() {
                const btn = document.getElementById('btn-transcribe');
                const status = document.getElementById('transcribe-status');
                const placeBox = document.getElementById('caps-placement-box');
                const placeTxt = document.getElementById('caps-placement-text');

                btn.innerText = 'Transcribing with CineCut Speech AI...';
                btn.disabled = true;
                status.innerText = 'Analyzing speech & video content...';

                try {
                    const selectedClip = (selectedClipIdx >= 0 && timelineClips[selectedClipIdx]) ? timelineClips[selectedClipIdx] : null;
                    const firstVid = timelineClips.find(c => c.media_type === 'video');
                    const targetFn = (selectedClip && selectedClip.media_type === 'video') ? selectedClip.filename : (firstVid ? firstVid.filename : 'sample_test.mp4');

                    const res = await fetch('/api/editor/transcribe-captions', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            filename: targetFn,
                            timeline_clips: timelineClips
                        })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    
                    if (d.status === 'success') {
                        detectedVideoPlacement = d.detected_placement || 'top';
                        placeBox.style.display = 'block';
                        placeTxt.innerText = `${d.placement_reason} (Auto-Set to ${detectedVideoPlacement.toUpperCase()})`;

                        if (captionPosition === 'smart') {
                            setCaptionPosition('smart');
                        }

                        // Populate lines
                        if (d.segments && d.segments.length > 0) {
                            captionLines = d.segments.map((s, idx) => ({
                                id: idx,
                                start: parseFloat(s.start),
                                end: parseFloat(s.end),
                                text: String(s.text).trim().toUpperCase()
                            }));
                        }

                        // Update AI Director diagnostics from response
                        if (d.ai_insights) {
                            if (d.ai_insights.retention_score) {
                                document.getElementById('diag-score').innerText = `RETENTION: ${d.ai_insights.retention_score} / 100`;
                            }
                            if (d.ai_insights.hook_text) {
                                document.getElementById('diag-hook').innerText = `"${d.ai_insights.hook_text}"`;
                            }
                            if (d.ai_insights.hook_reasoning) {
                                document.getElementById('diag-reason').innerText = d.ai_insights.hook_reasoning;
                            }
                            if (d.ai_insights.caption) {
                                document.getElementById('diag-caption').value = `${d.ai_insights.caption} ${(d.ai_insights.hashtags || []).join(' ')}`;
                            }
                            logTerm(`Local AI Director (CineCut 3B): Hook "${d.ai_insights.hook_text}" | Score ${d.ai_insights.retention_score}/100`);
                        }

                        renderCaptionLines();
                        updateLiveSubtitleStyle();
                        status.innerText = `Transcribed ${captionLines.length} lines!`;
                    }
                } catch(e) {
                    status.innerText = 'Transcription error: ' + e.message;
                } finally {
                    btn.innerText = 'Auto-Generate Captions with AI';
                    btn.disabled = false;
                }
            }

            async function runAiDirector() {
                const btn = document.getElementById('btn-run-director');
                btn.innerText = 'Analyzing with CineCut 3B...';
                btn.disabled = true;

                try {
                    const firstVid = timelineClips.find(c => c.media_type === 'video');
                    const targetFn = firstVid ? firstVid.filename : 'sample_test.mp4';

                    const res = await fetch('/api/editor/ai-director-analyze', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            filename: targetFn,
                            timeline_clips: timelineClips,
                            caption_lines: captionLines
                        })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (d.status === 'success') {
                        document.getElementById('diag-score').innerText = `RETENTION: ${d.retention_score || 92} / 100`;
                        document.getElementById('diag-hook').innerText = `"${d.hook_text}"`;
                        document.getElementById('diag-reason').innerText = d.hook_reasoning;
                        document.getElementById('diag-caption').value = `${d.caption} ${(d.hashtags || []).join(' ')}`;
                        logTerm(`AI Director (CineCut 3B): Hook "${d.hook_text}" (Score: ${d.retention_score}/100)`);
                    }
                } catch(e) {
                    logTerm(`AI Director error: ${e.message}`);
                } finally {
                    btn.innerText = 'Run Local AI Director (CineCut 3B)';
                    btn.disabled = false;
                }
            }

            function renderCaptionLines() {
                const container = document.getElementById('caps-lines-container');
                if (!captionLines || captionLines.length === 0) {
                    container.innerHTML = '<div style="color:var(--text-muted); padding:8px; text-align:center;">No captions yet. Click Auto-Generate above.</div>';
                    return;
                }

                container.innerHTML = captionLines.map((line, idx) => `
                    <div class="sub-line-row">
                        <span class="sub-time-badge" onclick="seekTimelineTo(${line.start})" title="Click to seek">
                            ${formatSeconds(line.start)}
                        </span>
                        <input type="text" value="${line.text}" oninput="captionLines[${idx}].text = this.value; updateOverlayText();" style="flex:1; padding:4px 8px; font-weight:700;">
                        <button class="clip-del-btn" onclick="removeCaptionLine(${idx})">×</button>
                    </div>
                `).join('');

                updateOverlayText();
            }

            function updateOverlayText() {
                const overlay = document.getElementById('player-sub-overlay');
                // Find line active at playheadSec
                const line = captionLines.find(l => playheadSec >= l.start && playheadSec <= l.end);
                if (line && line.text) {
                    const hlCol = document.getElementById('color-caption-hl').value;
                    const words = line.text.split(' ');
                    if (words.length > 1) {
                        overlay.innerHTML = `<span style="color:${hlCol};">${words[0]}</span> ${words.slice(1).join(' ')}`;
                    } else {
                        overlay.innerHTML = `<span style="color:${hlCol};">${line.text}</span>`;
                    }
                    overlay.style.display = 'block';
                } else if (captionLines.length > 0) {
                    overlay.innerText = captionLines[0].text;
                    overlay.style.display = 'block';
                } else {
                    overlay.style.display = 'none';
                }
            }

            function addCaptionLine() {
                const lastEnd = captionLines.length > 0 ? captionLines[captionLines.length - 1].end : 0.0;
                captionLines.push({
                    id: captionLines.length,
                    start: lastEnd,
                    end: lastEnd + 2.5,
                    text: "NEW CAPTION LINE"
                });
                renderCaptionLines();
            }

            function removeCaptionLine(idx) {
                captionLines.splice(idx, 1);
                renderCaptionLines();
            }

            // TIMELINE MANIPULATION
            function addClipToTimeline(filename, mediaType, duration, insertIndex) {
                const raw = (rawMediaFiles || []).find(f => f.name === filename);
                const sourceDur = (raw && raw.duration) ? raw.duration : (mediaType === 'image' ? 30.0 : 10.0);
                duration = duration || (mediaType === 'image' ? 3.0 : Math.min(4.0, sourceDur));
                const newClip = {
                    filename,
                    media_type: mediaType || 'video',
                    source_duration: sourceDur,
                    duration: duration,
                    start_trim: 0.0,
                    end_trim: duration,
                    ken_burns: true,
                    speed: 1.0,
                    reframe_mode: 'smart_auto',
                    zoom_level: 1.0,
                    role: 'body'
                };
                if (insertIndex !== undefined && insertIndex !== null && insertIndex >= 0 && insertIndex < timelineClips.length) {
                    timelineClips.splice(insertIndex, 0, newClip);
                    selectedClipIdx = insertIndex;
                } else {
                    timelineClips.push(newClip);
                    selectedClipIdx = timelineClips.length - 1;
                }
                hasUserModifiedTimeline = true;
                renderTimeline();
                updateClipInspector();
                previewMediaInPlayer(`/media/${filename}`, mediaType, filename, 0.0, false);
                logTerm(`Added '${filename}' to timeline at #${selectedClipIdx + 1}.`);
            }

            let musicStartSec = 0.0;
            let musicDurationSec = null;
            let blurDurationSec = 0.45;
            let captionStartSec = 0.0;
            let captionEndSec = null;
            let selectedTrackBlock = 'clip'; // 'clip' | 'music' | 'blur' | 'captions'

            function selectTrackBlock(type) {
                if (document.activeElement && (document.activeElement.tagName === 'INPUT' || document.activeElement.tagName === 'TEXTAREA')) {
                    document.activeElement.blur();
                }
                selectedTrackBlock = type;
                document.querySelectorAll('.tl-music-block, .tl-overlay-block').forEach(el => el.classList.remove('selected'));
                document.querySelectorAll('.tl-clip-block').forEach(el => el.classList.remove('selected'));
                if (type === 'music') {
                    const el = document.getElementById('tl-music-item');
                    if (el) el.classList.add('selected');
                } else if (type === 'blur') {
                    const el = document.getElementById('tl-blur-item');
                    if (el) el.classList.add('selected');
                } else if (type === 'captions') {
                    const el = document.getElementById('tl-caption-block');
                    if (el) el.classList.add('selected');
                }
                updateClipInspector();
            }

            function selectClip(index) {
                if (document.activeElement && (document.activeElement.tagName === 'INPUT' || document.activeElement.tagName === 'TEXTAREA')) {
                    document.activeElement.blur();
                }
                if (index < 0 || index >= timelineClips.length) return;
                selectedTrackBlock = 'clip';
                selectedClipIdx = index;
                document.querySelectorAll('.tl-music-block, .tl-overlay-block').forEach(el => el.classList.remove('selected'));
                document.querySelectorAll('.tl-clip-block').forEach((el, i) => {
                    el.classList.toggle('selected', i === index);
                });
                updateClipInspector();
                const c = timelineClips[index];
                if (c) {
                    let clipStart = 0;
                    for (let j = 0; j < index; j++) clipStart += timelineClips[j].duration;
                    seekTimelineTo(clipStart);
                }
            }

            function updateClipInspector() {
                const insp = document.getElementById('clip-inspector');
                const actDiv = document.getElementById('insp-actions');
                const vidCtrl = document.getElementById('insp-video-controls');
                const imgCtrl = document.getElementById('insp-image-controls');
                const musCtrl = document.getElementById('insp-music-controls');
                const blurCtrl = document.getElementById('insp-blur-controls');
                if (!insp) return;

                vidCtrl.style.display = 'none';
                imgCtrl.style.display = 'none';
                if (musCtrl) musCtrl.style.display = 'none';
                if (blurCtrl) blurCtrl.style.display = 'none';
                if (actDiv) actDiv.style.display = 'none';

                if (selectedTrackBlock === 'music') {
                    insp.style.display = 'flex';
                    const pill = document.getElementById('insp-type-pill');
                    if (pill) {
                        pill.style.display = 'inline-flex';
                        pill.className = 'insp-badge badge-music';
                        pill.style.background = '';
                        pill.style.color = '';
                        pill.innerText = 'TRACK A1: MUSIC';
                    }
                    const totalDur = getTotalTimelineDuration();
                    const sourceDur = getActiveMusicTrackSourceDuration();
                    const maxAllowed = Math.min(sourceDur, Math.max(0.5, totalDur - musicStartSec));
                    const dur = (musicDurationSec !== null && musicDurationSec > 0) ? Math.min(musicDurationSec, maxAllowed) : maxAllowed;
                    musicDurationSec = dur;
                    const musicSel = document.getElementById('select-music-track');
                    const trackName = (musicSel && musicSel.value) ? musicSel.value : 'Background Music';
                    document.getElementById('insp-title').innerText = `Music: ${trackName} (${dur.toFixed(1)}s / Source Max: ${sourceDur.toFixed(1)}s)`;
                    if (musCtrl) {
                        musCtrl.style.display = 'flex';
                        const startInput = document.getElementById('insp-music-start');
                        const durInput = document.getElementById('insp-music-dur');
                        startInput.value = musicStartSec.toFixed(1);
                        startInput.max = Math.max(0.0, totalDur - 0.5).toFixed(1);
                        durInput.value = dur.toFixed(1);
                        durInput.max = maxAllowed.toFixed(1);
                    }
                    return;
                }

                if (selectedTrackBlock === 'blur') {
                    insp.style.display = 'flex';
                    const pill = document.getElementById('insp-type-pill');
                    if (pill) {
                        pill.style.display = 'inline-flex';
                        pill.className = 'insp-badge badge-fx';
                        pill.style.background = '';
                        pill.style.color = '';
                        pill.innerText = 'TRACK O1: BLUR-IN';
                    }
                    document.getElementById('insp-title').innerText = `Blur-In Intro Transition (${blurDurationSec.toFixed(2)}s)`;
                    if (blurCtrl) {
                        blurCtrl.style.display = 'flex';
                        document.getElementById('insp-blur-dur').value = blurDurationSec.toFixed(2);
                    }
                    return;
                }

                if (selectedTrackBlock === 'captions') {
                    insp.style.display = 'flex';
                    const pill = document.getElementById('insp-type-pill');
                    if (pill) {
                        pill.style.display = 'inline-flex';
                        pill.className = 'insp-badge badge-fx';
                        pill.style.background = '';
                        pill.style.color = '';
                        pill.innerText = 'TRACK O1: CAPTIONS';
                    }
                    const cEnd = (captionEndSec !== null) ? captionEndSec : getTotalTimelineDuration();
                    document.getElementById('insp-title').innerText = `AI Auto-Captions (${captionStartSec.toFixed(1)}s - ${cEnd.toFixed(1)}s)`;
                    return;
                }

                if (timelineClips.length === 0 || selectedClipIdx < 0 || selectedClipIdx >= timelineClips.length) {
                    insp.style.display = 'flex';
                    const pill = document.getElementById('insp-type-pill');
                    if (pill) {
                        pill.style.display = 'none';
                        pill.innerText = '';
                    }
                    const titleEl = document.getElementById('insp-title');
                    if (titleEl) {
                        if (timelineClips.length === 0) {
                            titleEl.innerHTML = '<span style="color:var(--text-muted);">Timeline empty. Add media from the bin or run AI Auto-Edit below.</span>';
                        } else {
                            titleEl.innerText = 'Select a clip or music block below to adjust start/end trim, cut, or duration';
                        }
                    }
                    return;
                }

                insp.style.display = 'flex';
                if (actDiv) actDiv.style.display = 'flex';

                const c = timelineClips[selectedClipIdx];
                const isImg = (c.media_type === 'image');

                document.getElementById('insp-title').innerText = `${c.filename} (#${selectedClipIdx + 1})`;
                const pill = document.getElementById('insp-type-pill');
                if (pill) {
                    pill.style.display = 'inline-flex';
                    pill.style.background = '';
                    pill.style.color = '';
                    pill.className = `insp-badge ${isImg ? 'badge-image' : 'badge-video'}`;
                    pill.innerText = isImg ? 'PHOTO' : 'VIDEO';
                }

                const roleVal = c.role || (
                    /splash|intro|logo|title|badge|brand/i.test(c.filename) ? 'intro_splash' :
                    /outro|end|cta|subscribe|credits/i.test(c.filename) ? 'outro_splash' : 'body'
                );
                c.role = roleVal;
                const vidRole = document.getElementById('insp-video-role');
                if (vidRole) vidRole.value = roleVal;
                const imgRole = document.getElementById('insp-image-role');
                if (imgRole) imgRole.value = roleVal;

                if (isImg) {
                    imgCtrl.style.display = 'flex';
                    document.getElementById('insp-img-slider').value = c.duration;
                    document.getElementById('insp-img-num').value = c.duration.toFixed(1);
                    document.getElementById('insp-ken-burns').checked = !!c.ken_burns;
                } else {
                    vidCtrl.style.display = 'flex';
                    const raw = (typeof rawMediaFiles !== 'undefined' && Array.isArray(rawMediaFiles)) 
                        ? rawMediaFiles.find(f => f.name === c.filename) 
                        : null;
                    const sourceDur = (c.source_duration && c.source_duration > 0) 
                        ? c.source_duration 
                        : ((raw && raw.duration) ? raw.duration : 10.0);
                    c.source_duration = sourceDur;

                    // Immediately enforce clamp on end_trim and duration if it was stretched beyond source
                    if (c.end_trim !== undefined && c.end_trim > sourceDur) {
                        c.end_trim = sourceDur;
                        c.duration = Math.round((c.end_trim - (c.start_trim || 0.0)) * 10) / 10;
                    }
                    if (c.duration > sourceDur - (c.start_trim || 0.0)) {
                        c.duration = Math.round((sourceDur - (c.start_trim || 0.0)) * 10) / 10;
                        c.end_trim = sourceDur;
                    }

                    const startVal = c.start_trim || 0.0;
                    const endVal = (c.end_trim !== undefined) ? c.end_trim : Math.min(sourceDur, startVal + c.duration);
                    c.start_trim = startVal;
                    c.end_trim = endVal;

                    const startInput = document.getElementById('insp-trim-start');
                    const endInput = document.getElementById('insp-trim-end');
                    const durInput = document.getElementById('insp-clip-dur');

                    startInput.value = startVal.toFixed(1);
                    startInput.max = Math.max(0.0, endVal - 0.2).toFixed(1);

                    endInput.value = endVal.toFixed(1);
                    endInput.max = sourceDur.toFixed(1);

                    durInput.value = c.duration.toFixed(1);
                    durInput.max = Math.max(0.2, sourceDur - startVal).toFixed(1);

                    document.getElementById('insp-speed').value = String(c.speed || 1.0);
                    const reframeSel = document.getElementById('insp-reframe');
                    if (reframeSel) reframeSel.value = c.reframe_mode || 'smart_auto';
                    const zoomSel = document.getElementById('insp-zoom');
                    if (zoomSel) zoomSel.value = String(c.zoom_level || '1.0');

                    const hintEl = document.getElementById('insp-source-dur-hint');
                    if (hintEl) {
                        hintEl.innerText = `(Source Max: ${sourceDur.toFixed(1)}s)`;
                    }

                    applyPlayerTargetZoom(c);
                }
            }

            function updateSelectedClipReframe(val) {
                const c = timelineClips[selectedClipIdx];
                if (!c) return;
                c.reframe_mode = val;
                hasUserModifiedTimeline = true;
                applyPlayerTargetZoom(c);
                logTerm(`Clip #${selectedClipIdx + 1} target reframe set to: ${val}`);
            }

            function updateSelectedClipZoom(val) {
                const c = timelineClips[selectedClipIdx];
                if (!c) return;
                c.zoom_level = (val === 'push_in') ? 'push_in' : (parseFloat(val) || 1.0);
                hasUserModifiedTimeline = true;
                applyPlayerTargetZoom(c);
                logTerm(`Clip #${selectedClipIdx + 1} zoom set to: ${val}`);
            }

            function updateSelectedClipRole(val) {
                if (selectedClipIdx < 0 || selectedClipIdx >= timelineClips.length) return;
                const c = timelineClips[selectedClipIdx];
                c.role = val;
                hasUserModifiedTimeline = true;
                renderTimeline();
                if (typeof updateMusicTrackUI === 'function') updateMusicTrackUI();
                logTerm(`Clip #${selectedClipIdx + 1} (${c.filename}) role set to: ${val}`);
            }

            function applyPlayerTargetZoom(c) {
                const p = document.getElementById('player');
                if (!p || !c) return;
                const reframe = c.reframe_mode || 'smart_auto';
                const zoom = c.zoom_level || 1.0;

                if (reframe === 'fit_blur') {
                    p.style.objectFit = 'contain';
                    p.style.objectPosition = 'center center';
                    p.style.transform = 'scale(1.0)';
                    return;
                }

                p.style.objectFit = 'cover';

                if (reframe === 'left') {
                    p.style.objectPosition = '22% center';
                } else if (reframe === 'right') {
                    p.style.objectPosition = '78% center';
                } else if (reframe === 'smart_auto') {
                    const pct = (c.target_x_pct !== undefined) ? c.target_x_pct : 50;
                    p.style.objectPosition = `${pct}% center`;
                    if (c.target_x_pct === undefined && c.media_type !== 'image') {
                        autoDetectClipTarget(c);
                    }
                } else {
                    p.style.objectPosition = 'center center';
                }

                if (zoom === 'push_in') {
                    p.style.transform = 'scale(1.10)';
                } else {
                    const zFloat = parseFloat(zoom) || 1.0;
                    p.style.transform = `scale(${zFloat})`;
                }
            }

            async function autoDetectClipTarget(c) {
                if (!c || c.media_type === 'image' || c.target_x_pct !== undefined) return;
                try {
                    const res = await fetch('/api/editor/detect-target', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            filename: c.filename,
                            start_trim: c.start_trim || 0.0,
                            end_trim: c.end_trim || null
                        })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok && d.status === 'success') {
                        c.target_x = d.target_x;
                        c.target_x_pct = d.target_x_pct;
                        if (selectedClipIdx >= 0 && timelineClips[selectedClipIdx] === c) {
                            applyPlayerTargetZoom(c);
                        }
                    }
                } catch (e) {}
            }

            function getActiveMusicTrackSourceDuration() {
                const musicSel = document.getElementById('select-music-track');
                const trackId = (musicSel && musicSel.value && musicSel.value !== 'none') ? musicSel.value : null;
                if (!trackId) return 0.0;
                const match = (typeof loadedMusicTracks !== 'undefined' && loadedMusicTracks) ? loadedMusicTracks.find(t => t.id === trackId) : null;
                if (match && match.duration && match.duration > 0) {
                    return match.duration;
                }
                return 60.0;
            }

            function updateMusicStartFromInspector(val) {
                const totalDur = getTotalTimelineDuration();
                musicStartSec = Math.max(0.0, Math.min(Math.max(0.0, totalDur - 0.5), parseFloat(val) || 0.0));
                hasUserModifiedTimeline = true;
                updateMusicTrackUI();
                updateClipInspector();
            }

            function updateMusicDurFromInspector(val) {
                const totalDur = getTotalTimelineDuration();
                const sourceDur = getActiveMusicTrackSourceDuration();
                const maxAllowed = Math.min(sourceDur, Math.max(0.5, totalDur - musicStartSec));
                const parsed = parseFloat(val) || 1.0;
                musicDurationSec = Math.max(0.5, Math.min(maxAllowed, parsed));
                hasUserModifiedTimeline = true;
                updateMusicTrackUI();
                updateClipInspector();
            }

            function fitMusicToTimeline() {
                musicStartSec = 0.0;
                const totalDur = getTotalTimelineDuration();
                const sourceDur = getActiveMusicTrackSourceDuration();
                musicDurationSec = Math.min(sourceDur, totalDur);
                hasUserModifiedTimeline = true;
                updateMusicTrackUI();
                updateClipInspector();
                logTerm(`Fitted music to total video length: ${musicDurationSec.toFixed(1)}s (Source: ${sourceDur.toFixed(1)}s)`);
            }

            function updateBlurDurFromInspector(val) {
                blurDurationSec = Math.max(0.1, Math.min(5.0, parseFloat(val) || 0.45));
                hasUserModifiedTimeline = true;
                updateMusicTrackUI();
            }

            function updateImageDuration(val) {
                const c = timelineClips[selectedClipIdx];
                if (!c) return;
                const dur = Math.max(0.3, Math.min(60.0, parseFloat(val) || 1.0));
                c.duration = Math.round(dur * 10) / 10;
                c.end_trim = c.duration;
                document.getElementById('insp-img-slider').value = c.duration;
                document.getElementById('insp-img-num').value = c.duration.toFixed(1);
                hasUserModifiedTimeline = true;
                renderTimeline();
                updateClipInspector();
            }

function removeTransitionFromModal() {
                if (activeTransitionCutIdx >= 0 && activeTransitionCutIdx < timelineClips.length - 1) {
                    timelineClips[activeTransitionCutIdx].transition_out = {
                        type: 'cut',
                        duration: 0.0,
                        sfx: 'none'
                    };
                    logTerm(`Reverted Cut #${activeTransitionCutIdx + 1} to straight cut.`);
                }
                hasUserModifiedTimeline = true;
                closeTransitionModal();
                renderTimeline();
            }

            function updateKenBurns(val) {
                const c = timelineClips[selectedClipIdx];
                if (c) {
                    c.ken_burns = val;
                    hasUserModifiedTimeline = true;
                }
            }

            function updateSelectedClipStart(val) {
                const c = timelineClips[selectedClipIdx];
                if (!c) return;
                const isImg = (c.media_type === 'image');
                if (isImg) return;
                const raw = (typeof rawMediaFiles !== 'undefined' && Array.isArray(rawMediaFiles)) 
                    ? rawMediaFiles.find(f => f.name === c.filename) 
                    : null;
                const maxDur = (c.source_duration && c.source_duration > 0) ? c.source_duration : ((raw && raw.duration) ? raw.duration : 10.0);
                c.source_duration = maxDur;
                const currentEnd = (c.end_trim !== undefined) ? Math.min(maxDur, c.end_trim) : Math.min(maxDur, (c.start_trim || 0.0) + c.duration);
                let start = Math.max(0.0, Math.min(currentEnd - 0.2, parseFloat(val) || 0.0));
                c.start_trim = Math.round(start * 10) / 10;
                c.end_trim = Math.round(currentEnd * 10) / 10;
                c.duration = Math.round((c.end_trim - c.start_trim) * 10) / 10;
                hasUserModifiedTimeline = true;
                renderTimeline();
                updateClipInspector();
                updateMusicTrackUI();
            }

            function updateSelectedClipEnd(val) {
                const c = timelineClips[selectedClipIdx];
                if (!c) return;
                const isImg = (c.media_type === 'image');
                const raw = (typeof rawMediaFiles !== 'undefined' && Array.isArray(rawMediaFiles)) 
                    ? rawMediaFiles.find(f => f.name === c.filename) 
                    : null;
                const maxDur = isImg ? 60.0 : ((c.source_duration && c.source_duration > 0) ? c.source_duration : ((raw && raw.duration) ? raw.duration : 10.0));
                c.source_duration = maxDur;
                const start = c.start_trim || 0.0;
                let end = parseFloat(val) || 1.0;
                // STRICT CLAMP: If not image, end CANNOT exceed physical source duration!
                if (!isImg && end > maxDur) {
                    end = maxDur;
                }
                if (end <= start + 0.2) end = Math.min(maxDur, start + 0.2);
                c.end_trim = Math.round(end * 10) / 10;
                c.duration = Math.round((c.end_trim - start) * 10) / 10;
                hasUserModifiedTimeline = true;
                renderTimeline();
                updateClipInspector();
                updateMusicTrackUI();
            }

            function updateSelectedClipDur(val) {
                const c = timelineClips[selectedClipIdx];
                if (!c) return;
                const isImg = (c.media_type === 'image');
                const raw = (typeof rawMediaFiles !== 'undefined' && Array.isArray(rawMediaFiles)) 
                    ? rawMediaFiles.find(f => f.name === c.filename) 
                    : null;
                const maxDur = isImg ? 60.0 : ((c.source_duration && c.source_duration > 0) ? c.source_duration : ((raw && raw.duration) ? raw.duration : 10.0));
                c.source_duration = maxDur;
                const start = c.start_trim || 0.0;
                let dur = parseFloat(val) || 1.0;
                // STRICT CLAMP: If not image, duration cannot exceed source duration - start trim!
                const maxPossibleDur = isImg ? 60.0 : Math.max(0.2, maxDur - start);
                dur = Math.max(0.2, Math.min(maxPossibleDur, dur));
                c.duration = Math.round(dur * 10) / 10;
                c.end_trim = Math.round((start + c.duration) * 10) / 10;
                hasUserModifiedTimeline = true;
                renderTimeline();
                updateClipInspector();
                updateMusicTrackUI();
            }

            function updateSelectedClipSpeed() {
                const c = timelineClips[selectedClipIdx];
                if (!c) return;
                c.speed = parseFloat(document.getElementById('insp-speed').value);
                hasUserModifiedTimeline = true;
            }

            // DRAG TO STRETCH / SHORTEN CLIP FROM EDGES
            function startTrimClip(e, clipIdx, side) {
                e.stopPropagation();
                e.preventDefault();
                const clip = timelineClips[clipIdx];
                if (!clip) return;

                selectedClipIdx = clipIdx;
                selectClip(clipIdx);

                const startX = e.clientX;
                const initialStartTrim = clip.start_trim || 0.0;
                const initialEndTrim = clip.end_trim !== undefined ? clip.end_trim : (initialStartTrim + clip.duration);
                const initialDuration = clip.duration;
                const isImage = (clip.media_type === 'image');

                // Get physical source duration
                const raw = (typeof rawMediaFiles !== 'undefined' && Array.isArray(rawMediaFiles)) 
                    ? rawMediaFiles.find(f => f.name === clip.filename) 
                    : null;
                const physicalSourceDur = (clip.source_duration && clip.source_duration > 0) 
                    ? clip.source_duration 
                    : ((raw && raw.duration) ? raw.duration : (isImage ? 60.0 : initialEndTrim));
                clip.source_duration = physicalSourceDur;

                activeTrim = {
                    clipIdx,
                    side,
                    startX,
                    initialStartTrim,
                    initialEndTrim,
                    initialDuration,
                    isImage,
                    physicalSourceDur
                };

                let tip = document.getElementById('timeline-trim-tooltip');
                if (!tip) {
                    tip = document.createElement('div');
                    tip.id = 'timeline-trim-tooltip';
                    tip.style.position = 'fixed';
                    tip.style.zIndex = '9999';
                    tip.style.background = '#09090b';
                    tip.style.color = '#38bdf8';
                    tip.style.border = '1px solid #38bdf8';
                    tip.style.borderRadius = '4px';
                    tip.style.padding = '4px 8px';
                    tip.style.fontSize = '11px';
                    tip.style.fontWeight = '700';
                    tip.style.fontFamily = 'ui-monospace, monospace';
                    tip.style.pointerEvents = 'none';
                    tip.style.boxShadow = '0 4px 12px rgba(0,0,0,0.5)';
                    document.body.appendChild(tip);
                }
                tip.style.display = 'block';

                const onMove = (moveEvt) => {
                    if (!activeTrim) return;
                    const deltaPx = moveEvt.clientX - activeTrim.startX;
                    const deltaSec = deltaPx / zoomScale;

                    tip.style.left = `${moveEvt.clientX + 14}px`;
                    tip.style.top = `${moveEvt.clientY - 28}px`;

                    if (activeTrim.side === 'right') {
                        if (activeTrim.isImage) {
                            // Photos have no physical end; allow extending freely up to 60s
                            const newDur = Math.max(0.3, Math.min(60.0, activeTrim.initialDuration + deltaSec));
                            clip.duration = Math.round(newDur * 10) / 10;
                            clip.end_trim = clip.duration;
                            tip.innerText = `Duration: ${clip.duration.toFixed(1)}s (Photo)`;
                        } else {
                            // STRICT CLAMPING: Video cannot extend beyond physical source duration!
                            const maxEnd = activeTrim.physicalSourceDur;
                            const minEnd = activeTrim.initialStartTrim + 0.2;
                            const targetEnd = activeTrim.initialEndTrim + deltaSec;
                            const newEnd = Math.max(minEnd, Math.min(maxEnd, targetEnd));

                            clip.end_trim = Math.round(newEnd * 10) / 10;
                            clip.duration = Math.round((clip.end_trim - activeTrim.initialStartTrim) * 10) / 10;
                            
                            const atLimit = (newEnd >= maxEnd - 0.05);
                            tip.innerText = `Trim End: ${clip.end_trim.toFixed(1)}s / ${maxEnd.toFixed(1)}s (Dur: ${clip.duration.toFixed(1)}s)${atLimit ? ' [MAX SOURCE END]' : ''}`;

                            const p = document.getElementById('player');
                            if (p && !isPlaying) {
                                p.currentTime = clip.end_trim;
                            }
                        }
                    } else if (activeTrim.side === 'left') {
                        if (activeTrim.isImage) {
                            const newDur = Math.max(0.3, Math.min(60.0, activeTrim.initialDuration - deltaSec));
                            clip.duration = Math.round(newDur * 10) / 10;
                            clip.end_trim = clip.duration;
                            tip.innerText = `Duration: ${clip.duration.toFixed(1)}s (Photo)`;
                        } else {
                            // Left handle cannot go below 0.0s!
                            const minStart = 0.0;
                            const maxStart = activeTrim.initialEndTrim - 0.2;
                            const targetStart = activeTrim.initialStartTrim + deltaSec;
                            const newStart = Math.max(minStart, Math.min(maxStart, targetStart));

                            clip.start_trim = Math.round(newStart * 10) / 10;
                            clip.duration = Math.round((activeTrim.initialEndTrim - clip.start_trim) * 10) / 10;
                            
                            const atLimit = (newStart <= 0.05);
                            tip.innerText = `Trim Start: ${clip.start_trim.toFixed(1)}s (Dur: ${clip.duration.toFixed(1)}s)${atLimit ? ' [START OF FILE]' : ''}`;

                            const p = document.getElementById('player');
                            if (p && !isPlaying) {
                                p.currentTime = clip.start_trim;
                            }
                        }
                    }

                    const blockEl = document.getElementById(`tl-clip-${activeTrim.clipIdx}`);
                    if (blockEl) {
                        const w = Math.max(16, Math.round(clip.duration * zoomScale));
                        blockEl.style.width = `${w}px`;
                        const durLbl = document.getElementById(`clip-dur-lbl-${activeTrim.clipIdx}`);
                        if (durLbl) durLbl.innerText = `${clip.duration.toFixed(1)}s ${activeTrim.isImage ? '(PHOTO)' : ''}`;
                    }

                    const summary = document.getElementById('timeline-summary');
                    if (summary) {
                        summary.innerText = `${timelineClips.length} clips • ${getTotalTimelineDuration().toFixed(1)}s total`;
                    }

                    hasUserModifiedTimeline = true;
                    updateClipInspector();
                    updateMusicTrackUI();
                };

                const onUp = () => {
                    window.removeEventListener('mousemove', onMove);
                    window.removeEventListener('mouseup', onUp);
                    activeTrim = null;
                    if (tip) tip.style.display = 'none';
                    renderTimeline();
                    updateClipInspector();
                    updateMusicTrackUI();
                };

                window.addEventListener('mousemove', onMove);
                window.addEventListener('mouseup', onUp);
            }

            function splitSelectedClipAtPlayhead() {
                if (timelineClips.length === 0) return alert('Timeline is empty.');

                let targetIdx = -1;
                let accum = 0;
                let splitOffset = 0;

                for (let i = 0; i < timelineClips.length; i++) {
                    const c = timelineClips[i];
                    if (playheadSec >= accum && playheadSec <= accum + c.duration) {
                        targetIdx = i;
                        splitOffset = playheadSec - accum;
                        break;
                    }
                    accum += c.duration;
                }

                if (targetIdx === -1 && selectedClipIdx >= 0 && selectedClipIdx < timelineClips.length) {
                    targetIdx = selectedClipIdx;
                    splitOffset = timelineClips[targetIdx].duration / 2.0;
                }

                if (targetIdx === -1) {
                    targetIdx = 0;
                    splitOffset = timelineClips[0].duration / 2.0;
                }

                const c = timelineClips[targetIdx];
                if (splitOffset <= 0.25 || splitOffset >= c.duration - 0.25) {
                    splitOffset = c.duration / 2.0;
                }

                const firstHalfDur = Math.round(splitOffset * 10) / 10;
                const secondHalfDur = Math.round((c.duration - splitOffset) * 10) / 10;

                const clip1 = {
                    ...c,
                    duration: firstHalfDur,
                    start_trim: c.start_trim || 0.0,
                    end_trim: (c.start_trim || 0.0) + firstHalfDur
                };
                const clip2 = {
                    ...c,
                    duration: secondHalfDur,
                    start_trim: (c.start_trim || 0.0) + firstHalfDur,
                    end_trim: c.end_trim !== undefined ? c.end_trim : ((c.start_trim || 0.0) + c.duration)
                };

                hasUserModifiedTimeline = true;
                timelineClips.splice(targetIdx, 1, clip1, clip2);
                selectedClipIdx = targetIdx + 1;
                renderTimeline();
                updateClipInspector();
                logTerm(`Clip cut into 2 pieces: #${targetIdx + 1} (${firstHalfDur}s) and #${targetIdx + 2} (${secondHalfDur}s)`);
            }

            function duplicateSelectedClip() {
                if (timelineClips.length === 0 || selectedClipIdx < 0) return;
                const c = timelineClips[selectedClipIdx];
                hasUserModifiedTimeline = true;
                timelineClips.splice(selectedClipIdx + 1, 0, { ...c });
                selectedClipIdx++;
                renderTimeline();
                updateClipInspector();
            }

function removeTransitionFromModal() {
                if (activeTransitionCutIdx >= 0 && activeTransitionCutIdx < timelineClips.length - 1) {
                    timelineClips[activeTransitionCutIdx].transition_out = {
                        type: 'cut',
                        duration: 0.0,
                        sfx: 'none'
                    };
                    logTerm(`Reverted Cut #${activeTransitionCutIdx + 1} to straight cut.`);
                }
                hasUserModifiedTimeline = true;
                closeTransitionModal();
                renderTimeline();
            }

            function moveSelectedClip(direction) {
                if (timelineClips.length === 0 || selectedClipIdx < 0) return;
                const newIdx = selectedClipIdx + direction;
                if (newIdx < 0 || newIdx >= timelineClips.length) return;
                hasUserModifiedTimeline = true;
                const item = timelineClips.splice(selectedClipIdx, 1)[0];
                timelineClips.splice(newIdx, 0, item);
                selectedClipIdx = newIdx;
                renderTimeline();
                updateClipInspector();
            }

function removeTransitionFromModal() {
                if (activeTransitionCutIdx >= 0 && activeTransitionCutIdx < timelineClips.length - 1) {
                    timelineClips[activeTransitionCutIdx].transition_out = {
                        type: 'cut',
                        duration: 0.0,
                        sfx: 'none'
                    };
                    logTerm(`Reverted Cut #${activeTransitionCutIdx + 1} to straight cut.`);
                }
                hasUserModifiedTimeline = true;
                closeTransitionModal();
                renderTimeline();
            }

            function deleteSelectedClip() {
                deleteSelectedTimelineItem();
            }

            function deleteSelectedTimelineItem() {
                if (selectedTrackBlock === 'music') {
                    const sel = document.getElementById('select-music-track');
                    if (sel) sel.value = 'none';
                    updateTimelineMusic();
                    musicDurationSec = 0;
                    musicStartSec = 0;
                    hasUserModifiedTimeline = true;
                    updateMusicTrackUI();
                    updateClipInspector();
                    logTerm('Removed background music from Track A1.');
                    return;
                }
                if (selectedTrackBlock === 'blur') {
                    blurDurationSec = 0.0;
                    const chk = document.getElementById('chk-blur');
                    if (chk) chk.checked = false;
                    hasUserModifiedTimeline = true;
                    updateMusicTrackUI();
                    updateClipInspector();
                    logTerm('Removed Blur-In intro from Track O1.');
                    return;
                }
                if (selectedTrackBlock === 'captions') {
                    captionLines = [];
                    renderCaptionLines();
                    updateLiveSubtitleStyle();
                    updateOverlayText();
                    hasUserModifiedTimeline = true;
                    updateClipInspector();
                    logTerm('Removed captions from Track O1.');
                    return;
                }
                // Track V1 clip
                if (timelineClips.length === 0 || selectedClipIdx < 0 || selectedClipIdx >= timelineClips.length) return;
                removeClipAtIndex(selectedClipIdx);
            }

            function clearTimeline() {
                hasUserModifiedTimeline = true;
                timelineClips = [];
                selectedClipIdx = -1;
                pauseTimeline();
                clearPlayerToEmpty();
                renderTimeline();
                updateClipInspector();
                logTerm('Timeline cleared.');
            }

            function getTotalTimelineDuration() {
                return timelineClips.reduce((acc, c) => acc + (c.duration || 0), 0);
            }

            function renderTimeline() {
                const lane = document.getElementById('lane-v1');
                const summary = document.getElementById('timeline-summary');
                const totalDur = getTotalTimelineDuration();

                summary.innerText = `${timelineClips.length} clip${timelineClips.length === 1 ? '' : 's'} • ${totalDur.toFixed(1)}s total`;

                if (timelineClips.length === 0) {
                    lane.innerHTML = `
                        <div class="empty-lane-action" style="display:flex; align-items:center; gap:12px; height:100%; padding:0 16px; user-select:none; background:#0c0c0e; border:1px dashed #27272a; border-radius:6px; margin:4px;">
                            <span style="font-size:11px; font-weight:600; color:#71717a; text-transform:uppercase; letter-spacing:0.5px;">Timeline Empty:</span>
                            <button class="btn btn-ai-action btn-sm" onclick="event.stopPropagation(); triggerAiAutoEdit();" title="Run Local AI Director to auto-edit footage from Media Bin">
                                AI Auto-Edit from Media Bin
                            </button>
                            <button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); initStarterTimeline();">
                                Add Clips from Media Bin
                            </button>
                            <button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); document.getElementById('file-upload-input').click();">
                                + Upload Media
                            </button>
                            <span style="font-size:11px; color:#52525b;">(or click "+ Add" on clips in Media Bin or drag files here)</span>
                        </div>
                    `;
                } else {
                    lane.innerHTML = timelineClips.map((c, i) => {
                        const isImg = (c.media_type === 'image');
                        const widthPx = Math.max(16, Math.round(c.duration * zoomScale));
                        const isSel = (i === selectedClipIdx);
                        const isCompact = widthPx < 55;
                        const role = c.role || (
                            /splash|intro|logo|title|badge|brand/i.test(c.filename) ? 'intro_splash' :
                            /outro|end|cta|subscribe|credits/i.test(c.filename) ? 'outro_splash' : 'body'
                        );
                        let roleBadge = '';
                        if (role === 'intro_splash' && !isCompact) {
                            roleBadge = `<span style="font-size:8px; font-weight:700; background:#065f46; color:#34d399; padding:1px 4px; border-radius:3px; margin-bottom:2px; display:inline-block; border:1px solid rgba(52,211,153,0.3);">SPLASH INTRO</span>`;
                        } else if (role === 'outro_splash' && !isCompact) {
                            roleBadge = `<span style="font-size:8px; font-weight:700; background:#581c87; color:#c084fc; padding:1px 4px; border-radius:3px; margin-bottom:2px; display:inline-block; border:1px solid rgba(192,132,252,0.3);">OUTRO CTA</span>`;
                        }
                        const clipHtml = `
                            <div class="tl-clip-block ${isImg ? 'is-image' : ''} ${isSel ? 'selected' : ''}" 
                                 id="tl-clip-${i}"
                                 data-idx="${i}"
                                 draggable="true"
                                 ondragstart="onClipDragStart(event, ${i})"
                                 ondragover="onClipDragOver(event, ${i})"
                                 ondragleave="onClipDragLeave(event, ${i})"
                                 ondrop="onClipDrop(event, ${i})"
                                 style="width: ${widthPx}px;"
                                 onclick="selectClip(${i})">
                                
                                <!-- Left Trim / Stretch Handle -->
                                <div class="tl-trim-handle handle-left" 
                                     title="Drag left/right to trim start" 
                                     onmousedown="startTrimClip(event, ${i}, 'left')">
                                    <div class="handle-bar"></div>
                                </div>

                                <div class="tl-clip-inner">
                                    ${roleBadge}
                                    <span class="tl-clip-title" title="${c.filename}" style="${isCompact ? 'font-size:9px;' : ''}">${c.filename}</span>
                                    <div class="tl-clip-dur-row">
                                        <span class="tl-clip-dur" id="clip-dur-lbl-${i}">${c.duration.toFixed(1)}s ${isImg && !isCompact ? '(PHOTO)' : ''}</span>
                                        <span style="font-size:9px; font-weight:700; color:${isImg ? '#c084fc' : '#60a5fa'}; flex-shrink:0;">#${i+1}</span>
                                    </div>
                                </div>

                                <!-- Right Trim / Stretch Handle -->
                                <div class="tl-trim-handle handle-right" 
                                     title="Drag left/right to stretch/shorten end" 
                                     onmousedown="startTrimClip(event, ${i}, 'right')">
                                    <div class="handle-bar"></div>
                                </div>

                                <!-- Close / Remove Button -->
                                <button class="tl-clip-del" 
                                        title="Remove clip from timeline" 
                                        onclick="event.stopPropagation(); removeClipAtIndex(${i})">×</button>
                            </div>
                        `;

                        let transHtml = '';
                        if (i < timelineClips.length - 1) {
                            const t = c.transition_out;
                            const isTrans = t && t.type && t.type !== 'cut' && (parseFloat(t.duration || 0) > 0.05);
                            let typeLabel = '+';
                            if (isTrans) {
                                const tp = String(t.type).toLowerCase();
                                if (tp === 'fade') typeLabel = 'DISSOLVE';
                                else if (tp === 'slideleft') typeLabel = 'WHIP L';
                                else if (tp === 'slideright') typeLabel = 'WHIP R';
                                else if (tp === 'wipeleft') typeLabel = 'WIPE L';
                                else if (tp === 'wiperight') typeLabel = 'WIPE R';
                                else if (tp === 'zoomin') typeLabel = 'ZOOM';
                                else if (tp === 'fadewhite') typeLabel = 'FLASH W';
                                else if (tp === 'fadeblack') typeLabel = 'DIP BLK';
                                else if (tp === 'smoothleft') typeLabel = 'SMOOTH';
                                else if (tp === 'circlecrop') typeLabel = 'IRIS';
                                else if (tp === 'pixelize') typeLabel = 'GLITCH';
                                else typeLabel = tp.toUpperCase().slice(0, 8);
                            }
                            const durLabel = isTrans ? `${parseFloat(t.duration || 0.4).toFixed(1)}s` : '';
                            const hasSfx = isTrans && t.sfx && t.sfx !== 'none';
                            transHtml = `
                                <div class="tl-trans-node ${isTrans ? 'is-active' : ''}" 
                                     id="tl-trans-${i}" 
                                     title="${isTrans ? `Transition: ${t.type} (${durLabel})${hasSfx ? ' + SFX' : ''} (Click to edit)` : `Cut between Clip #${i+1} and #${i+2} (Click to add transition)`}"
                                     onclick="event.stopPropagation(); openTransitionModal(${i});">
                                    <span class="tl-trans-label">${typeLabel}</span>
                                    ${isTrans ? `<span class="tl-trans-sub">${durLabel}${hasSfx ? ' • SFX' : ''}</span>` : ''}
                                </div>
                            `;
                        }

                        return clipHtml + transHtml;
                    }).join('');
                }

                renderRuler(totalDur);
                updateMusicTrackUI();
            }

            function removeClipAtIndex(idx) {
                hasUserModifiedTimeline = true;
                timelineClips.splice(idx, 1);
                if (selectedClipIdx >= timelineClips.length) {
                    selectedClipIdx = Math.max(0, timelineClips.length - 1);
                }
                if (timelineClips.length === 0) {
                    selectedClipIdx = -1;
                    clearPlayerToEmpty();
                } else if (selectedClipIdx >= 0 && timelineClips[selectedClipIdx]) {
                    const c = timelineClips[selectedClipIdx];
                    previewMediaInPlayer(`/media/${c.filename}`, c.media_type, c.filename, c.start_trim || 0, false);
                }
                renderTimeline();
                updateClipInspector();
            }

            // TRANSITION PICKER LOGIC
            let activeTransitionCutIdx = -1;
            let selectedTransType = 'cut';

            function openTransitionModal(cutIdx) {
                if (cutIdx < 0 || cutIdx >= timelineClips.length - 1) return;
                activeTransitionCutIdx = cutIdx;
                const c = timelineClips[cutIdx];
                const nextC = timelineClips[cutIdx + 1];
                const titleEl = document.getElementById('trans-modal-cut-title');
                if (titleEl) {
                    const name1 = (c.filename || 'Clip 1').slice(0, 16);
                    const name2 = (nextC.filename || 'Clip 2').slice(0, 16);
                    titleEl.innerText = `Cut between #${cutIdx + 1} (${name1}) and #${cutIdx + 2} (${name2})`;
                }

                const t = c.transition_out || { type: 'cut', duration: 0.4, sfx: 'none' };
                selectedTransType = t.type || 'cut';
                const dur = parseFloat(t.duration || 0.4);
                const sfx = t.sfx || 'none';

                // Update cards selection
                document.querySelectorAll('#trans-modal-grid .trans-card').forEach(card => {
                    const cardType = card.getAttribute('data-trans-type');
                    if (cardType === selectedTransType) {
                        card.classList.add('selected');
                    } else {
                        card.classList.remove('selected');
                    }
                });

                // Update duration slider
                const slider = document.getElementById('trans-modal-dur-slider');
                const durLbl = document.getElementById('trans-modal-dur-lbl');
                if (slider) slider.value = dur > 0 ? dur : 0.4;
                if (durLbl) durLbl.innerText = (dur > 0 ? dur : 0.4).toFixed(2) + 's';

                // Update SFX select
                const sfxSel = document.getElementById('trans-modal-sfx-select');
                if (sfxSel) sfxSel.value = sfx;

                const modal = document.getElementById('modal-transition-picker');
                if (modal) modal.classList.add('active');
            }

            function closeTransitionModal() {
                const modal = document.getElementById('modal-transition-picker');
                if (modal) modal.classList.remove('active');
                activeTransitionCutIdx = -1;
            }

            function selectTransitionTypeInModal(type) {
                selectedTransType = type;
                document.querySelectorAll('#trans-modal-grid .trans-card').forEach(card => {
                    if (card.getAttribute('data-trans-type') === type) {
                        card.classList.add('selected');
                    } else {
                        card.classList.remove('selected');
                    }
                });
                // Suggest sensible default SFX based on transition
                const sfxSel = document.getElementById('trans-modal-sfx-select');
                if (sfxSel && type !== 'cut') {
                    if (['slideleft', 'slideright', 'wipeleft', 'wiperight'].includes(type)) {
                        sfxSel.value = 'whoosh_fast';
                    } else if (type === 'zoomin') {
                        sfxSel.value = 'whip_pan_swish';
                    } else if (type === 'fadewhite') {
                        sfxSel.value = 'camera_shutter_snap';
                    } else if (type === 'pixelize') {
                        sfxSel.value = 'vinyl_scratch_stop';
                    } else if (type === 'fadeblack') {
                        sfxSel.value = 'sub_boom_impact';
                    }
                } else if (sfxSel && type === 'cut') {
                    sfxSel.value = 'none';
                }
            }

            function testModalSfx() {
                const sfxSel = document.getElementById('trans-modal-sfx-select');
                if (!sfxSel) return;
                const sfxId = sfxSel.value;
                if (sfxId && sfxId !== 'none') {
                    const audio = new Audio(`/sounds/${sfxId}.mp3`);
                    audio.volume = 0.8;
                    audio.play().catch(e => console.warn('SFX preview blocked:', e));
                }
            }

            function saveTransitionFromModal(applyToAll = false) {
                if (timelineClips.length <= 1) return closeTransitionModal();
                const slider = document.getElementById('trans-modal-dur-slider');
                const sfxSel = document.getElementById('trans-modal-sfx-select');
                const dur = selectedTransType === 'cut' ? 0.0 : (slider ? parseFloat(slider.value) : 0.4);
                const sfx = selectedTransType === 'cut' ? 'none' : (sfxSel ? sfxSel.value : 'none');

                if (applyToAll) {
                    for (let i = 0; i < timelineClips.length - 1; i++) {
                        timelineClips[i].transition_out = {
                            type: selectedTransType,
                            duration: dur,
                            sfx: sfx
                        };
                    }
                    logTerm(`Applied ${selectedTransType.toUpperCase()} transition (${dur.toFixed(2)}s, SFX: ${sfx}) to all ${timelineClips.length - 1} cuts!`);
                } else if (activeTransitionCutIdx >= 0 && activeTransitionCutIdx < timelineClips.length - 1) {
                    timelineClips[activeTransitionCutIdx].transition_out = {
                        type: selectedTransType,
                        duration: dur,
                        sfx: sfx
                    };
                    logTerm(`Updated Cut #${activeTransitionCutIdx + 1} transition to ${selectedTransType.toUpperCase()} (${dur.toFixed(2)}s, SFX: ${sfx}).`);
                }

                hasUserModifiedTimeline = true;
                closeTransitionModal();
                renderTimeline();
            }

            function removeTransitionFromModal() {
                if (activeTransitionCutIdx >= 0 && activeTransitionCutIdx < timelineClips.length - 1) {
                    timelineClips[activeTransitionCutIdx].transition_out = {
                        type: 'cut',
                        duration: 0.0,
                        sfx: 'none'
                    };
                    logTerm(`Reverted Cut #${activeTransitionCutIdx + 1} to straight cut.`);
                }
                hasUserModifiedTimeline = true;
                closeTransitionModal();
                renderTimeline();
            }

            // TIMELINE DRAG-TO-REORDER & MEDIA-BIN-TO-TIMELINE DROP
            let draggedIndex = null;

            function onLaneDragOver(e) {
                e.preventDefault();
                e.dataTransfer.dropEffect = 'copy';
                const lane = document.getElementById('lane-v1');
                if (lane) lane.classList.add('lane-dragover');
            }

            function onLaneDragLeave(e) {
                const lane = document.getElementById('lane-v1');
                if (lane) lane.classList.remove('lane-dragover');
            }

            function onLaneDrop(e) {
                e.preventDefault();
                const lane = document.getElementById('lane-v1');
                if (lane) lane.classList.remove('lane-dragover');

                const cardFile = draggedMediaCardFile || e.dataTransfer.getData('text/plain');
                if (cardFile) {
                    const raw = (rawMediaFiles || []).find(f => f.name === cardFile);
                    const mediaType = (raw && raw.media_type) ? raw.media_type : (/\\.(jpg|jpeg|png|webp)$/i.test(cardFile) ? 'image' : 'video');
                    const dur = (raw && raw.duration) ? raw.duration : (mediaType === 'image' ? 3.0 : 4.0);
                    addClipToTimeline(cardFile, mediaType, dur);
                    draggedMediaCardFile = null;
                }
            }

            function onClipDragStart(e, idx) {
                draggedIndex = idx;
                draggedMediaCardFile = null;
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('application/timeline-index', String(idx));
            }

            function onClipDragOver(e, idx) {
                e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
                const el = document.getElementById(`tl-clip-${idx}`);
                if (el) el.classList.add('clip-dragover');
            }

            function onClipDragLeave(e, idx) {
                const el = document.getElementById(`tl-clip-${idx}`);
                if (el) el.classList.remove('clip-dragover');
            }

            function onClipDrop(e, targetIdx) {
                e.preventDefault();
                e.stopPropagation();
                const el = document.getElementById(`tl-clip-${targetIdx}`);
                if (el) el.classList.remove('clip-dragover');

                const cardFile = draggedMediaCardFile || e.dataTransfer.getData('text/plain');
                if (cardFile && draggedIndex === null) {
                    const raw = (rawMediaFiles || []).find(f => f.name === cardFile);
                    const mediaType = (raw && raw.media_type) ? raw.media_type : (/\\.(jpg|jpeg|png|webp)$/i.test(cardFile) ? 'image' : 'video');
                    const dur = (raw && raw.duration) ? raw.duration : (mediaType === 'image' ? 3.0 : 4.0);
                    addClipToTimeline(cardFile, mediaType, dur, targetIdx);
                    draggedMediaCardFile = null;
                    return;
                }

                if (draggedIndex !== null && draggedIndex !== targetIdx) {
                    const item = timelineClips.splice(draggedIndex, 1)[0];
                    timelineClips.splice(targetIdx, 0, item);
                    hasUserModifiedTimeline = true;
                    selectedClipIdx = targetIdx;
                    renderTimeline();
                    updateClipInspector();
                    logTerm(`Moved clip '${item.filename}' to position #${targetIdx + 1}`);
                }
                draggedIndex = null;
            }

            // RULER & PLAYHEAD
            function renderRuler(totalSeconds) {
                const ruler = document.getElementById('timeline-ruler');
                const maxSec = Math.max(30, Math.ceil(totalSeconds + 5));
                let ticksHtml = '';
                for (let s = 0; s <= maxSec; s += 2) {
                    const left = 110 + (s * zoomScale);
                    const isMajor = (s % 4 === 0);
                    ticksHtml += `<div class="ruler-tick ${isMajor ? 'major' : ''}" style="left: ${left}px;">${s}s</div>`;
                }
                ruler.innerHTML = ticksHtml;
            }

            function zoomTimeline(delta) {
                zoomScale = Math.max(10, Math.min(60, zoomScale + delta));
                renderTimeline();
                updatePlayheadPos();
            }

            function updatePlayheadPos() {
                const head = document.getElementById('timeline-playhead');
                if (head) {
                    const left = 110 + (playheadSec * zoomScale);
                    head.style.left = `${left}px`;
                }
                const totalDur = getTotalTimelineDuration();
                const tlTime = document.getElementById('timeline-timecode');
                if (tlTime) tlTime.innerText = formatSeconds(playheadSec);

                const pTime = document.getElementById('player-time');
                if (pTime) pTime.innerText = `${formatSeconds(playheadSec)} / ${formatSeconds(totalDur)}`;

                const curEl = document.getElementById('player-time-cur');
                if (curEl) curEl.innerText = formatSeconds(playheadSec);
                const durEl = document.getElementById('player-time-dur');
                if (durEl) durEl.innerText = formatSeconds(totalDur);

                // Update Chetan Verma scrubber track
                const pct = totalDur > 0 ? Math.min(100, Math.max(0, (playheadSec / totalDur) * 100)) : 0;
                const scrubFill = document.getElementById('cv-scrubber-fill');
                if (scrubFill) scrubFill.style.width = `${pct}%`;
                const scrubThumb = document.getElementById('cv-scrubber-thumb');
                if (scrubThumb) scrubThumb.style.left = `${pct}%`;

                // Sync Big Play button visibility with play state
                const bigBtn = document.getElementById('cv-big-play');
                if (bigBtn) {
                    if (isPlaying) {
                        bigBtn.classList.add('playing');
                    } else {
                        bigBtn.classList.remove('playing');
                    }
                }

                updateOverlayText();
            }

            function startDragPlayhead(e) {
                e.stopPropagation();
                e.preventDefault();
                const wasPlaying = isPlaying;
                if (isPlaying) pauseTimeline();

                const onMove = (moveEvt) => {
                    const vp = document.getElementById('timeline-viewport');
                    const rect = vp.getBoundingClientRect();
                    const clickX = moveEvt.clientX - rect.left + vp.scrollLeft;
                    const totalDur = getTotalTimelineDuration();
                    const sec = Math.max(0, Math.min(totalDur, (clickX - 110) / zoomScale));
                    seekTimelineTo(sec);
                };

                const onUp = () => {
                    window.removeEventListener('mousemove', onMove);
                    window.removeEventListener('mouseup', onUp);
                    if (wasPlaying) playTimeline();
                };

                window.addEventListener('mousemove', onMove);
                window.addEventListener('mouseup', onUp);
            }

            function seekTimelineFromClick(e) {
                const vp = document.getElementById('timeline-viewport');
                const rect = vp.getBoundingClientRect();
                const clickX = e.clientX - rect.left + vp.scrollLeft;
                const totalDur = getTotalTimelineDuration();
                const sec = Math.max(0, Math.min(totalDur, (clickX - 110) / zoomScale));
                seekTimelineTo(sec);
            }

            function seekTimelineTo(sec) {
                const totalDur = getTotalTimelineDuration();
                playheadSec = Math.max(0, Math.min(totalDur, sec));
                updatePlayheadPos();
                syncPlayerAtPlayhead(playheadSec, isPlaying);

                const musicAudio = document.getElementById('music-preview');
                if (musicAudio && musicAudio.src) {
                    musicAudio.currentTime = playheadSec;
                }
            }

            function rewindTimeline() {
                seekTimelineTo(0);
                if (isPlaying) {
                    pauseTimeline();
                }
            }

            function togglePlayTimeline() {
                if (isPlaying) {
                    pauseTimeline();
                } else {
                    playTimeline();
                }
            }

            function playTimeline() {
                if (timelineClips.length === 0) {
                    initStarterTimeline();
                    if (timelineClips.length === 0) {
                        logTerm('Timeline is empty. Please add clips or upload files to preview.');
                        return;
                    }
                }
                const totalDur = getTotalTimelineDuration();
                if (totalDur <= 0) return;

                if (playheadSec >= totalDur - 0.05) {
                    playheadSec = 0;
                }

                isPlaying = true;
                const btn = document.getElementById('btn-play-pause');
                if (btn) btn.innerText = 'Pause (Space)';
                const vu = document.getElementById('player-vu-meter');
                if (vu) vu.classList.add('playing');

                // Sync Chetan Verma player controls
                const bigBtn = document.getElementById('cv-big-play');
                if (bigBtn) bigBtn.classList.add('playing');
                const cvBigPlay = document.getElementById('cv-big-icon-play');
                const cvBigPause = document.getElementById('cv-big-icon-pause');
                if (cvBigPlay) cvBigPlay.style.display = 'none';
                if (cvBigPause) cvBigPause.style.display = 'block';

                const cvPlay = document.getElementById('cv-icon-play');
                const cvPause = document.getElementById('cv-icon-pause');
                if (cvPlay) cvPlay.style.display = 'none';
                if (cvPause) cvPause.style.display = 'block';

                handlePlayerMouseMove();

                syncPlayerAtPlayhead(playheadSec, true);

                const musicAudio = document.getElementById('music-preview');
                const musicSel = document.getElementById('select-music-track');
                if (musicAudio && musicSel && musicSel.value && musicSel.value !== 'none') {
                    musicAudio.currentTime = playheadSec;
                    musicAudio.play().catch(e => {});
                }

                lastPlayTimestamp = performance.now();
                cancelAnimationFrame(playAnimFrame);
                playAnimFrame = requestAnimationFrame(timelinePlaybackTick);
            }

            function pauseTimeline() {
                isPlaying = false;
                cancelAnimationFrame(playAnimFrame);

                const btn = document.getElementById('btn-play-pause');
                if (btn) btn.innerText = 'Play (Space)';
                const vu = document.getElementById('player-vu-meter');
                if (vu) vu.classList.remove('playing');

                // Sync Chetan Verma player controls
                const bigBtn = document.getElementById('cv-big-play');
                if (bigBtn) bigBtn.classList.remove('playing');
                const cvBigPlay = document.getElementById('cv-big-icon-play');
                const cvBigPause = document.getElementById('cv-big-icon-pause');
                if (cvBigPlay) cvBigPlay.style.display = 'block';
                if (cvBigPause) cvBigPause.style.display = 'none';

                const cvPlay = document.getElementById('cv-icon-play');
                const cvPause = document.getElementById('cv-icon-pause');
                if (cvPlay) cvPlay.style.display = 'block';
                if (cvPause) cvPause.style.display = 'none';

                const dock = document.getElementById('cv-controls-dock');
                if (dock) dock.classList.remove('autohide');
                if (playerDockTimeout) {
                    clearTimeout(playerDockTimeout);
                    playerDockTimeout = null;
                }

                const player = document.getElementById('player');
                if (player) player.pause();

                const musicAudio = document.getElementById('music-preview');
                if (musicAudio) musicAudio.pause();
            }

            function timelinePlaybackTick(now) {
                if (!isPlaying) return;

                const deltaSec = (now - lastPlayTimestamp) / 1000.0;
                lastPlayTimestamp = now;

                const totalDur = getTotalTimelineDuration();
                playheadSec += deltaSec;

                if (playheadSec >= totalDur) {
                    playheadSec = totalDur;
                    updatePlayheadPos();
                    pauseTimeline();
                    return;
                }

                updatePlayheadPos();
                syncPlayerAtPlayhead(playheadSec, true);

                playAnimFrame = requestAnimationFrame(timelinePlaybackTick);
            }

            function syncPlayerAtPlayhead(sec, playing) {
                let accum = 0;
                let foundClipIdx = -1;
                let offsetInClip = 0;

                for (let i = 0; i < timelineClips.length; i++) {
                    const c = timelineClips[i];
                    if (sec >= accum && (sec < accum + c.duration || i === timelineClips.length - 1)) {
                        foundClipIdx = i;
                        offsetInClip = sec - accum;
                        break;
                    }
                    accum += c.duration;
                }

                if (foundClipIdx === -1) return;

                const targetClip = timelineClips[foundClipIdx];
                const player = document.getElementById('player');
                const pImg = document.getElementById('player-img');
                const pLbl = document.getElementById('player-label');

                if (foundClipIdx !== activeTimelineClipIdx) {
                    activeTimelineClipIdx = foundClipIdx;
                    document.querySelectorAll('.tl-clip-block').forEach((el, idx) => {
                        el.classList.toggle('active-playing', idx === foundClipIdx);
                    });

                    if (targetClip.media_type === 'image') {
                        player.style.display = 'none';
                        player.pause();
                        pImg.style.display = 'block';
                        pImg.src = `/media/${targetClip.filename}`;
                        if (pLbl) pLbl.innerText = `PHOTO: ${targetClip.filename}`;
                    } else {
                        pImg.style.display = 'none';
                        player.style.display = 'block';
                        if (pLbl) pLbl.innerText = `VIDEO: ${targetClip.filename}`;
                        const targetUrl = `/media/${targetClip.filename}`;
                        if (player.getAttribute('data-loaded-src') !== targetUrl) {
                            player.setAttribute('data-loaded-src', targetUrl);
                            player.src = targetUrl;
                            player.load();
                            player.currentTime = (targetClip.start_trim || 0) + offsetInClip;
                            if (playing) player.play().catch(e => {});
                        } else {
                            player.currentTime = (targetClip.start_trim || 0) + offsetInClip;
                            if (playing && player.paused) player.play().catch(e => {});
                        }
                    }
                } else {
                    if (targetClip.media_type === 'video') {
                        const expectedTime = (targetClip.start_trim || 0) + offsetInClip;
                        if (Math.abs(player.currentTime - expectedTime) > 0.35) {
                            player.currentTime = expectedTime;
                        }
                        if (playing && player.paused) {
                            player.play().catch(e => {});
                        } else if (!playing && !player.paused) {
                            player.pause();
                        }
                    }
                }
            }

            // MUSIC SELECTION & ONLINE SCOUT
            let loadedMusicTracks = [];
            let currentlyPreviewingMusicId = null;
            let loadedOnlineCatalog = [];
            let activeOnlineGenre = 'all';
            let onlineSearchQuery = '';
            let currentPlayingOnlineId = null;
            let currentMusicView = 'online';

            let currentAudioMode = 'music';
            let loadedSfxCatalog = [];
            let activeSfxCategory = 'all';
            let sfxSearchQuery = '';
            let currentPlayingSfxId = null;
            let timelineSfxCues = [];
            let isWordPopSfxEnabled = true;

            function switchAudioMode(mode) {
                currentAudioMode = mode;
                const mBtn = document.getElementById('btn-audio-mode-music');
                const sBtn = document.getElementById('btn-audio-mode-sfx');
                const mPanel = document.getElementById('audio-panel-music');
                const sPanel = document.getElementById('audio-panel-sfx');

                if (mode === 'music') {
                    if (mBtn) mBtn.classList.add('active');
                    if (sBtn) sBtn.classList.remove('active');
                    if (mPanel) mPanel.style.display = 'block';
                    if (sPanel) sPanel.style.display = 'none';
                } else {
                    if (mBtn) mBtn.classList.remove('active');
                    if (sBtn) sBtn.classList.add('active');
                    if (mPanel) mPanel.style.display = 'none';
                    if (sPanel) sPanel.style.display = 'block';
                    if (loadedSfxCatalog.length === 0) {
                        loadSfxCatalog();
                    }
                }
            }

            async function loadSfxCatalog() {
                try {
                    const res = await fetch('/api/editor/sfx-catalog');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    loadedSfxCatalog = d.sfx || [];
                    renderSfxList();
                } catch(e) {
                    const el = document.getElementById('sfx-catalog-list');
                    if (el) el.innerHTML = '<div style="color:var(--red); padding:16px; text-align:center; font-size:11px;">Failed to load SFX catalog.</div>';
                }
            }

            function filterSfxCategory(cat) {
                activeSfxCategory = cat;
                const pills = [
                    ['all', 'pill-sfx-all'],
                    ['transitions', 'pill-sfx-transitions'],
                    ['impacts', 'pill-sfx-impacts'],
                    ['foley', 'pill-sfx-foley'],
                    ['pops', 'pill-sfx-pops'],
                    ['urban', 'pill-sfx-urban'],
                    ['camera', 'pill-sfx-camera']
                ];
                pills.forEach(([k, id]) => {
                    const el = document.getElementById(id);
                    if (el) el.classList.toggle('active', k === cat);
                });
                renderSfxList();
            }

            function handleSfxSearch(val) {
                sfxSearchQuery = (val || '').trim().toLowerCase();
                renderSfxList();
            }

            function clearSfxSearch() {
                const inp = document.getElementById('sfx-search-input');
                if (inp) inp.value = '';
                sfxSearchQuery = '';
                renderSfxList();
            }

            function renderSfxList() {
                const listEl = document.getElementById('sfx-catalog-list');
                if (!listEl) return;

                let filtered = loadedSfxCatalog.filter(s => {
                    if (activeSfxCategory !== 'all' && s.category_key !== activeSfxCategory) return false;
                    if (sfxSearchQuery) {
                        const h = (s.name + ' ' + s.category + ' ' + s.description).toLowerCase();
                        if (!h.includes(sfxSearchQuery)) return false;
                    }
                    return true;
                });

                if (filtered.length === 0) {
                    listEl.innerHTML = '<div style="color:var(--text-muted); padding:20px; text-align:center; font-size:11px;">No sound effects found matching filter. Click Clear to reset.</div>';
                    return;
                }

                const catTagClass = {
                    'transitions': 'sfx-tag-trans',
                    'impacts': 'sfx-tag-impact',
                    'foley': 'sfx-tag-foley',
                    'pops': 'sfx-tag-pop',
                    'urban': 'sfx-tag-urban',
                    'camera': 'sfx-tag-camera'
                };

                listEl.innerHTML = filtered.map(s => {
                    const isPlaying = (currentPlayingSfxId === s.id);
                    const tagCls = catTagClass[s.category_key] || 'sfx-tag-trans';

                    return `
                        <div class="music-track-row" onclick="playSfx('${s.id}')">
                            <button class="music-play-btn ${isPlaying ? 'playing' : ''}" type="button" onclick="event.stopPropagation(); playSfx('${s.id}')" title="Play sound effect">
                                ${isPlaying ? `
                                    <div class="music-eq-container">
                                        <div class="music-eq-bar"></div>
                                        <div class="music-eq-bar"></div>
                                        <div class="music-eq-bar"></div>
                                    </div>
                                ` : `
                                    <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
                                        <polygon points="6 3 20 12 6 21 6 3"></polygon>
                                    </svg>
                                `}
                            </button>
                            <div class="music-info-col">
                                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                                    <span class="music-track-title">${s.name}</span>
                                    <span class="music-genre-tag ${tagCls}">${s.category.toUpperCase()}</span>
                                    <span class="music-license-pill">CC0 SFX</span>
                                </div>
                                <div class="music-vibe-desc">${s.description}</div>
                                <div class="music-track-meta" style="margin-top:3px;">
                                    <span>Duration: ${s.duration}</span>
                                    <span>•</span>
                                    <span style="font-family:ui-monospace, monospace; opacity:0.6;">${s.filename}</span>
                                </div>
                            </div>
                            <div class="music-actions-col">
                                <button class="btn-sfx-add" type="button" onclick="event.stopPropagation(); addSfxAtPlayhead('${s.id}')" title="Place this sound effect on timeline at current playhead">
                                    + Add at Playhead
                                </button>
                            </div>
                        </div>
                    `;
                }).join('');
            }

            function playSfx(id) {
                const audio = document.getElementById('sfx-preview-audio');
                if (!audio) return;
                currentPlayingSfxId = id;
                audio.src = `/sounds/${id}.mp3`;
                audio.currentTime = 0;
                audio.play().catch(e => {});

                const s = loadedSfxCatalog.find(item => item.id === id);
                if (s) {
                    const titleEl = document.getElementById('active-sfx-preview-title');
                    if (titleEl) titleEl.innerText = `Playing: ${s.name} (${s.duration})`;
                }
                renderSfxList();
                audio.onended = () => {
                    currentPlayingSfxId = null;
                    renderSfxList();
                };
            }

            function addSfxAtPlayhead(id) {
                const s = loadedSfxCatalog.find(item => item.id === id);
                if (!s) return;
                const cue = {
                    id: s.id,
                    name: s.name,
                    time: parseFloat(playheadSec.toFixed(2)),
                    filename: s.filename
                };
                timelineSfxCues.push(cue);
                updateSfxCuesBadge();
                logTerm(`Added SFX '${s.name}' at playhead ${cue.time.toFixed(2)}s.`);
                playSfx(id);
            }

            function autoAddWhooshesToCuts() {
                if (timelineClips.length <= 1) {
                    alert('Add more clips to the timeline first to detect cut boundaries.');
                    return;
                }
                timelineSfxCues = timelineSfxCues.filter(c => c.id !== 'whoosh_fast');
                let accum = 0;
                for (let i = 0; i < timelineClips.length - 1; i++) {
                    accum += timelineClips[i].duration;
                    timelineSfxCues.push({
                        id: 'whoosh_fast',
                        name: 'Fast Transition Whoosh',
                        time: parseFloat(accum.toFixed(2)),
                        filename: 'whoosh_fast.mp3'
                    });
                }
                updateSfxCuesBadge();
                logTerm(`Auto-aligned Fast Whoosh transitions to all ${timelineClips.length - 1} clip cut points!`);
            }

            function toggleWordPopSfx() {
                isWordPopSfxEnabled = !isWordPopSfxEnabled;
                const btn = document.getElementById('btn-toggle-word-sfx');
                if (btn) {
                    btn.innerText = `Word Pop SFX: ${isWordPopSfxEnabled ? 'ON' : 'OFF'}`;
                    btn.classList.toggle('btn-cyan', isWordPopSfxEnabled);
                    btn.classList.toggle('btn-secondary', !isWordPopSfxEnabled);
                }
                logTerm(`Viral word-pop sound effects ${isWordPopSfxEnabled ? 'enabled' : 'disabled'}.`);
            }

            function clearTimelineSfx() {
                timelineSfxCues = [];
                updateSfxCuesBadge();
                logTerm('Cleared all timeline SFX cues.');
            }

            function updateSfxCuesBadge() {
                const b = document.getElementById('sfx-cues-badge');
                if (b) b.innerText = `${timelineSfxCues.length} cues on timeline`;
            }

            function switchMusicView(view) {
                currentMusicView = view;
                const onlineBtn = document.getElementById('btn-music-view-online');
                const localBtn = document.getElementById('btn-music-view-local');
                const onlineCont = document.getElementById('music-view-online-container');
                const localCont = document.getElementById('music-view-local-container');

                if (view === 'online') {
                    if (onlineBtn) onlineBtn.classList.add('active');
                    if (localBtn) localBtn.classList.remove('active');
                    if (onlineCont) onlineCont.style.display = 'block';
                    if (localCont) localCont.style.display = 'none';
                    if (loadedOnlineCatalog.length === 0) {
                        loadOnlineMusicCatalog();
                    }
                } else {
                    if (onlineBtn) onlineBtn.classList.remove('active');
                    if (localBtn) localBtn.classList.add('active');
                    if (onlineCont) onlineCont.style.display = 'none';
                    if (localCont) localCont.style.display = 'block';
                }
            }

            async function loadOnlineMusicCatalog() {
                try {
                    const res = await fetch('/api/editor/online-catalog');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    loadedOnlineCatalog = d.catalog || [];
                    const countEl = document.getElementById('online-music-count');
                    if (countEl) countEl.innerText = loadedOnlineCatalog.length;
                    renderOnlineCatalogList();
                } catch(e) {
                    const listEl = document.getElementById('online-music-catalog-list');
                    if (listEl) {
                        listEl.innerHTML = '<div style="color:var(--red); padding:16px; text-align:center; font-size:11px;">Failed to load online music catalog. Click Retry.</div>';
                    }
                }
            }

            function filterOnlineCatalogGenre(genre) {
                activeOnlineGenre = genre;
                const pills = [
                    ['all', 'pill-genre-all'],
                    ['boombap', 'pill-genre-boombap'],
                    ['phonk', 'pill-genre-phonk'],
                    ['lofi', 'pill-genre-lofi'],
                    ['cinematic', 'pill-genre-cinematic'],
                    ['tiktok', 'pill-genre-tiktok'],
                    ['cyber', 'pill-genre-cyber']
                ];
                pills.forEach(([g, id]) => {
                    const el = document.getElementById(id);
                    if (el) el.classList.toggle('active', g === genre);
                });
                renderOnlineCatalogList();
            }

            function handleOnlineMusicSearch(val) {
                onlineSearchQuery = (val || '').trim().toLowerCase();
                renderOnlineCatalogList();
            }

            function clearOnlineMusicSearch() {
                const inp = document.getElementById('online-music-search');
                if (inp) inp.value = '';
                onlineSearchQuery = '';
                renderOnlineCatalogList();
            }

            function renderOnlineCatalogList() {
                const listEl = document.getElementById('online-music-catalog-list');
                if (!listEl) return;

                const sel = document.getElementById('select-music-track');
                const activeTimelineTrack = sel ? sel.value : null;

                let filtered = loadedOnlineCatalog.filter(t => {
                    if (activeOnlineGenre !== 'all' && t.genre_key !== activeOnlineGenre) {
                        return false;
                    }
                    if (onlineSearchQuery) {
                        const haystack = (t.name + ' ' + t.artist + ' ' + t.genre + ' ' + t.description).toLowerCase();
                        if (!haystack.includes(onlineSearchQuery)) {
                            return false;
                        }
                    }
                    return true;
                });

                if (filtered.length === 0) {
                    listEl.innerHTML = '<div style="color:var(--text-muted); padding:20px; text-align:center; font-size:11px;">No tracks found matching your filter or search query. Click "Clear" above to reset.</div>';
                    return;
                }

                listEl.innerHTML = filtered.map(t => {
                    const isActive = (activeTimelineTrack === t.filename);
                    const isPreviewing = (currentPlayingOnlineId === t.id);
                    const genreCls = t.genre_class || 'music-tag-viral';

                    return `
                        <div class="music-track-row ${isActive ? 'active-track' : ''}" onclick="togglePreviewOnlineTrack('${t.id}')">
                            <button class="music-play-btn ${isPreviewing ? 'playing' : ''}" type="button" onclick="event.stopPropagation(); togglePreviewOnlineTrack('${t.id}')" title="Preview track stream">
                                ${isPreviewing ? `
                                    <div class="music-eq-container">
                                        <div class="music-eq-bar"></div>
                                        <div class="music-eq-bar"></div>
                                        <div class="music-eq-bar"></div>
                                    </div>
                                ` : `
                                    <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
                                        <polygon points="6 3 20 12 6 21 6 3"></polygon>
                                    </svg>
                                `}
                            </button>
                            <div class="music-info-col">
                                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                                    <span class="music-track-title">${t.name}</span>
                                    <span class="music-genre-tag ${genreCls}">${t.genre}</span>
                                    <span class="music-license-pill">${t.license.includes('CC0') ? 'CC0 UNLICENSED' : 'ROYALTY-FREE'}</span>
                                </div>
                                <div class="music-vibe-desc">${t.description}</div>
                                <div class="music-track-meta" style="margin-top:3px;">
                                    <span>by ${t.artist}</span>
                                    <span>•</span>
                                    <span>${t.duration}</span>
                                    <span>•</span>
                                    <span style="font-family:ui-monospace, monospace; opacity:0.6;">${t.filename}</span>
                                </div>
                            </div>
                            <div class="music-actions-col">
                                ${isActive ? `
                                    <span class="badge-music-active">ACTIVE ON TIMELINE</span>
                                ` : t.is_local ? `
                                    <button class="btn-music-use" type="button" onclick="event.stopPropagation(); setTimelineMusicTrack('${t.filename}')">
                                        Use on Track A1
                                    </button>
                                ` : `
                                    <button class="btn-music-use btn-music-download" id="btn-dl-${t.id}" type="button" onclick="event.stopPropagation(); downloadAndApplyCatalogTrack('${t.id}')">
                                        Use on Track A1
                                    </button>
                                `}
                            </div>
                        </div>
                    `;
                }).join('');
            }

            function togglePreviewOnlineTrack(id) {
                const audio = document.getElementById('music-preview');
                if (!audio) return;

                if (currentPlayingOnlineId === id && !audio.paused) {
                    audio.pause();
                    currentPlayingOnlineId = null;
                } else {
                    currentPlayingOnlineId = id;
                    currentlyPreviewingMusicId = null;
                    audio.src = `/api/editor/stream-online-audio?track_id=${encodeURIComponent(id)}`;
                    audio.currentTime = 0;
                    audio.play().catch(e => {});

                    const match = loadedOnlineCatalog.find(t => t.id === id);
                    if (match) {
                        const b = document.getElementById('active-music-badge-title');
                        if (b) b.innerText = `Streaming: ${match.name} (${match.genre})`;
                    }
                }
                renderOnlineCatalogList();
                renderMusicLibraryList(loadedMusicTracks);
            }

            async function downloadAndApplyCatalogTrack(id) {
                const btn = document.getElementById(`btn-dl-${id}`);
                if (btn) {
                    btn.innerText = 'Downloading...';
                    btn.disabled = true;
                }
                const match = loadedOnlineCatalog.find(t => t.id === id);
                const tTitle = match ? match.name : id;
                logTerm(`Downloading unlicensed track '${tTitle}' on demand and assigning to Track A1...`);

                try {
                    const res = await fetch('/api/editor/download-and-apply', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ track_id: id })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok && d.track) {
                        if (match) match.is_local = true;
                        await loadMusicTracks();
                        setTimelineMusicTrack(d.track.id);
                        logTerm(`Track '${d.track.name}' downloaded & assigned to Track A1.`);
                    } else {
                        alert('Failed to download track: ' + (d.detail || 'Network error'));
                        if (btn) {
                            btn.innerText = 'Use on Track A1';
                            btn.disabled = false;
                        }
                    }
                } catch(e) {
                    alert('Download error: ' + e.message);
                    if (btn) {
                        btn.innerText = 'Use on Track A1';
                        btn.disabled = false;
                    }
                } finally {
                    renderOnlineCatalogList();
                }
            }

            async function loadMusicTracks() {
                try {
                    const res = await fetch('/api/editor/music-tracks');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    loadedMusicTracks = d.tracks || [];

                    const countEl = document.getElementById('music-track-count');
                    if (countEl) countEl.innerText = loadedMusicTracks.length;
                    const localCountEl = document.getElementById('local-music-count');
                    if (localCountEl) localCountEl.innerText = loadedMusicTracks.length;

                    const sel = document.getElementById('select-music-track');
                    if (sel) {
                        sel.innerHTML = '<option value="none">-- No Background Music --</option>' +
                            '<option value="keep_original">Preserve &amp; Remaster Original Score</option>' +
                            loadedMusicTracks.map(t => `<option value="${t.id}">${t.name}</option>`).join('');
                        if (sel.value && sel.value !== 'none') {
                            // preserve selection
                        } else if (loadedMusicTracks.length > 0) {
                            sel.value = loadedMusicTracks[0].id;
                        }
                    }

                    renderMusicLibraryList(loadedMusicTracks);
                    renderOnlineCatalogList();
                    updateTimelineMusic();
                } catch(e) {}
            }

            function renderMusicLibraryList(tracks) {
                const listEl = document.getElementById('music-tracks-list');
                if (!listEl) return;
                const sel = document.getElementById('select-music-track');
                const activeId = sel ? sel.value : null;

                if (!tracks || tracks.length === 0) {
                    listEl.innerHTML = '<div style="color:var(--text-muted); text-align:center; padding:16px; font-size:11px;">No local music tracks found. Click "+ Upload Audio" above to add MP3 files or choose from the Online Catalog.</div>';
                    return;
                }

                listEl.innerHTML = tracks.map(t => {
                    const isActive = (t.id === activeId);
                    const isPreviewing = (t.id === currentlyPreviewingMusicId);
                    const genreTag = t.genre || 'BEAT';
                    const genreCls = t.genre_class || 'music-tag-viral';
                    const durStr = formatSeconds(t.duration || 60);

                    return `
                        <div class="music-track-row ${isActive ? 'active-track' : ''}" onclick="selectAndPreviewMusic('${t.id}')">
                            <button class="music-play-btn ${isPreviewing ? 'playing' : ''}" type="button" onclick="event.stopPropagation(); togglePreviewMusicTrack('${t.id}')" title="Preview track">
                                ${isPreviewing ? `
                                    <div class="music-eq-container">
                                        <div class="music-eq-bar"></div>
                                        <div class="music-eq-bar"></div>
                                        <div class="music-eq-bar"></div>
                                    </div>
                                ` : `
                                    <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
                                        <polygon points="6 3 20 12 6 21 6 3"></polygon>
                                    </svg>
                                `}
                            </button>
                            <div class="music-info-col">
                                <div class="music-track-title">${t.name}</div>
                                <div class="music-track-meta">
                                    <span class="music-genre-tag ${genreCls}">${genreTag}</span>
                                    <span>${durStr}</span>
                                    <span style="font-family:ui-monospace, monospace; opacity:0.6;">${t.id}</span>
                                </div>
                            </div>
                            <div class="music-actions-col">
                                ${isActive ? `
                                    <span class="badge-music-active">ACTIVE ON TIMELINE</span>
                                ` : `
                                    <button class="btn-music-use" type="button" onclick="event.stopPropagation(); setTimelineMusicTrack('${t.id}')">
                                        Use on Track A1
                                    </button>
                                `}
                            </div>
                        </div>
                    `;
                }).join('');
            }

            function togglePreviewMusicTrack(id) {
                const audio = document.getElementById('music-preview');
                if (!audio) return;

                if (currentlyPreviewingMusicId === id && !audio.paused) {
                    audio.pause();
                    currentlyPreviewingMusicId = null;
                } else {
                    currentlyPreviewingMusicId = id;
                    currentPlayingOnlineId = null;
                    audio.src = `/music/${id}`;
                    audio.currentTime = 0;
                    audio.play().catch(e => {});

                    const match = loadedMusicTracks.find(t => t.id === id);
                    if (match) {
                        const b = document.getElementById('active-music-badge-title');
                        if (b) b.innerText = `${match.name} (${match.genre})`;
                    }
                }
                renderMusicLibraryList(loadedMusicTracks);
                renderOnlineCatalogList();
            }

            function selectAndPreviewMusic(id) {
                togglePreviewMusicTrack(id);
            }

            function setTimelineMusicTrack(id) {
                const sel = document.getElementById('select-music-track');
                if (sel) {
                    sel.value = id;
                    updateTimelineMusic();
                }
                renderMusicLibraryList(loadedMusicTracks);
                renderOnlineCatalogList();
                const track = loadedMusicTracks.find(t => t.id === id);
                const tName = track ? track.name : id;
                logTerm(`Assigned '${tName}' to Timeline Music Track A1.`);
            }

            function clearTimelineMusic() {
                const sel = document.getElementById('select-music-track');
                if (sel) {
                    sel.value = 'none';
                    updateTimelineMusic();
                }
                renderMusicLibraryList(loadedMusicTracks);
                renderOnlineCatalogList();
                const audio = document.getElementById('music-preview');
                if (audio) {
                    audio.pause();
                    audio.removeAttribute('src');
                }
                logTerm('Removed background music from Track A1.');
            }

            async function handleNativeMusicUpload(files) {
                if (!files || files.length === 0) return;
                const fd = new FormData();
                for (let i = 0; i < files.length; i++) {
                    fd.append('files', files[i]);
                }
                logTerm(`Uploading ${files.length} custom audio track(s)...`);
                try {
                    const res = await fetch('/api/editor/upload-music', {
                        method: 'POST',
                        body: fd
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok && d.uploaded && d.uploaded.length > 0) {
                        await loadMusicTracks();
                        setTimelineMusicTrack(d.uploaded[0].id);
                        logTerm(`Uploaded and assigned '${d.uploaded[0].name}' to Track A1.`);
                    }
                } catch(e) {
                    alert('Upload error: ' + e.message);
                }
            }

            function updateTimelineMusic() {
                const sel = document.getElementById('select-music-track');
                let title = 'None';
                if (sel && sel.value && sel.value !== 'none') {
                    const match = (typeof loadedMusicTracks !== 'undefined' && loadedMusicTracks) ? loadedMusicTracks.find(t => t.id === sel.value) : null;
                    if (match) {
                        title = match.name;
                    } else if (sel.selectedIndex >= 0 && sel.options && sel.options[sel.selectedIndex]) {
                        title = sel.options[sel.selectedIndex].text;
                    } else {
                        title = sel.value;
                    }
                }

                const tlTitle = document.getElementById('tl-music-title');
                if (tlTitle) tlTitle.innerText = title;
                const bTitle = document.getElementById('active-music-badge-title');
                if (bTitle) bTitle.innerText = title;

                const audio = document.getElementById('music-preview');
                if (audio) {
                    if (sel && sel.value && sel.value !== 'none') {
                        if (audio.getAttribute('data-loaded-id') !== sel.value) {
                            audio.setAttribute('data-loaded-id', sel.value);
                            audio.src = `/music/${sel.value}`;
                        }
                        audio.style.display = 'block';
                    } else {
                        audio.removeAttribute('src');
                        audio.removeAttribute('data-loaded-id');
                        audio.style.display = 'none';
                    }
                }

                if (typeof updateMusicTrackUI === 'function') {
                    updateMusicTrackUI();
                }
            }

            function updateMusicTrackUI() {
                const totalDur = getTotalTimelineDuration();
                const musicBlock = document.getElementById('tl-music-item');
                const blurBlock = document.getElementById('tl-blur-item');
                const capBlock = document.getElementById('tl-caption-block');
                const waterBlock = document.getElementById('tl-watermark-item');
                const emptyMusic = document.getElementById('tl-music-empty');
                const emptyOverlay = document.getElementById('tl-overlay-empty');

                if (totalDur <= 0 || timelineClips.length === 0) {
                    if (musicBlock) musicBlock.style.display = 'none';
                    if (blurBlock) blurBlock.style.display = 'none';
                    if (capBlock) capBlock.style.display = 'none';
                    if (waterBlock) waterBlock.style.display = 'none';
                    if (emptyMusic) emptyMusic.style.display = 'flex';
                    if (emptyOverlay) emptyOverlay.style.display = 'flex';
                    return;
                }

                if (emptyMusic) emptyMusic.style.display = 'none';
                if (emptyOverlay) emptyOverlay.style.display = 'none';

                const musicSel = document.getElementById('select-music-track');
                const hasMusic = musicSel && musicSel.value && musicSel.value !== 'none' && (musicDurationSec === null || musicDurationSec > 0);

                if (musicBlock) {
                    musicBlock.style.display = hasMusic ? 'block' : 'none';
                    if (hasMusic) {
                        const sourceDur = getActiveMusicTrackSourceDuration();
                        const maxMusicDur = Math.min(sourceDur, Math.max(0.0, totalDur - musicStartSec));
                        let dur = (musicDurationSec !== null && musicDurationSec > 0) ? musicDurationSec : maxMusicDur;
                        if (dur > maxMusicDur && maxMusicDur > 0) {
                            dur = maxMusicDur;
                            musicDurationSec = dur;
                        }
                        const w = Math.max(30, Math.round(dur * zoomScale));
                        const l = Math.round(musicStartSec * zoomScale);
                        musicBlock.style.width = `${w}px`;
                        musicBlock.style.marginLeft = `${l}px`;
                        const hasIntroSplash = timelineClips.some(c => (c.role === 'intro_splash' || /splash|intro|logo|title|bumper/i.test(c.filename)));
                        const badge = document.getElementById('tl-music-dur-badge');
                        if (badge) {
                            if (w < 110) {
                                badge.innerText = `${dur.toFixed(1)}s`;
                            } else if (hasIntroSplash) {
                                badge.innerText = `${dur.toFixed(1)}s (Ducked on Splash & Speech)`;
                            } else {
                                badge.innerText = `${dur.toFixed(1)}s (Auto-Ducked)`;
                            }
                        }
                    }
                }

                // Update Overlays on Track O1
                const hasBlur = (blurDurationSec > 0.05);
                if (blurBlock) {
                    blurBlock.style.display = hasBlur ? 'block' : 'none';
                    if (hasBlur) {
                        const bw = Math.max(55, Math.round(blurDurationSec * zoomScale));
                        blurBlock.style.width = `${bw}px`;
                        const lbl = document.getElementById('tl-blur-label');
                        if (lbl) {
                            lbl.innerText = (bw < 85) ? `Blur ${blurDurationSec.toFixed(2)}s` : `Blur-In (${blurDurationSec.toFixed(2)}s)`;
                        }
                    }
                }

                const hasCaptions = (captionLines && captionLines.length > 0) || (captionEndSec !== null && captionEndSec > captionStartSec);
                if (capBlock) {
                    capBlock.style.display = hasCaptions ? 'block' : 'none';
                    if (hasCaptions) {
                        const cEnd = (captionEndSec !== null) ? captionEndSec : totalDur;
                        const capDur = Math.max(0.5, cEnd - captionStartSec);
                        const cw = Math.max(60, Math.round(capDur * zoomScale));
                        const cl = Math.round(captionStartSec * zoomScale);
                        capBlock.style.width = `${cw}px`;
                        capBlock.style.marginLeft = `${cl}px`;
                    }
                }

                if (waterBlock) {
                    const markSel = document.getElementById('select-watermark');
                    const hasMark = markSel && markSel.value && markSel.value !== 'none';
                    waterBlock.style.display = hasMark ? 'block' : 'none';
                }
            }

            // MUSIC TRIMMING
            let isTrimmingMusic = false;
            let trimMusicSide = null;
            let trimMusicStartX = 0;
            let trimMusicInitStart = 0;
            let trimMusicInitDur = 0;

            function startTrimMusic(e, side) {
                e.stopPropagation();
                e.preventDefault();
                isTrimmingMusic = true;
                trimMusicSide = side;
                trimMusicStartX = e.clientX;
                trimMusicInitStart = musicStartSec;
                const totalDur = getTotalTimelineDuration();
                const sourceDur = getActiveMusicTrackSourceDuration();
                const maxAllowed = Math.min(sourceDur, Math.max(0.5, totalDur - musicStartSec));
                trimMusicInitDur = (musicDurationSec !== null && musicDurationSec > 0) ? Math.min(musicDurationSec, maxAllowed) : maxAllowed;
                selectTrackBlock('music');

                window.addEventListener('mousemove', onTrimMusicMove);
                window.addEventListener('mouseup', onTrimMusicUp);
            }

            function onTrimMusicMove(e) {
                if (!isTrimmingMusic) return;
                const deltaPx = e.clientX - trimMusicStartX;
                const deltaSec = deltaPx / zoomScale;
                const totalDur = getTotalTimelineDuration();
                const sourceDur = getActiveMusicTrackSourceDuration();
                const maxAllowed = Math.min(sourceDur, Math.max(0.5, totalDur - musicStartSec));

                if (trimMusicSide === 'right') {
                    // Strictly clamp so music cannot extend past audio file end OR video timeline end!
                    musicDurationSec = Math.max(0.5, Math.min(maxAllowed, trimMusicInitDur + deltaSec));
                    musicDurationSec = Math.round(musicDurationSec * 10) / 10;
                } else if (trimMusicSide === 'left') {
                    const maxDelta = trimMusicInitDur - 0.5;
                    const clampedDelta = Math.max(-trimMusicInitStart, Math.min(maxDelta, deltaSec));
                    musicStartSec = Math.round((trimMusicInitStart + clampedDelta) * 10) / 10;
                    musicDurationSec = Math.round((trimMusicInitDur - clampedDelta) * 10) / 10;
                }
                updateMusicTrackUI();
                updateClipInspector();
            }

            function onTrimMusicUp(e) {
                isTrimmingMusic = false;
                window.removeEventListener('mousemove', onTrimMusicMove);
                window.removeEventListener('mouseup', onTrimMusicUp);
                hasUserModifiedTimeline = true;
                logTerm(`Music Track A1 adjusted: start ${musicStartSec.toFixed(1)}s, duration ${(musicDurationSec || getTotalTimelineDuration()).toFixed(1)}s`);
            }

            // BLUR TRIMMING
            let isTrimmingBlur = false;
            let trimBlurStartX = 0;
            let trimBlurInitDur = 0.45;

            function startTrimBlur(e) {
                e.stopPropagation();
                e.preventDefault();
                isTrimmingBlur = true;
                trimBlurStartX = e.clientX;
                trimBlurInitDur = blurDurationSec;
                selectTrackBlock('blur');

                window.addEventListener('mousemove', onTrimBlurMove);
                window.addEventListener('mouseup', onTrimBlurUp);
            }

            function onTrimBlurMove(e) {
                if (!isTrimmingBlur) return;
                const deltaPx = e.clientX - trimBlurStartX;
                const deltaSec = deltaPx / zoomScale;
                blurDurationSec = Math.max(0.1, Math.min(4.0, trimBlurInitDur + deltaSec));
                updateMusicTrackUI();
                updateClipInspector();
            }

            function onTrimBlurUp(e) {
                isTrimmingBlur = false;
                window.removeEventListener('mousemove', onTrimBlurMove);
                window.removeEventListener('mouseup', onTrimBlurUp);
                hasUserModifiedTimeline = true;
                logTerm(`Blur-In overlay adjusted: ${blurDurationSec.toFixed(2)}s`);
            }

            // CAPTIONS TRIMMING
            let isTrimmingCaptions = false;
            let trimCapSide = null;
            let trimCapStartX = 0;
            let trimCapInitStart = 0;
            let trimCapInitEnd = 0;

            function startTrimCaptions(e, side) {
                e.stopPropagation();
                e.preventDefault();
                isTrimmingCaptions = true;
                trimCapSide = side;
                trimCapStartX = e.clientX;
                trimCapInitStart = captionStartSec;
                trimCapInitEnd = (captionEndSec !== null) ? captionEndSec : getTotalTimelineDuration();
                selectTrackBlock('captions');

                window.addEventListener('mousemove', onTrimCaptionsMove);
                window.addEventListener('mouseup', onTrimCaptionsUp);
            }

            function onTrimCaptionsMove(e) {
                if (!isTrimmingCaptions) return;
                const deltaPx = e.clientX - trimCapStartX;
                const deltaSec = deltaPx / zoomScale;

                if (trimCapSide === 'left') {
                    captionStartSec = Math.max(0.0, Math.min(trimCapInitEnd - 1.0, trimCapInitStart + deltaSec));
                } else if (trimCapSide === 'right') {
                    captionEndSec = Math.max(captionStartSec + 1.0, trimCapInitEnd + deltaSec);
                }
                updateMusicTrackUI();
                updateClipInspector();
            }

            function onTrimCaptionsUp(e) {
                isTrimmingCaptions = false;
                window.removeEventListener('mousemove', onTrimCaptionsMove);
                window.removeEventListener('mouseup', onTrimCaptionsUp);
                hasUserModifiedTimeline = true;
                logTerm(`Captions overlay adjusted: start ${captionStartSec.toFixed(1)}s, end ${(captionEndSec || getTotalTimelineDuration()).toFixed(1)}s`);
            }

            // AI DIRECTOR & AUTO-EDIT STATE
            let aiTargetDurationSec = 30.0;
            let aiPacingMode = 'hyper_viral';
            let aiIncludeBinMedia = true;
            let aiFramingMode = 'ambient_blur';
            let aiEnableKenBurns = true;
            let aiAudioDuckingDb = -18;

            function setAiTargetDuration(sec) {
                const val = Math.max(5, Math.min(180, parseFloat(sec) || 30));
                aiTargetDurationSec = val;

                // Update timeline toolbar pills
                ['15', '30', '60'].forEach(p => {
                    const el = document.getElementById(`dur-pill-${p}`);
                    if (el) el.classList.toggle('active', val === parseFloat(p));
                });
                const customPill = document.getElementById('dur-pill-custom');
                if (customPill) {
                    if (![15, 30, 60].includes(val)) {
                        customPill.classList.add('active');
                        customPill.innerText = `${val}s`;
                    } else {
                        customPill.classList.remove('active');
                        customPill.innerText = 'Custom';
                    }
                }

                // Update AI Auto-Edit button text
                const btn = document.getElementById('btn-ai-auto-edit');
                if (btn) {
                    btn.innerText = `AI Auto-Edit Timeline (${val}s)`;
                }

                // Update modal elements if open
                const modalInput = document.getElementById('input-modal-custom-dur');
                if (modalInput) modalInput.value = val;
                const modalDisplay = document.getElementById('modal-duration-display');
                if (modalDisplay) modalDisplay.innerText = `${val.toFixed(1)}s`;

                ['15', '30', '60'].forEach(p => {
                    const mel = document.getElementById(`modal-dur-${p}`);
                    if (mel) mel.classList.toggle('active', val === parseFloat(p));
                });

                logTerm(`Target video duration set to ${val}s. Click 'AI Auto-Edit Timeline (${val}s)' to auto-cut footage.`);
            }

            let captionMode = 'speech_only';

            function setCaptionMode(mode) {
                captionMode = mode;
                const bSpeech = document.getElementById('capmode-speech');
                const bCont = document.getElementById('capmode-continuous');
                if (bSpeech) bSpeech.classList.toggle('active', mode === 'speech_only');
                if (bCont) bCont.classList.toggle('active', mode === 'continuous');
                const selModal = document.getElementById('select-modal-caption-mode');
                if (selModal) selModal.value = mode;
                logTerm(`Caption display trigger set to: ${mode === 'speech_only' ? 'Speech-Only (Voice Detection)' : 'Continuous'}`);
            }

            function toggleWatermarkControls() {
                const chk = document.getElementById('chk-watermark');
                const wrap = document.getElementById('watermark-controls-wrap');
                const wmSel = document.getElementById('select-watermark');
                if (wrap && chk) {
                    wrap.style.display = chk.checked ? 'block' : 'none';
                    if (chk.checked && wmSel && wmSel.value === 'none') {
                        const firstBadge = (window.allWatermarksCatalog || []).find(w => w.id !== 'none');
                        if (firstBadge) wmSel.value = firstBadge.id;
                    }
                }
                updateWatermarkSettings();
            }

            function toggleCustomWatermarkForm() {
                const f = document.getElementById('custom-watermark-upload-form');
                if (f) {
                    const isOpen = f.style.display === 'block';
                    f.style.display = isOpen ? 'none' : 'block';
                    if (!isOpen) {
                        const inp = document.getElementById('input-custom-watermark-name');
                        if (inp) inp.focus();
                    }
                }
            }

            async function submitCustomWatermark() {
                const fileInp = document.getElementById('input-custom-watermark-file');
                const nameInp = document.getElementById('input-custom-watermark-name');
                const statusEl = document.getElementById('custom-watermark-status');
                const btn = document.getElementById('btn-submit-custom-watermark');

                if (!fileInp || !fileInp.files || fileInp.files.length === 0) {
                    alert('Please choose an image file (PNG, JPG, or WEBP).');
                    return;
                }

                const file = fileInp.files[0];
                const customName = nameInp ? nameInp.value.trim() : '';

                const formData = new FormData();
                formData.append('file', file);
                if (customName) formData.append('name', customName);

                if (btn) {
                    btn.disabled = true;
                    btn.textContent = 'Uploading...';
                }
                if (statusEl) statusEl.textContent = 'Uploading custom watermark...';

                try {
                    const res = await fetch('/api/editor/watermarks/upload', {
                        method: 'POST',
                        body: formData
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok) {
                        logTerm(`Custom watermark "${d.watermark.name}" uploaded successfully.`);
                        // Turn ON watermark toggle
                        const chkWm = document.getElementById('chk-watermark');
                        if (chkWm) chkWm.checked = true;
                        const wrap = document.getElementById('watermark-controls-wrap');
                        if (wrap) wrap.style.display = 'block';

                        // Refetch watermarks catalog
                        const resMarks = await fetch('/api/editor/watermarks').then(r => r.json());
                        window.allWatermarksCatalog = resMarks.watermarks || [];
                        const selWm = document.getElementById('select-watermark');
                        if (selWm) {
                            selWm.innerHTML = '<option value="none">-- No Watermark --</option>' + 
                                (resMarks.watermarks || []).map(w => `<option value="${w.id}">${w.name}${w.is_custom ? ' (Custom)' : ''}</option>`).join('');
                            selWm.value = d.watermark.id;
                        }

                        // Close form & reset inputs
                        toggleCustomWatermarkForm();
                        fileInp.value = '';
                        if (nameInp) nameInp.value = '';
                        if (statusEl) statusEl.textContent = '';
                        updateWatermarkSettings();
                    } else {
                        alert(d.detail || 'Upload failed.');
                        if (statusEl) statusEl.textContent = d.detail || 'Upload failed.';
                    }
                } catch (e) {
                    alert('Upload error: ' + e.message);
                    if (statusEl) statusEl.textContent = 'Upload error: ' + e.message;
                } finally {
                    if (btn) {
                        btn.disabled = false;
                        btn.textContent = 'Upload & Apply';
                    }
                }
            }

            async function deleteActiveCustomWatermark() {
                const wmSel = document.getElementById('select-watermark');
                if (!wmSel || wmSel.value === 'none') return;
                const id = wmSel.value;
                const match = (window.allWatermarksCatalog || []).find(w => w.id === id);
                if (!match || !match.is_custom) {
                    alert('Only custom uploaded watermarks can be deleted.');
                    return;
                }

                if (!confirm(`Are you sure you want to delete custom watermark "${match.name}"?`)) return;

                try {
                    const res = await fetch(`/api/editor/watermarks/${id}`, { method: 'DELETE' });
                    if (res.ok) {
                        logTerm(`Custom watermark "${match.name}" deleted.`);
                        const resMarks = await fetch('/api/editor/watermarks').then(r => r.json());
                        window.allWatermarksCatalog = resMarks.watermarks || [];
                        wmSel.innerHTML = '<option value="none">-- No Watermark --</option>' + 
                            (resMarks.watermarks || []).map(w => `<option value="${w.id}">${w.name}${w.is_custom ? ' (Custom)' : ''}</option>`).join('');
                        wmSel.value = 'none';
                        updateWatermarkSettings();
                    } else {
                        alert('Failed to delete watermark.');
                    }
                } catch(e) {
                    alert('Delete error: ' + e.message);
                }
            }

            window.allWatermarksCatalog = [];
            function updateWatermarkSettings() {
                const wmSel = document.getElementById('select-watermark');
                const wmPosSel = document.getElementById('select-watermark-pos');
                const wmSizeSel = document.getElementById('select-watermark-size');
                const wmMotionSel = document.getElementById('select-watermark-motion');
                const chkWm = document.getElementById('chk-watermark');
                
                const isEnabled = chkWm ? chkWm.checked : false;
                const selectedId = wmSel ? wmSel.value : 'none';
                const pos = wmPosSel ? wmPosSel.value : 'top_right';
                const sizePx = wmSizeSel ? parseInt(wmSizeSel.value) : 280;
                const motion = wmMotionSel ? wmMotionSel.value : 'ai_adaptive';

                // 1. Update Preview Box inside Style & Branding card
                const previewImg = document.getElementById('watermark-preview-img');
                const previewName = document.getElementById('watermark-preview-name');
                const previewMeta = document.getElementById('watermark-preview-meta');
                const previewTag = document.getElementById('watermark-preview-tag');
                const delBtn = document.getElementById('btn-del-custom-watermark');
                const motionBadge = document.getElementById('watermark-motion-badge');
                const motionHint = document.getElementById('watermark-motion-hint');

                const match = (window.allWatermarksCatalog || []).find(w => w.id === selectedId);

                // Show delete button only if selected watermark is a custom upload
                if (delBtn) {
                    delBtn.style.display = (match && match.is_custom) ? 'inline-block' : 'none';
                }

                if (selectedId === 'none' || !isEnabled) {
                    if (previewImg) previewImg.style.opacity = '0.2';
                    if (previewName) previewName.textContent = 'No Watermark';
                    if (previewTag) {
                        previewTag.className = 'badge-pill badge-zinc';
                        previewTag.textContent = 'INACTIVE';
                    }
                    if (previewMeta) previewMeta.textContent = 'Watermark disabled by default';
                } else {
                    const cleanName = match ? match.name : selectedId.replace('_', ' ').replace('.png', '').toUpperCase();
                    if (previewImg) {
                        previewImg.src = `/watermarks/${selectedId}`;
                        previewImg.style.opacity = '1';
                    }
                    if (previewName) previewName.textContent = cleanName;
                    if (previewTag) {
                        previewTag.className = match && match.is_custom ? 'badge-pill badge-green' : 'badge-pill badge-blue';
                        previewTag.textContent = match && match.is_custom ? 'CUSTOM' : 'RETINA';
                    }
                    if (previewMeta) previewMeta.textContent = `Retina PNG • ${sizePx}px • ${pos.replace('_', ' ').toUpperCase()}`;
                }

                // Update motion badge & hint
                if (motionBadge) {
                    if (motion === 'ai_adaptive') {
                        motionBadge.className = 'badge-pill badge-green';
                        motionBadge.textContent = 'AI DYNAMIC';
                    } else if (motion === 'drift') {
                        motionBadge.className = 'badge-pill badge-blue';
                        motionBadge.textContent = 'FLOATING';
                    } else if (motion === 'interval_hop') {
                        motionBadge.className = 'badge-pill badge-blue';
                        motionBadge.textContent = 'HOP 5s';
                    } else if (motion === 'pulse_reveal') {
                        motionBadge.className = 'badge-pill badge-zinc';
                        motionBadge.textContent = 'PERIODIC';
                    } else {
                        motionBadge.className = 'badge-pill badge-zinc';
                        motionBadge.textContent = 'STATIC';
                    }
                }

                if (motionHint) {
                    if (motion === 'ai_adaptive') {
                        motionHint.textContent = 'AI dynamically shifts corner position and drifts across shots to avoid covering faces or captions.';
                    } else if (motion === 'drift') {
                        motionHint.textContent = 'Watermark gently oscillates and drifts within the corner for a broadcast cinematic bug feel.';
                    } else if (motion === 'interval_hop') {
                        motionHint.textContent = 'Watermark hops between corners every 5 seconds (moving every few frames/cuts) to defeat screen-scrapers.';
                    } else if (motion === 'pulse_reveal') {
                        motionHint.textContent = 'Watermark pulses on screen for 5 seconds every 8 seconds, keeping footage clean and uncluttered.';
                    } else {
                        motionHint.textContent = 'Watermark stays permanently fixed in the selected corner anchor throughout the entire video.';
                    }
                }

                // 2. Update Live 9:16 Video Player Watermark Overlay
                const playerOverlay = document.getElementById('player-watermark-overlay');
                const playerImg = document.getElementById('player-watermark-img');

                if (playerOverlay && playerImg) {
                    if (!isEnabled || selectedId === 'none') {
                        playerOverlay.style.display = 'none';
                    } else {
                        playerOverlay.style.display = 'block';
                        playerImg.src = `/watermarks/${selectedId}`;
                        
                        // Scaled width for mobile preview (player width is ~300px vs 1080px canvas, ratio is ~0.28)
                        const previewWidth = Math.round(sizePx * 0.28);
                        playerImg.style.width = `${previewWidth}px`;

                        // Reset positions
                        playerOverlay.style.top = '';
                        playerOverlay.style.bottom = '';
                        playerOverlay.style.left = '';
                        playerOverlay.style.right = '';

                        if (pos === 'top_left') {
                            playerOverlay.style.top = '16px';
                            playerOverlay.style.left = '16px';
                        } else if (pos === 'bottom_right') {
                            playerOverlay.style.bottom = '68px';
                            playerOverlay.style.right = '16px';
                        } else if (pos === 'bottom_left') {
                            playerOverlay.style.bottom = '68px';
                            playerOverlay.style.left = '16px';
                        } else {
                            playerOverlay.style.top = '16px';
                            playerOverlay.style.right = '16px';
                        }

                        // Apply CSS class for live drift motion
                        if (motion === 'drift' || motion === 'ai_adaptive') {
                            playerOverlay.classList.add('watermark-drifting');
                        } else {
                            playerOverlay.classList.remove('watermark-drifting');
                        }
                    }
                }
            }

            function openAiSettingsModal() {
                const modal = document.getElementById('modal-ai-settings');
                if (!modal) return;

                setModalDuration(aiTargetDurationSec);
                setPacingMode(aiPacingMode);

                const chkAutofill = document.getElementById('chk-modal-autofill');
                if (chkAutofill) chkAutofill.checked = aiIncludeBinMedia;

                const selFraming = document.getElementById('select-modal-framing');
                if (selFraming) selFraming.value = aiFramingMode;

                const selKen = document.getElementById('select-modal-kenburns');
                if (selKen) selKen.value = aiEnableKenBurns ? 'enabled' : 'disabled';

                const selMusic = document.getElementById('select-modal-music');
                const curMusicSel = document.getElementById('select-music-track');
                if (curMusicSel && selMusic && curMusicSel.options.length > 0) {
                    const prevModalVal = selMusic.value || 'auto_match';
                    selMusic.innerHTML = '';
                    const autoOpt = document.createElement('option');
                    autoOpt.value = 'auto_match';
                    autoOpt.text = 'Smart Auto (Respect Source Score / Fit Catalog)';
                    selMusic.appendChild(autoOpt);
                    const keepOpt = document.createElement('option');
                    keepOpt.value = 'keep_original';
                    keepOpt.text = 'Preserve & Remaster Original Score';
                    selMusic.appendChild(keepOpt);
                    const replaceOpt = document.createElement('option');
                    replaceOpt.value = 'replace_music';
                    replaceOpt.text = 'AI Pick Fresh Catalog Track (Strip Old Score)';
                    selMusic.appendChild(replaceOpt);
                    const noneOpt = document.createElement('option');
                    noneOpt.value = 'none';
                    noneOpt.text = 'No Background Music (Dialogue Only)';
                    selMusic.appendChild(noneOpt);
                    for (let i = 0; i < curMusicSel.options.length; i++) {
                        const opt = curMusicSel.options[i];
                        if (!opt.value || ['none', 'auto_match', 'keep_original', 'replace_music'].includes(opt.value)) continue;
                        const newOpt = document.createElement('option');
                        newOpt.value = opt.value;
                        newOpt.text = opt.text;
                        selMusic.appendChild(newOpt);
                    }
                    selMusic.value = (curMusicSel.value && curMusicSel.value !== 'none') ? curMusicSel.value : prevModalVal;
                }

                const selCaps = document.getElementById('select-modal-captions');
                if (selCaps) selCaps.value = captionPreset || 'slumart';

                const selCapPos = document.getElementById('select-modal-caption-pos');
                if (selCapPos) selCapPos.value = captionPosition || 'smart';

                const selCapMode = document.getElementById('select-modal-caption-mode');
                if (selCapMode) selCapMode.value = captionMode || 'speech_only';

                const chkSepStems = document.getElementById('chk-modal-separate-stems');
                const chkMainSepStems = document.getElementById('chk-separate-stems');
                if (chkSepStems && chkMainSepStems) chkSepStems.checked = chkMainSepStems.checked;

                const chkMusicDetect = document.getElementById('chk-modal-music-detect');
                const chkMainMusicDetect = document.getElementById('chk-auto-music-detect');
                if (chkMusicDetect && chkMainMusicDetect) chkMusicDetect.checked = chkMainMusicDetect.checked;

                const selWm = document.getElementById('select-modal-watermark');
                const selWmMain = document.getElementById('select-watermark');
                if (selWm && selWmMain && selWmMain.value && selWmMain.value !== 'none') selWm.value = selWmMain.value;

                const selWmPos = document.getElementById('select-modal-watermark-pos');
                const selWmPosMain = document.getElementById('select-watermark-pos');
                if (selWmPos && selWmPosMain) selWmPos.value = selWmPosMain.value;

                const chkWm = document.getElementById('chk-modal-watermark');
                const chkWmMain = document.getElementById('chk-watermark');
                if (chkWm && chkWmMain) chkWm.checked = chkWmMain.checked;

                modal.classList.add('active');
            }

            function closeAiSettingsModal() {
                const modal = document.getElementById('modal-ai-settings');
                if (modal) modal.classList.remove('active');
            }

            function setModalDuration(sec) {
                const val = Math.max(5, Math.min(180, parseFloat(sec) || 30));
                const modalDisplay = document.getElementById('modal-duration-display');
                if (modalDisplay) modalDisplay.innerText = `${val.toFixed(1)}s`;

                ['15', '30', '60'].forEach(p => {
                    const mel = document.getElementById(`modal-dur-${p}`);
                    if (mel) mel.classList.toggle('active', val === parseFloat(p));
                });

                const inputEl = document.getElementById('input-modal-custom-dur');
                if (inputEl && document.activeElement !== inputEl) inputEl.value = val;
            }

            function setPacingMode(mode) {
                aiPacingMode = mode;
                ['hyper_viral', 'balanced', 'cinematic'].forEach(m => {
                    const el = document.getElementById(`pacing-${m}`);
                    if (el) el.classList.toggle('active', m === mode);
                });
            }

            function saveAiSettingsOnly() {
                const durInput = document.getElementById('input-modal-custom-dur');
                if (durInput) setAiTargetDuration(parseFloat(durInput.value) || 30);

                const chkAutofill = document.getElementById('chk-modal-autofill');
                if (chkAutofill) aiIncludeBinMedia = chkAutofill.checked;

                const selFraming = document.getElementById('select-modal-framing');
                if (selFraming) aiFramingMode = selFraming.value;

                const selKen = document.getElementById('select-modal-kenburns');
                if (selKen) aiEnableKenBurns = (selKen.value === 'enabled');

                const selMusic = document.getElementById('select-modal-music');
                if (selMusic) {
                    const curMusicSel = document.getElementById('select-music-track');
                    if (curMusicSel && selMusic.value !== 'auto_match') {
                        curMusicSel.value = selMusic.value;
                        updateTimelineMusic();
                    }
                }

                const selCaps = document.getElementById('select-modal-captions');
                if (selCaps) {
                    captionPreset = selCaps.value;
                    const presetSel = document.getElementById('select-caption-preset');
                    if (presetSel) {
                        presetSel.value = captionPreset;
                        applyCaptionPreset();
                    }
                }

                const selCapPos = document.getElementById('select-modal-caption-pos');
                if (selCapPos) {
                    setCaptionPosition(selCapPos.value);
                }

                const selCapMode = document.getElementById('select-modal-caption-mode');
                if (selCapMode) setCaptionMode(selCapMode.value);

                const chkSepStems = document.getElementById('chk-modal-separate-stems');
                const chkMainSepStems = document.getElementById('chk-separate-stems');
                if (chkSepStems && chkMainSepStems) chkMainSepStems.checked = chkSepStems.checked;

                const chkMusicDetect = document.getElementById('chk-modal-music-detect');
                const chkMainMusicDetect = document.getElementById('chk-auto-music-detect');
                if (chkMusicDetect && chkMainMusicDetect) chkMainMusicDetect.checked = chkMusicDetect.checked;

                const selWm = document.getElementById('select-modal-watermark');
                const selWmMain = document.getElementById('select-watermark');
                if (selWm && selWmMain) selWmMain.value = selWm.value;

                const selWmPos = document.getElementById('select-modal-watermark-pos');
                const selWmPosMain = document.getElementById('select-watermark-pos');
                if (selWmPos && selWmPosMain) selWmPosMain.value = selWmPos.value;

                const chkWm = document.getElementById('chk-modal-watermark');
                const chkWmMain = document.getElementById('chk-watermark');
                if (chkWm && chkWmMain) {
                    chkWmMain.checked = chkWm.checked;
                    toggleWatermarkControls();
                }

                closeAiSettingsModal();
                logTerm('AI Director settings saved.');
            }

            let aiSelectedMood = 'Hype & Energetic';

            function selectVideoMood(mood) {
                aiSelectedMood = mood;
                const moodMap = {
                    'Hype & Energetic': 'mood-hype',
                    'Chill Lo-Fi Aesthetic': 'mood-chill',
                    'Dark & Gritty Street': 'mood-dark',
                    'Cinematic Dramatic': 'mood-cinematic',
                    'Fast-Paced Viral Hook': 'mood-viral',
                    'Custom': 'mood-custom'
                };
                Object.values(moodMap).forEach(id => {
                    const el = document.getElementById(id);
                    if (el) el.classList.remove('active');
                });
                const activeId = moodMap[mood];
                if (activeId) {
                    const activeEl = document.getElementById(activeId);
                    if (activeEl) activeEl.classList.add('active');
                }
                const badge = document.getElementById('modal-mood-badge');
                if (badge) badge.innerText = mood.toUpperCase();

                const customWrap = document.getElementById('custom-mood-input-wrap');
                if (customWrap) {
                    customWrap.style.display = (mood === 'Custom') ? 'block' : 'none';
                    if (mood === 'Custom') {
                        document.getElementById('input-modal-custom-mood')?.focus();
                    }
                }
            }

            function openAiDirectorModal() {
                const modal = document.getElementById('modal-ai-settings');
                if (modal) modal.style.display = 'flex';
            }

            function openAiSettingsModal() {
                openAiDirectorModal();
            }

            function closeAiSettingsModal() {
                const modal = document.getElementById('modal-ai-settings');
                if (modal) modal.style.display = 'none';
            }

            function triggerAiAutoEdit() {
                openAiDirectorModal();
            }

            async function runAiDirectorFromModal() {
                let effectiveMood = aiSelectedMood;
                const nicheInp = document.getElementById('input-modal-niche-prompt');
                const customInp = document.getElementById('input-modal-custom-mood');
                let customPrompt = (nicheInp && nicheInp.value.trim()) ? nicheInp.value.trim() : ((customInp && customInp.value.trim()) ? customInp.value.trim() : null);
                if (aiSelectedMood === 'Custom') {
                    if (!customPrompt) {
                        return alert('Please enter your niche/subtitle vision in the prompt box.');
                    }
                    effectiveMood = customPrompt;
                } else if (customPrompt) {
                    effectiveMood = `${aiSelectedMood} — ${customPrompt}`;
                }

                const musicPref = document.getElementById('select-modal-music')?.value || 'auto_match';
                const runBtn = document.getElementById('btn-modal-run-director');
                const mainBtn = document.getElementById('btn-ai-auto-edit');

                if (runBtn) {
                    runBtn.innerHTML = 'Directing with CineCut 3B...';
                    runBtn.disabled = true;
                }
                if (mainBtn) {
                    mainBtn.innerHTML = `AI Directing (${aiTargetDurationSec}s)...`;
                    mainBtn.disabled = true;
                }

                logTerm(`Local AI Director (CineCut 3B) analyzing footage for "${effectiveMood}" mood with ${aiPacingMode} pacing...`);

                try {
                    const res = await fetch('/api/editor/ai-auto-edit', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            timeline_clips: timelineClips,
                            target_duration: aiTargetDurationSec,
                            pacing_mode: aiPacingMode,
                            include_bin_media: aiIncludeBinMedia,
                            music_preference: musicPref,
                            video_mood: aiSelectedMood,
                            custom_mood_prompt: customPrompt,
                            caption_preset: captionPreset || 'hormozi'
                        })
                    });

                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : `Server returned HTTP ${res.status}.`;
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }

                    if (res.ok && d.status === 'success') {
                        timelineClips = d.edited_clips;
                        window.aiTitleCardConfig = d.title_card || null;
                        window.aiEndCreditsConfig = d.end_credits || null;
                        hasUserModifiedTimeline = true;
                        selectedClipIdx = 0;

                        // Sync Music Track A1
                        if (d.music_duration) musicDurationSec = d.music_duration;
                        const musicSel = document.getElementById('select-music-track');
                        if (d.music_track && musicSel) {
                            musicSel.value = d.music_track;
                            updateTimelineMusic();
                        }

                        if (d.sfx_cues && d.sfx_cues.length > 0) {
                            timelineSfxCues = d.sfx_cues;
                            updateSfxCuesBadge();
                        }

                        // Sync Watermark & Captions state from AI Director (including generated niche logos)
                        if (d.recommended_watermark && d.recommended_watermark !== 'none' && typeof loadStylesAndWatermarks === 'function') {
                            await loadStylesAndWatermarks();
                        }
                        const chkWm = document.getElementById('chk-watermark');
                        const selWm = document.getElementById('select-watermark');
                        const selWmModal = document.getElementById('select-modal-watermark');
                        const chkWmModal = document.getElementById('chk-modal-watermark');
                        const wmMotionSel = document.getElementById('select-watermark-motion');
                        if (d.enable_watermark && d.recommended_watermark && d.recommended_watermark !== 'none') {
                            if (chkWm) chkWm.checked = true;
                            if (chkWmModal) chkWmModal.checked = true;
                            if (selWm) {
                                if (![...selWm.options].some(o => o.value === d.recommended_watermark)) {
                                    const opt = document.createElement('option');
                                    opt.value = d.recommended_watermark;
                                    opt.text = d.recommended_watermark;
                                    selWm.appendChild(opt);
                                }
                                selWm.value = d.recommended_watermark;
                            }
                            if (selWmModal) selWmModal.value = d.recommended_watermark;
                        } else {
                            if (chkWm && chkWmModal) chkWm.checked = chkWmModal.checked;
                            if (selWm && selWmModal && selWmModal.value) selWm.value = selWmModal.value;
                        }
                        if (wmMotionSel && wmMotionSel.value === 'ai_adaptive') wmMotionSel.value = 'fade_in';
                        if (typeof updateWatermarkSettings === 'function') updateWatermarkSettings();

                        if (d.recommended_caption_mode && typeof setCaptionMode === 'function') {
                            setCaptionMode(d.recommended_caption_mode);
                        }
                        if (d.recommended_caption_preset) {
                            captionPreset = d.recommended_caption_preset;
                            const presetSel = document.getElementById('select-caption-preset');
                            if (presetSel) {
                                presetSel.value = captionPreset;
                                if (typeof applyCaptionPreset === 'function') applyCaptionPreset();
                            }
                        }

                        // Sync AI Auto-Music Guard off when AI selected an explicit soundtrack
                        const chkMusicDetect = document.getElementById('chk-auto-music-detect');
                        if (chkMusicDetect && d.music_track && d.music_track !== 'none') {
                            chkMusicDetect.checked = false;
                        }

                        // Populate preview caption lines if provided while keeping true speech ASR burn-in
                        captionLines = Array.isArray(d.caption_lines) ? d.caption_lines : [];
                        renderCaptionLines();
                        updateOverlayText();

                        // Update AI Intelligence Sidebar with real Llama-3.2-3B reasoning
                        const diagScore = document.getElementById('diag-score');
                        if (diagScore) diagScore.innerText = `RETENTION: ${d.retention_score || 95} / 100`;
                        const diagHook = document.getElementById('diag-hook');
                        if (diagHook) diagHook.innerText = `"${d.hook_text}"`;
                        const diagReason = document.getElementById('diag-reason');
                        if (diagReason) diagReason.innerText = d.reasoning || 'Directed sequence matching target aesthetic arc.';
                        const diagCaption = document.getElementById('diag-caption');
                        if (diagCaption) diagCaption.value = `${d.caption || d.hook_text}\n\n${(d.hashtags || ['#streetart', '#slumart', '#viral', '#shorts']).join(' ')}`;

                        closeAiSettingsModal();
                        renderTimeline();
                        updateClipInspector();
                        if (timelineClips.length > 0) {
                            const first = timelineClips[0];
                            previewMediaInPlayer(`/media/${first.filename}`, first.media_type, first.filename, 0.0, false);
                        }

                        logTerm(`AI Director (CineCut 3B): ${d.reasoning}`);
                        logTerm(`AI Edit ready! ${timelineClips.length} cuts (${d.total_duration.toFixed(1)}s total). Soundtrack: ${d.music_track}`);
                    } else {
                        alert('AI Auto-Edit failed: ' + (d.detail || d.message || 'Unknown error'));
                    }
                } catch(e) {
                    alert('AI Director error: ' + e.message);
                } finally {
                    if (runBtn) {
                        runBtn.innerHTML = 'Run AI Director (CineCut 3B)';
                        runBtn.disabled = false;
                    }
                    if (mainBtn) {
                        mainBtn.innerHTML = `AI Auto-Edit Timeline (${aiTargetDurationSec}s)`;
                        mainBtn.disabled = false;
                    }
                }
            }

            async function searchOnlineMusic() {
                const q = document.getElementById('music-query').value.trim();
                if (!q) return alert('Enter a music vibe or keyword.');
                const btn = document.getElementById('btn-search-music');
                const resDiv = document.getElementById('music-results');
                btn.innerText = 'Searching...';
                btn.disabled = true;
                resDiv.innerHTML = '<div style="color:var(--text-muted); font-size:11px; padding:6px;">Searching Creative Commons & royalty-free tracks online...</div>';

                try {
                    const res = await fetch('/api/editor/search-music', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ query: q, limit: 4 })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    const list = d.results || [];
                    if (list.length === 0) {
                        resDiv.innerHTML = '<div style="color:var(--text-muted); font-size:11px; padding:6px;">No tracks found. Try different vibe words.</div>';
                        return;
                    }
                    resDiv.innerHTML = list.map(t => `
                        <div style="display:flex; justify-content:space-between; align-items:center; padding:6px 0; border-bottom:1px solid #1f1f23; font-size:11px;">
                            <div style="max-width:70%;">
                                <div style="font-weight:600; color:#f4f4f5; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${t.title}</div>
                                <div style="color:var(--text-muted);">${t.duration} • ${t.uploader}</div>
                            </div>
                            <button class="btn btn-secondary btn-sm" onclick="downloadAndSelectMusic('${t.id}', '${t.title.replace(/'/g, "\\'")}')">
                                Add to Track A1
                            </button>
                        </div>
                    `).join('');
                } catch(e) {
                    resDiv.innerHTML = '<div style="color:var(--red); font-size:11px; padding:6px;">Search error.</div>';
                } finally {
                    btn.innerText = 'Search';
                    btn.disabled = false;
                }
            }

            async function downloadAndSelectMusic(id, title) {
                const resDiv = document.getElementById('music-results');
                resDiv.innerHTML = `<div style="color:var(--cyan); font-size:11px; padding:6px;">Downloading audio and dropping onto Track A1 (${title})...</div>`;
                try {
                    const res = await fetch('/api/editor/download-music', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ id, title })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok) {
                        await loadMusicTracks();
                        setTimelineMusicTrack(d.track.id);
                        resDiv.innerHTML = `<div style="color:var(--green); font-size:11px; padding:6px;">Track downloaded & assigned to Track A1: <b>${d.track.filename}</b></div>`;
                    }
                } catch(e) {
                    alert('Download error: ' + e.message);
                }
            }

            // STYLES & WATERMARKS
            window.allEditorStyles = [];
            function updateStyleTemplateDetails(styleName) {
                const s = (window.allEditorStyles || []).find(x => x.name === styleName);
                if (!s) return;
                const titleEl = document.getElementById('style-meta-title');
                const descEl = document.getElementById('style-meta-desc');
                const aslEl = document.getElementById('style-meta-asl');
                if (titleEl) titleEl.textContent = s.title || s.name;
                if (descEl) descEl.textContent = s.description || 'Cinematic aesthetic preset';
                if (aslEl) {
                    const asl = s.metrics?.average_shot_length_sec ? `${s.metrics.average_shot_length_sec}s ASL` : 'Dynamic ASL';
                    const wpm = s.metrics?.words_per_minute ? ` • ${s.metrics.words_per_minute} WPM` : '';
                    aslEl.textContent = `${asl}${wpm}`;
                }
            }

            async function loadStylesAndWatermarks() {
                try {
                    const [resStyles, resMarks] = await Promise.all([
                        fetch('/api/editor/styles').then(r => r.json()),
                        fetch('/api/editor/watermarks').then(r => r.json())
                    ]);
                    window.allEditorStyles = resStyles.styles || [];
                    const selStyle = document.getElementById('select-style-template');
                    if (selStyle) {
                        selStyle.innerHTML = (resStyles.styles || []).map(s => `<option value="${s.name}">${(s.title || s.name).toUpperCase()} - ${s.description}</option>`).join('');
                        if (resStyles.styles && resStyles.styles.length > 0) {
                            updateStyleTemplateDetails(selStyle.value);
                        }
                    }

                    const selWm = document.getElementById('select-watermark');
                    if (selWm) {
                        window.allWatermarksCatalog = resMarks.watermarks || [];
                        selWm.innerHTML = '<option value="none">-- No Watermark --</option>' + 
                            (resMarks.watermarks || []).map(w => `<option value="${w.id}">${w.name}${w.is_custom ? ' (Custom)' : ''}</option>`).join('');
                        
                        const preferredWm = (resMarks.watermarks || []).find(w => w.id === 'slum_art_website_pill.png')
                            || (resMarks.watermarks || [])[0];
                        selWm.value = preferredWm ? preferredWm.id : 'none';
                        const chkWm = document.getElementById('chk-watermark');
                        if (chkWm) chkWm.checked = Boolean(preferredWm);
                        const wrap = document.getElementById('watermark-controls-wrap');
                        if (wrap) wrap.style.display = preferredWm ? 'block' : 'none';
                        const wmMotionSel = document.getElementById('select-watermark-motion');
                        if (wmMotionSel) wmMotionSel.value = 'fade_in';

                        updateWatermarkSettings();
                    }
                } catch(e) {}
            }

            // COMPILE TIMELINE (Photos + Videos + Custom Captions + Ducked Music)
            async function compileTimeline() {
                if (timelineClips.length === 0) {
                    alert('Timeline is empty! Add clips from the Media Bin or click "AI Auto-Edit" to create a sequence before compiling.');
                    return;
                }

                const style = document.getElementById('select-style-template').value;
                const music = document.getElementById('select-music-track').value;
                const enableWatermark = document.getElementById('chk-watermark') ? document.getElementById('chk-watermark').checked : false;
                const watermark = enableWatermark ? (document.getElementById('select-watermark')?.value || 'none') : 'none';
                const blur = document.getElementById('chk-blur').checked;
                const fades = document.getElementById('chk-fades').checked;

                const watermarkPos = document.getElementById('select-watermark-pos') ? document.getElementById('select-watermark-pos').value : 'top_right';
                const watermarkWidth = document.getElementById('select-watermark-size') ? parseInt(document.getElementById('select-watermark-size').value) : 280;
                const watermarkMotion = document.getElementById('select-watermark-motion') ? document.getElementById('select-watermark-motion').value : 'fade_in';
                const detectMusic = document.getElementById('chk-auto-music-detect') ? document.getElementById('chk-auto-music-detect').checked : false;
                const separateStems = document.getElementById('chk-separate-stems') ? document.getElementById('chk-separate-stems').checked : true;

                const font = document.getElementById('select-caption-font').value;
                const preset = document.getElementById('select-caption-preset').value;

                const btn = document.getElementById('btn-compile');
                btn.innerText = `Compiling ${timelineClips.length} items + Custom ${font} Captions...`;
                btn.disabled = true;

                try {
                    const res = await fetch('/api/editor/process', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            timeline_clips: timelineClips,
                            style_name: style,
                            music_track: music,
                            watermark: watermark,
                            enable_blur_in: blur,
                            enable_fades: fades,
                            caption_preset: preset,
                            caption_font: font,
                            caption_position: captionPosition,
                            caption_custom_lines: captionMode === 'speech_only' ? null : captionLines,
                            music_start: musicStartSec,
                            music_duration: musicDurationSec,
                            blur_duration: blurDurationSec,
                            caption_start: captionStartSec,
                            caption_end: captionEndSec,
                            detect_existing_music: detectMusic,
                            separate_dialogue_music: separateStems,
                            enable_watermark: enableWatermark,
                            watermark_position: watermarkPos,
                            watermark_width: watermarkWidth,
                            watermark_motion: watermarkMotion,
                            caption_mode: captionMode,
                            sfx_cues: timelineSfxCues,
                            enable_title_card: !!window.aiTitleCardConfig,
                            title_card_config: window.aiTitleCardConfig || null,
                            enable_end_credits: !!window.aiEndCreditsConfig,
                            end_credits_config: window.aiEndCreditsConfig || null
                        })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok) {
                        latestRenderedVideo = d.output_video;

                        const dlUrl = d.download_url || `/api/editor/download/${d.output_video}`;
                        const dlBtn = document.getElementById('btn-download-rendered');
                        if (dlBtn) {
                            dlBtn.href = dlUrl;
                            dlBtn.download = d.output_video;
                            dlBtn.style.display = 'inline-flex';
                        }
                        const dockDl = document.getElementById('cv-btn-download');
                        if (dockDl) {
                            dockDl.style.display = 'inline-flex';
                            dockDl.onclick = () => { window.location.href = dlUrl; };
                        }
                        try {
                            const autoDl = document.createElement('a');
                            autoDl.href = dlUrl;
                            autoDl.download = d.output_video;
                            document.body.appendChild(autoDl);
                            autoDl.click();
                            document.body.removeChild(autoDl);
                        } catch(dlErr) {}

                        logTerm(`Video compiled & rendered to ${d.output_video}. Direct download initiated.`);

                        document.getElementById('diag-score').innerText = `RETENTION: ${d.retention_score || 92} / 100`;
                        document.getElementById('diag-hook').innerText = `"${d.hook_text}"`;
                        document.getElementById('diag-reason').innerText = d.hook_reasoning || 'Pacing and curiosity gap optimized across video and photos.';
                        document.getElementById('diag-caption').value = `${d.caption}\n\n${(d.hashtags || []).join(' ')}`;

                        const player = document.getElementById('player');
                        const pImg = document.getElementById('player-img');
                        pImg.style.display = 'none';
                        player.style.display = 'block';

                        const vidUrl = `${d.video_url}?t=${Date.now()}`;
                        player.setAttribute('data-loaded-src', vidUrl);
                        player.src = vidUrl;
                        player.currentTime = 0;
                        player.play().catch(e => {});

                        await loadMediaFiles();
                        await loadRawFiles();
                    } else {
                        alert('Compilation failed: ' + d.detail);
                    }
                } catch(e) {
                    alert('Render error: ' + e.message);
                } finally {
                    btn.innerText = 'Compile & Render Timeline';
                    btn.disabled = false;
                }
            }

            function transferToFleet() {
                if (!latestRenderedVideo) return alert('Compile the timeline first.');
                switchTab('farm');
                document.getElementById('fleet-media').value = latestRenderedVideo;
                document.getElementById('fleet-text').value = document.getElementById('diag-caption').value;
            }

            // FLEET
            const ACTIONS = {
                instagram: [
                    { id: 'post_reel', label: 'Post Reel (Video)', needsMedia: true, hasTags: true, recipient: false },
                    { id: 'post_feed', label: 'Post Feed (Photo/Video)', needsMedia: true, hasTags: true, recipient: false },
                    { id: 'post_story', label: 'Post Story', needsMedia: true, hasTags: false, recipient: false },
                    { id: 'send_dm', label: 'Direct Message', needsMedia: false, hasTags: false, recipient: true, recipLabel: 'Instagram Username' }
                ],
                whatsapp: [
                    { id: 'whatsapp_message', label: 'Send Direct Message (Single Contact)', needsMedia: true, hasTags: false, recipient: true, recipLabel: 'Phone with Country Code' },
                    { id: 'whatsapp_sequence', label: 'Send Multi-Contact Sequence (Personalized with {name})', needsMedia: true, hasTags: false, recipient: false },
                    { id: 'whatsapp_status', label: 'Post Status Update (Video)', needsMedia: true, hasTags: false, recipient: false }
                ],
                twitter: [
                    { id: 'tweet', label: 'Publish Tweet / Post', needsMedia: true, hasTags: true, recipient: false },
                    { id: 'send_dm', label: 'Direct Message', needsMedia: false, hasTags: false, recipient: true, recipLabel: 'Recipient Handle' }
                ],
                linkedin: [
                    { id: 'linkedin_post', label: 'Share Update', needsMedia: true, hasTags: true, recipient: false }
                ],
                youtube: [
                    { id: 'post_short', label: 'Upload Short', needsMedia: true, hasTags: true, recipient: false }
                ]
            };

            function updatePlatformActions() {
                const plat = document.getElementById('fleet-platform').value;
                const acts = ACTIONS[plat] || [];
                document.getElementById('fleet-action').innerHTML = acts.map(a => `<option value="${a.id}">${a.label}</option>`).join('');
                toggleActionFields();
            }

            async function loadHarvestedContacts() {
                try {
                    const res = await fetch('/api/fleet/contacts');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    const sel = document.getElementById('fleet-harvested-contacts');
                    if (!sel) return;
                    sel.innerHTML = `
                        <option value="">-- Harvested Fleet Contacts DB (${d.total_contacts || 0} contacts online) --</option>
                        <option value="auto_contacts" style="color: #38bdf8; font-weight: bold;">Auto-Disperse: Each phone messages its own first 20 contacts</option>
                    `;
                    (d.contacts || []).forEach(c => {
                        const opt = document.createElement('option');
                        opt.value = c.phone;
                        opt.setAttribute('data-name', c.name || '');
                        opt.innerText = `${c.name} (${c.phone})`;
                        sel.appendChild(opt);
                    });
                } catch(e) {}
            }

            function applyHarvestedContact(val) {
                if (!val) return;
                if (val === 'auto_contacts') {
                    document.getElementById('fleet-phone').value = 'auto_contacts';
                    document.getElementById('phone-preview-badge').innerHTML = '<span style="color:#38bdf8; font-weight: bold;">Autonomous Multi-Disperse: Every connected phone sends to its own first 20 contacts!</span>';
                    window.selectedFleetContactName = '';
                    return;
                }
                const sel = document.getElementById('fleet-harvested-contacts');
                const opt = (sel && sel.selectedIndex >= 0) ? sel.options[sel.selectedIndex] : null;
                window.selectedFleetContactName = opt ? (opt.getAttribute('data-name') || '') : '';

                let phone = val.replace(/[^0-9]/g, '');
                const ccSel = document.getElementById('fleet-country-code');
                for (let opt of ccSel.options) {
                    if (phone.startsWith(opt.value)) {
                        ccSel.value = opt.value;
                        phone = phone.substring(opt.value.length);
                        break;
                    }
                }
                document.getElementById('fleet-phone').value = phone;
                updateFormattedPhonePreview();
            }

            function updateFormattedPhonePreview() {
                const raw = document.getElementById('fleet-phone').value.trim();
                if (raw === 'auto_contacts') {
                    document.getElementById('phone-preview-badge').innerHTML = '<span style="color:#38bdf8; font-weight: bold;">Autonomous Multi-Disperse: Every connected phone sends to its own first 20 contacts!</span>';
                    return;
                }
                const cc = document.getElementById('fleet-country-code').value;
                let digits = raw.replace(/[^0-9]/g, '');
                if (cc === '91' && digits.length === 11 && digits.startsWith('0')) {
                    digits = digits.substring(1);
                }
                const badge = document.getElementById('phone-preview-badge');
                if (digits.length >= 10) {
                    badge.innerHTML = `WhatsApp Target: <span style="color:#38bdf8;">+${cc} ${digits}</span> (E.164: <code style="color:#a7f3d0;">${cc}${digits}</code>)`;
                } else {
                    badge.innerHTML = `WhatsApp Target: +${cc} (enter 10-digit number)`;
                }
            }

            function toggleActionFields() {
                const plat = document.getElementById('fleet-platform').value;
                const actId = document.getElementById('fleet-action').value;
                const act = (ACTIONS[plat] || []).find(a => a.id === actId) || {};

                document.getElementById('wrap-media').style.display = act.needsMedia ? 'block' : 'none';
                document.getElementById('wrap-tags').style.display = act.hasTags ? 'block' : 'none';
                document.getElementById('wrap-recipient').style.display = act.recipient ? 'block' : 'none';

                const isSeq = (plat === 'whatsapp' && actId === 'whatsapp_sequence');
                const seqOpt = document.getElementById('wrap-sequence-options');
                if (seqOpt) seqOpt.style.display = isSeq ? 'block' : 'none';

                const isWhatsAppPhone = (plat === 'whatsapp' && actId === 'whatsapp_message');
                document.getElementById('wrap-phone-input').style.display = isWhatsAppPhone ? 'block' : 'none';
                document.getElementById('fleet-recipient').style.display = isWhatsAppPhone ? 'none' : 'block';

                if (act.recipient) {
                    if (isWhatsAppPhone) {
                        document.getElementById('lbl-recipient').innerText = 'WhatsApp Recipient (Country Code + Phone)';
                        loadHarvestedContacts();
                        updateFormattedPhonePreview();
                    } else if (plat === 'instagram') {
                        document.getElementById('lbl-recipient').innerText = 'Instagram Recipient Username (@handle)';
                    } else {
                        document.getElementById('lbl-recipient').innerText = act.recipLabel;
                    }
                }
            }

            async function rewriteCurrentMessageWithAI() {
                const ta = document.getElementById('fleet-text');
                const curText = ta.value.trim();
                if (!curText) {
                    alert('Type a draft message into the text box first before rewriting.');
                    return;
                }
                const btn = document.getElementById('btn-ai-rewrite');
                const origHtml = btn.innerHTML;
                btn.innerHTML = 'Rewriting with Local AI...';
                btn.disabled = true;

                const platform = document.getElementById('fleet-platform').value;

                try {
                    const res = await fetch('/api/fleet/rewrite-human', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ text: curText, platform: platform, tone: 'casual' })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok && d.rewritten) {
                        ta.value = d.rewritten;
                        logTerm(`AI humanized message: "${d.rewritten}"`);
                    } else {
                        alert('Rewrite failed: ' + (d.detail || 'Unknown error'));
                    }
                } catch(e) {
                    alert('Rewrite error: ' + e.message);
                } finally {
                    btn.innerHTML = origHtml;
                    btn.disabled = false;
                }
            }

            function toggleAIGenerator() {
                const d = document.getElementById('ai-caption-drawer');
                if (!d) return;
                d.style.display = (d.style.display === 'none' || !d.style.display) ? 'block' : 'none';
            }

            async function generateAICaptions() {
                const topic = document.getElementById('ai-topic-input').value.trim() || 'street art transformation from blank wall to viral mural';
                const tone = document.getElementById('ai-tone-select').value;
                const platform = document.getElementById('fleet-platform').value;
                const btn = document.getElementById('btn-run-ai-captions');
                const list = document.getElementById('ai-results-list');

                btn.disabled = true;
                btn.innerText = 'Analyzing with LLM...';
                list.innerHTML = '<div style="font-size:11px; color:#38bdf8; padding:8px; text-align:center;">Local CineCut 3B running neural inference...</div>';

                try {
                    const res = await fetch('/api/fleet/generate-captions', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ topic, platform, count: 5, tone })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok && d.variations && d.variations.length > 0) {
                        list.innerHTML = d.variations.map((v, idx) => `
                            <div style="background:#09090b; border:1px solid #27272a; border-radius:6px; padding:8px; cursor:pointer;" onclick="applyAICaption(${idx})">
                                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                                    <span style="font-size:10px; font-weight:700; color:#38bdf8; text-transform:uppercase;">Variant ${v.variant_id}: ${v.hook || 'High Retention'}</span>
                                    <span style="font-size:9px; color:#34d399; background:rgba(52,211,153,0.1); padding:2px 6px; border-radius:3px;">USE THIS</span>
                                </div>
                                <div style="font-size:11px; color:#e4e4e7; margin-bottom:4px;">${v.caption}</div>
                                <div style="font-size:10px; color:#71717a;">${(v.hashtags || []).join(' ')}</div>
                            </div>
                        `).join('');
                        window._currentAIVariations = d.variations;
                    } else {
                        list.innerHTML = `<div style="color:#f87171; font-size:11px; padding:8px;">Generation failed: ${d.detail || 'Error'}</div>`;
                    }
                } catch(e) {
                    list.innerHTML = `<div style="color:#f87171; font-size:11px; padding:8px;">Error: ${e.message}</div>`;
                } finally {
                    btn.disabled = false;
                    btn.innerText = 'Generate with AI';
                }
            }

            function applyAICaption(idx) {
                if (!window._currentAIVariations || !window._currentAIVariations[idx]) return;
                const v = window._currentAIVariations[idx];
                document.getElementById('fleet-text').value = v.caption;
                if (v.hashtags && v.hashtags.length > 0) {
                    document.getElementById('fleet-tags').value = v.hashtags.join(' ');
                }
                logTerm(`Loaded AI Variant ${v.variant_id}: "${v.hook || v.caption.substring(0, 30)}..."`);
                toggleAIGenerator();
            }

            // SAVED MESSAGE TEMPLATES & VARIABLES
            async function loadSavedTemplates() {
                try {
                    const res = await fetch('/api/fleet/templates');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    const sel = document.getElementById('fleet-template-preset');
                    if (!sel) return;
                    sel.innerHTML = '<option value="">-- Load Saved Message Preset --</option>' + 
                        (d.templates || []).map(t => `<option value="${t.id}">${t.name}</option>`).join('');
                    window._savedTemplates = d.templates || [];
                } catch(e) {}
            }

            function applySavedTemplate(tplId) {
                if (!tplId) return;
                const tpl = (window._savedTemplates || []).find(t => t.id === tplId);
                if (!tpl) return;
                document.getElementById('fleet-text').value = tpl.text;
                if (tpl.hashtags) {
                    document.getElementById('fleet-tags').value = tpl.hashtags;
                }
                logTerm(`Loaded template preset: "${tpl.name}"`);
            }

            async function saveCurrentAsTemplate() {
                const text = document.getElementById('fleet-text').value.trim();
                const hashtags = document.getElementById('fleet-tags').value.trim();
                if (!text) {
                    alert('Please enter message text to save as a preset.');
                    return;
                }
                const name = prompt('Enter a name for this message template preset:', 'My Viral Template');
                if (!name || !name.trim()) return;

                try {
                    const res = await fetch('/api/fleet/templates', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: name.trim(), text, hashtags })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok) {
                        logTerm(`Saved template preset: "${name}"`);
                        await loadSavedTemplates();
                        document.getElementById('fleet-template-preset').value = d.template.id;
                    } else {
                        alert('Failed to save template: ' + (d.detail || 'Error'));
                    }
                } catch(e) {
                    alert('Error saving template: ' + e.message);
                }
            }

            async function deleteSelectedTemplate() {
                const sel = document.getElementById('fleet-template-preset');
                const tplId = sel ? sel.value : '';
                if (!tplId) {
                    alert('Select a saved template preset from the dropdown to delete.');
                    return;
                }
                const tpl = (window._savedTemplates || []).find(t => t.id === tplId);
                const name = tpl ? tpl.name : tplId;
                if (!confirm(`Delete template preset "${name}"?`)) return;

                try {
                    const res = await fetch(`/api/fleet/templates/${tplId}`, { method: 'DELETE' });
                    if (res.ok) {
                        logTerm(`Deleted template preset: "${name}"`);
                        await loadSavedTemplates();
                        document.getElementById('fleet-template-preset').value = '';
                    } else {
                        alert('Failed to delete template.');
                    }
                } catch(e) {
                    alert('Error deleting template: ' + e.message);
                }
            }

            function insertVariable(varText) {
                const ta = document.getElementById('fleet-text');
                if (!ta) return;
                const start = ta.selectionStart;
                const end = ta.selectionEnd;
                const val = ta.value;
                ta.value = val.substring(0, start) + varText + val.substring(end);
                ta.focus();
                ta.selectionStart = ta.selectionEnd = start + varText.length;
                logTerm(`Inserted variable ${varText} into message.`);
            }

            async function loadMediaFiles() {
                try {
                    const res = await fetch('/api/media-files');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    document.getElementById('fleet-media').innerHTML = '<option value="">-- No Attachment (Text Only) --</option>' + 
                        (d.files || []).map(f => `<option value="${f}">${f}</option>`).join('');
                } catch(e) {}
            }

            function logTerm(msg) {
                const t = document.getElementById('term');
                const now = new Date().toTimeString().split(' ')[0];
                t.innerHTML += `<div class="term-line"><span class="term-time">[${now}]</span> ${msg}</div>`;
                t.scrollTop = t.scrollHeight;
            }

            async function dispatchFleetTask() {
                const target = document.getElementById('fleet-target').value;
                const platform = document.getElementById('fleet-platform').value;
                const action = document.getElementById('fleet-action').value;
                const text = document.getElementById('fleet-text').value;
                const tags = document.getElementById('fleet-tags').value.split(' ').filter(Boolean);
                const media = document.getElementById('fleet-media').value;
                const use_ai_variations = document.getElementById('fleet-ai-variations').checked;

                const distModeEl = document.getElementById('fleet-dist-mode');
                const seqCountEl = document.getElementById('fleet-seq-count');
                const seqDelayEl = document.getElementById('fleet-seq-delay');

                const distribution_mode = distModeEl ? distModeEl.value : 'distributed';
                const sequence_count = seqCountEl ? parseInt(seqCountEl.value || '5') : 5;
                const delay_sec = seqDelayEl ? parseInt(seqDelayEl.value || '8') : 8;

                let recipient = document.getElementById('fleet-recipient').value.trim();
                let recipientName = window.selectedFleetContactName || '';
                let recipientUsername = '';

                if (platform === 'whatsapp' && action === 'whatsapp_message') {
                    const rawVal = document.getElementById('fleet-phone').value.trim();
                    if (rawVal === 'auto_contacts') {
                        recipient = 'auto_contacts';
                    } else {
                        const cc = document.getElementById('fleet-country-code').value;
                        let num = rawVal.replace(/[^0-9]/g, '');
                        if (cc === '91' && num.length === 11 && num.startsWith('0')) {
                            num = num.substring(1);
                        }
                        if (num.startsWith(cc) && num.length > 10) {
                            recipient = num;
                        } else {
                            recipient = cc + num;
                        }
                    }
                } else if (platform === 'instagram' || platform === 'twitter') {
                    recipientUsername = recipient.replace('@', '').trim();
                }

                logTerm(`Dispatching [${platform.toUpperCase()} -> ${action}] to ${target}...`);
                if (use_ai_variations) {
                    logTerm(`AI Variations enabled: Generating unique hook and copy per phone/contact.`);
                }
                if (action === 'whatsapp_sequence') {
                    logTerm(`Sequential mode: ${sequence_count} contacts/phone, ${delay_sec}s pacing delay, mode: ${distribution_mode}.`);
                }

                try {
                    const res = await fetch('/api/dispatch', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            target, platform, action, text, hashtags: tags, media_file: media, recipient,
                            recipient_name: recipientName, recipient_username: recipientUsername,
                            sequence_count, delay_sec, use_ai_variations, distribution_mode
                        })
                    });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (res.ok) {
                        logTerm(`Success: Task ${d.task_id} queued to ${d.dispatched_count || 1} node(s). Heads-up notification fired on hardware.`);
                    } else {
                        logTerm(`Failed: ${d.detail}`);
                    }
                } catch(e) {
                    logTerm(`Network error: ${e.message}`);
                }
            }

            async function pollDevices() {
                try {
                    const res = await fetch('/api/devices');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    document.getElementById('fleet-count').innerText = d.total_online;
                    const tbody = document.getElementById('fleet-table');
                    const sel = document.getElementById('fleet-target');
                    const cur = sel.value;

                    let opts = '<option value="all">Broadcast to All Connected Devices</option>';
                    if ((d.devices || []).length === 0) {
                        tbody.innerHTML = '<tr><td colspan="5" style="text-align: center; color: var(--text-muted); padding: 24px;">No devices connected. Launch SlumArt Agent APK on phones.</td></tr>';
                    } else {
                        tbody.innerHTML = d.devices.map(dev => {
                            opts += `<option value="${dev.device_id}">${dev.device_id} (${dev.model})</option>`;
                            const a11yBadge = dev.accessibility_active 
                                ? `<span style="font-size:10px; font-weight:700; background:#064e3b; color:#34d399; padding:2px 6px; border-radius:4px; border:1px solid rgba(52,211,153,0.3);">AUTO-TOUCH ACTIVE</span>`
                                : `<span style="font-size:10px; font-weight:700; background:#3f1d24; color:#f87171; padding:2px 6px; border-radius:4px; border:1px solid rgba(239,68,68,0.3);">AUTO-TOUCH OFF</span>`;
                            return `<tr>
                                <td><b>${dev.device_id}</b></td>
                                <td>${dev.model}</td>
                                <td>${dev.battery}%</td>
                                <td>
                                    <div style="display:flex; gap:6px; align-items:center;">
                                        <span style="font-size:11px; font-weight:600; color:${dev.status==='IDLE'?'#10b981':'#eab308'}">${dev.status}</span>
                                        ${a11yBadge}
                                    </div>
                                </td>
                                <td><button class="btn btn-secondary btn-sm" onclick="selectDevice('${dev.device_id}')">Select</button></td>
                            </tr>`;
                        }).join('');
                    }

                    sel.innerHTML = opts;
                    if (cur) sel.value = cur;
                } catch(e) {}
            }

            function selectDevice(id) {
                document.getElementById('fleet-target').value = id;
                logTerm(`Target pinned to: ${id}`);
            }

            let lastFleetLogId = 0;
            async function pollFleetLogs() {
                try {
                    const res = await fetch(`/api/fleet/activity-logs?since_id=${lastFleetLogId}`);
                    if (!res.ok) return;
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    if (d.logs && d.logs.length > 0) {
                        const t = document.getElementById('term');
                        d.logs.forEach(log => {
                            lastFleetLogId = Math.max(lastFleetLogId, log.id);
                            let style = '';
                            if (log.level === 'SUCCESS') {
                                style = 'color: #34d399; font-weight: 700; background: rgba(52,211,153,0.15); padding: 2px 6px; border-radius: 4px; border: 1px solid rgba(52,211,153,0.3);';
                            } else if (log.level === 'ERROR') {
                                style = 'color: #f87171; font-weight: 700; background: rgba(239,68,68,0.15); padding: 2px 6px; border-radius: 4px; border: 1px solid rgba(239,68,68,0.3);';
                            } else if (log.level === 'QUEUED') {
                                style = 'color: #fbbf24; font-weight: 600;';
                            } else if (log.level === 'PROGRESS') {
                                style = 'color: #60a5fa;';
                            }
                            const line = style ? `<span style="${style}">${log.message}</span>` : log.message;
                            if (t) {
                                t.innerHTML += `<div class="term-line"><span class="term-time">[${log.time}]</span> ${line}</div>`;
                                t.scrollTop = t.scrollHeight;
                            }
                        });
                    }
                } catch(e) {}
            }

            async function checkAuth() {
                try {
                    const res = await fetch('/api/scout/auth-status');
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    document.getElementById('dot-ig').className = d.instagram ? 'dot dot-green' : 'dot dot-red';
                    document.getElementById('lbl-ig').innerText = d.instagram ? 'Active' : 'Unauthenticated';
                    document.getElementById('dot-yt').className = d.youtube ? 'dot dot-green' : 'dot dot-red';
                    document.getElementById('lbl-yt').innerText = d.youtube ? 'Active' : 'Unauthenticated';
                } catch(e) {}
            }

            async function openChrome() {
                try {
                    const res = await fetch('/api/scout/open-login-window', { method: 'POST' });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    alert(d.message || 'Google Chrome launched. Log in to Instagram and Google/YouTube, then click Verify Session.');
                } catch(e) {
                    alert('Error launching Chrome: ' + e);
                }
            }

            function formatSeconds(sec) {
                sec = sec || 0;
                const m = Math.floor(sec / 60);
                const s = Math.floor(sec % 60);
                const d = Math.floor((sec % 1) * 10);
                return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}.${d}`;
            }

            // Keyboard shortcuts: Space (Play/Pause), S (Split/Cut), Delete/Backspace (Delete selected timeline item)
            window.addEventListener('keydown', (e) => {
                const act = document.activeElement;
                if (act && (act.tagName === 'INPUT' || act.tagName === 'TEXTAREA' || act.isContentEditable)) return;

                if (e.code === 'Space') {
                    e.preventDefault();
                    togglePlayTimeline();
                } else if (e.key === 's' || e.key === 'S') {
                    e.preventDefault();
                    splitSelectedClipAtPlayhead();
                } else if (e.key === 'Delete' || e.key === 'Backspace' || e.code === 'Delete' || e.code === 'Backspace') {
                    e.preventDefault();
                    deleteSelectedTimelineItem();
                }
            });

            // Timeline Drag & Drop and click handlers
            const laneV1 = document.getElementById('lane-v1');
            if (laneV1) {
                laneV1.addEventListener('dragover', (e) => {
                    e.preventDefault();
                    laneV1.style.background = 'rgba(0, 229, 255, 0.08)';
                });
                laneV1.addEventListener('dragleave', (e) => {
                    e.preventDefault();
                    laneV1.style.background = '';
                });
                laneV1.addEventListener('drop', (e) => {
                    e.preventDefault();
                    laneV1.style.background = '';
                    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                        handleNativeUpload(e.dataTransfer.files, currentFolder !== 'all' ? currentFolder : null);
                    }
                });

            }

            // Clip grid drag-and-drop listener
            const clipGrid = document.getElementById('clip-grid');
            if (clipGrid) {
                clipGrid.addEventListener('dragover', (e) => {
                    e.preventDefault();
                    clipGrid.style.outline = '2px dashed var(--cyan)';
                });
                clipGrid.addEventListener('dragleave', (e) => {
                    e.preventDefault();
                    clipGrid.style.outline = '';
                });
                clipGrid.addEventListener('drop', (e) => {
                    e.preventDefault();
                    clipGrid.style.outline = '';
                    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                        handleNativeUpload(e.dataTransfer.files, currentFolder !== 'all' ? currentFolder : null);
                    }
                });
            }

            let currentTunnelInfo = null;

            async function loadServerInfo() {
                try {
                    const res = await fetch('/api/server-info');
                    if (res.ok) {
                        const info = await res.json();
                        currentTunnelInfo = info.tunnel;
                        const inp = document.getElementById('inp-apk-url');
                        if (inp) inp.value = info.download_url;
                        const qr = document.getElementById('img-apk-qr');
                        if (qr) qr.src = '/api/fleet/qr-download.png?t=' + Date.now();
                        const sizeLbl = document.getElementById('apk-size-label');
                        if (sizeLbl) sizeLbl.innerText = info.apk_size_mb + ' MB';
                        const dlLink = document.getElementById('btn-download-apk-link');
                        if (dlLink) dlLink.href = info.download_url;

                        const isOnline = info.tunnel && info.tunnel.is_active;
                        const hdrBtn = document.getElementById('header-apk-btn');
                        if (hdrBtn) {
                            hdrBtn.innerHTML = `<span style="display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: ${isOnline ? '#38bdf8' : '#10b981'};"></span> Download Agent APK (${info.apk_size_mb} MB)`;
                        }

                        // Update Tunnel UI
                        const badge = document.getElementById('tunnel-badge');
                        const dot = document.getElementById('tunnel-dot');
                        const toggleBtn = document.getElementById('btn-tunnel-toggle');
                        const restartBtn = document.getElementById('btn-tunnel-restart');
                        const statusTxt = document.getElementById('tunnel-status-text');
                        const scanSub = document.getElementById('qr-scan-sub');

                        if (badge) {
                            badge.innerText = isOnline ? 'WORLDWIDE ONLINE' : 'LOCAL WIFI ONLY';
                            badge.style.background = isOnline ? '#064e3b' : '#18181b';
                            badge.style.color = isOnline ? '#34d399' : '#a1a1aa';
                            badge.style.borderColor = isOnline ? '#059669' : '#27272a';
                        }
                        if (dot) {
                            dot.style.background = isOnline ? '#10b981' : '#71717a';
                        }
                        if (toggleBtn) {
                            toggleBtn.innerText = isOnline ? 'Disconnect Public Link' : 'Connect Public Tunnel';
                            toggleBtn.style.background = isOnline ? '#ef4444' : '#2563eb';
                        }
                        if (restartBtn) {
                            restartBtn.style.display = isOnline ? 'inline-block' : 'none';
                        }
                        if (statusTxt) {
                            if (isOnline) {
                                statusTxt.innerHTML = `<span style="color: #34d399; font-weight: 600;">Worldwide link active:</span> <code style="color: #38bdf8;">${info.tunnel.public_url}</code><br>Phones anywhere in the world on 4G/5G mobile data can download the APK and connect automatically.`;
                            } else {
                                statusTxt.innerHTML = 'Public tunnel offline. Devices must be on the same local WiFi. Click "Connect Public Tunnel" to safely enable worldwide remote connectivity.';
                            }
                        }
                        if (scanSub) {
                            scanSub.innerText = isOnline ? 'Point Phone Camera (Worldwide)' : 'Point Android Camera (Local WiFi)';
                        }
                    }
                } catch(e) {}
            }

            async function togglePublicTunnel() {
                const toggleBtn = document.getElementById('btn-tunnel-toggle');
                const isOnline = currentTunnelInfo && currentTunnelInfo.is_active;
                const endpoint = isOnline ? '/api/fleet/tunnel/stop' : '/api/fleet/tunnel/start';
                if (toggleBtn) toggleBtn.innerText = isOnline ? 'Disconnecting...' : 'Connecting...';
                try {
                    const res = await fetch(endpoint, { method: 'POST' });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    await loadServerInfo();
                    logTerm(isOnline ? 'Worldwide tunnel stopped safely. Local network mode restored.' : `Worldwide tunnel active at ${d.public_url}`);
                } catch(e) {
                    alert('Tunnel error: ' + e.message);
                    await loadServerInfo();
                }
            }

            async function restartPublicTunnel() {
                const restartBtn = document.getElementById('btn-tunnel-restart');
                if (restartBtn) restartBtn.innerText = 'Rotating link...';
                try {
                    const res = await fetch('/api/fleet/tunnel/restart', { method: 'POST' });
                    const respText = await res.text();
                    let d;
                    try {
                        d = JSON.parse(respText);
                    } catch(parseErr) {
                        if (!res.ok) {
                            const errHint = res.status === 530 ? 'Cloudflare Tunnel session expired or disconnected. Please reload the dashboard on the active tunnel link.' : (res.status === 524 ? 'Gateway timeout: video compilation took longer than 100s. The process is still rendering in the background.' : `Server returned HTTP ${res.status}.`);
                            throw new Error(errHint);
                        }
                        throw new Error(`Invalid response format: ${respText.slice(0, 120)}`);
                    }
                    await loadServerInfo();
                    logTerm(`Generated new worldwide tunnel link: ${d.public_url}. Re-baked APK with new link.`);
                } catch(e) {
                    alert('Error rotating tunnel link: ' + e.message);
                    await loadServerInfo();
                }
            }

            function copyApkDownloadLink() {
                const inp = document.getElementById('inp-apk-url');
                if (inp) {
                    navigator.clipboard.writeText(inp.value).then(() => {
                        alert('APK download link copied to clipboard: ' + inp.value);
                    }).catch(() => {
                        inp.select();
                        document.execCommand('copy');
                        alert('APK download link copied to clipboard: ' + inp.value);
                    });
                }
            }

            // FLEET POSTING AUTOMATION QUEUE CLIENT
            let fleetPostingQueue = [];

            async function loadPostingQueue() {
                try {
                    const res = await fetch('/api/fleet/queue');
                    if (!res.ok) return;
                    const data = await res.json();
                    if (data && data.status === 'success') {
                        fleetPostingQueue = data.queue || [];
                        renderPostingQueue(data);
                    }
                } catch(e) {}
            }

            function renderPostingQueue(data) {
                const queue = data.queue || [];
                const pending = data.pending || 0;
                const badge = document.getElementById('queue-count-badge');
                if (badge) badge.innerText = `${pending} PENDING`;

                const containers = [
                    document.getElementById('queue-items-container'),
                    document.getElementById('fleet-view-queue-container')
                ];

                const html = queue.length === 0 
                    ? '<div style="color: #71717a; text-align: center; padding: 12px 0; font-size: 11px;">No videos queued yet. Click "Queue Video" to add.</div>'
                    : queue.map(item => {
                        let pillBg = '#1e1b4b';
                        let pillCol = '#a5b4fc';
                        let pillBrd = '#4338ca';
                        let pillTxt = 'QUEUED';
                        if (item.status === 'dispatched') {
                            pillBg = '#064e3b'; pillCol = '#6ee7b7'; pillBrd = '#059669'; pillTxt = 'DISPATCHED';
                        } else if (item.status === 'waiting_prerequisite') {
                            pillBg = '#78350f'; pillCol = '#fde68a'; pillBrd = '#d97706'; pillTxt = 'WAITING SETUP';
                        } else if (item.status === 'completed') {
                            pillBg = '#14532d'; pillCol = '#86efac'; pillBrd = '#16a34a'; pillTxt = 'POSTED';
                        } else if (item.status === 'failed') {
                            pillBg = '#7f1d1d'; pillCol = '#fca5a5'; pillBrd = '#dc2626'; pillTxt = 'FAILED';
                        }

                        const recipInfo = item.recipient ? ` &bull; To: ${item.recipient}` : '';

                        return `
                            <div style="background: #18181b; border: 1px solid #27272a; border-radius: 6px; padding: 8px 10px; display: flex; flex-direction: column; gap: 4px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; gap: 6px;">
                                    <span style="font-weight: 600; color: #f4f4f5; max-width: 170px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px;" title="${item.video_file}">${item.video_file}</span>
                                    <span style="font-size: 9px; font-weight: 700; background: ${pillBg}; color: ${pillCol}; padding: 2px 6px; border-radius: 3px; border: 1px solid ${pillBrd}; text-transform: uppercase;">${pillTxt}</span>
                                </div>
                                <div style="display: flex; justify-content: space-between; align-items: center; font-size: 10px; color: #a1a1aa;">
                                    <span>${(item.platform || 'whatsapp').toUpperCase()} &bull; ${item.action || 'video'}${recipInfo}</span>
                                    <span>${item.created_at || ''}</span>
                                </div>
                                ${item.caption ? `<div style="font-size: 10px; color: #71717a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${item.caption}</div>` : ''}
                                <div style="display: flex; justify-content: flex-end; gap: 6px; margin-top: 4px;">
                                    ${item.status === 'queued' ? `<button type="button" class="btn btn-sm" onclick="dispatchNextQueueItem()" style="background: #10b981; border: none; color: #fff; font-size: 10px; padding: 2px 8px; font-weight: 600;">Post Now</button>` : ''}
                                    <button type="button" class="btn btn-secondary btn-sm" onclick="deleteQueueItem('${item.id}')" style="font-size: 10px; color: #f43f5e; padding: 2px 6px;">Delete</button>
                                </div>
                            </div>
                        `;
                    }).join('');

                containers.forEach(c => {
                    if (c) c.innerHTML = html;
                });
            }

            function openAddToQueueModal(videoFile) {
                const modal = document.getElementById('modal-queue-posting');
                if (!modal) return;

                // Populate video dropdown
                const vidSelect = document.getElementById('queue-modal-video');
                if (vidSelect) {
                    const videoOpts = [];
                    if (latestRenderedVideo) {
                        videoOpts.push(`<option value="${latestRenderedVideo}" selected>[Rendered Output] ${latestRenderedVideo}</option>`);
                    }
                    (rawMediaFiles || []).filter(f => f.media_type === 'video' || (f.name && f.name.endsWith('.mp4'))).forEach(f => {
                        if (f.name !== latestRenderedVideo) {
                            videoOpts.push(`<option value="${f.name}">${f.name} (${formatSeconds(f.duration)})</option>`);
                        }
                    });
                    videoOpts.push(`<option value="__custom__">-- Custom Video Filename --</option>`);
                    vidSelect.innerHTML = videoOpts.join('');

                    if (videoFile) {
                        vidSelect.value = videoFile;
                    }
                }

                // Populate caption if available
                const diagCaption = document.getElementById('diag-caption');
                const modalCaption = document.getElementById('queue-modal-caption');
                if (modalCaption && (!modalCaption.value || modalCaption.value.trim() === '')) {
                    if (diagCaption && diagCaption.value.trim()) {
                        modalCaption.value = diagCaption.value.trim();
                    }
                }

                // Populate device options
                const devSelect = document.getElementById('queue-modal-device');
                if (devSelect) {
                    const devOpts = [`<option value="all" selected>Broadcast to All Connected Devices</option>`];
                    (connectedDevices || []).forEach(d => {
                        devOpts.push(`<option value="${d.device_id}">${d.model || 'Android Node'} (${d.device_id.slice(0, 8)}...)</option>`);
                    });
                    devSelect.innerHTML = devOpts.join('');
                }

                updateQueueModalActions();
                modal.classList.add('active');
            }

            function closeQueueModal() {
                const modal = document.getElementById('modal-queue-posting');
                if (modal) modal.classList.remove('active');
            }

            function onQueueVideoSelectChange() {
                const sel = document.getElementById('queue-modal-video');
                const customWrap = document.getElementById('queue-custom-video-wrap');
                if (sel && customWrap) {
                    customWrap.style.display = sel.value === '__custom__' ? 'block' : 'none';
                }
            }

            function updateQueueModalActions() {
                const plat = document.getElementById('queue-modal-platform').value;
                const acts = ACTIONS[plat] || [];
                const actSelect = document.getElementById('queue-modal-action');
                if (actSelect) {
                    actSelect.innerHTML = acts.map(a => `<option value="${a.id}">${a.label}</option>`).join('');
                }
                onQueueModalActionChange();
            }

            function onQueueModalActionChange() {
                const plat = document.getElementById('queue-modal-platform').value;
                const actId = document.getElementById('queue-modal-action').value;
                const acts = ACTIONS[plat] || [];
                const act = acts.find(a => a.id === actId);
                const recipWrap = document.getElementById('queue-recipient-wrap');
                const recipLbl = document.getElementById('queue-recipient-lbl');
                if (recipWrap && recipLbl) {
                    if (act && act.recipient) {
                        recipWrap.style.display = 'block';
                        recipLbl.innerText = act.recipLabel || 'Recipient';
                    } else {
                        recipWrap.style.display = 'none';
                    }
                }
            }

            function copyCaptionToQueueModal() {
                const diag = document.getElementById('diag-caption');
                const modalCap = document.getElementById('queue-modal-caption');
                if (diag && modalCap) {
                    modalCap.value = diag.value;
                }
            }

            async function submitAddToQueue() {
                const vidSelect = document.getElementById('queue-modal-video');
                let vidFile = vidSelect ? vidSelect.value : '';
                if (vidFile === '__custom__') {
                    const customInp = document.getElementById('queue-custom-video-input');
                    vidFile = customInp ? customInp.value.trim() : '';
                }
                if (!vidFile) {
                    alert('Please select or specify a video file to queue.');
                    return;
                }

                const plat = document.getElementById('queue-modal-platform').value;
                const act = document.getElementById('queue-modal-action').value;
                const dev = document.getElementById('queue-modal-device').value;
                const cap = document.getElementById('queue-modal-caption').value;
                const tagStr = document.getElementById('queue-modal-hashtags').value;
                const recip = document.getElementById('queue-modal-recipient') ? document.getElementById('queue-modal-recipient').value.trim() : '';

                const tags = tagStr.split(/[\\s,]+/).filter(t => t.startsWith('#') || t.length > 0).map(t => t.startsWith('#') ? t : `#${t}`);

                try {
                    const res = await fetch('/api/fleet/queue/add', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            video_file: vidFile,
                            platform: plat,
                            action: act,
                            target: dev,
                            caption: cap,
                            hashtags: tags,
                            recipient: recip
                        })
                    });
                    if (res.ok) {
                        closeQueueModal();
                        logTerm(`Queued '${vidFile}' for APK Fleet Auto-Posting (${plat.toUpperCase()} - ${act}).`);
                        await loadPostingQueue();
                    } else {
                        const err = await res.json();
                        alert('Failed to queue video: ' + (err.detail || 'Server error'));
                    }
                } catch(e) {
                    alert('Queue submission error: ' + e.message);
                }
            }

            async function dispatchNextQueueItem() {
                try {
                    const res = await fetch('/api/fleet/queue/dispatch-next', { method: 'POST' });
                    const data = await res.json();
                    if (data.status === 'success') {
                        const item = data.dispatched;
                        logTerm(`Dispatched queued task (${item.platform} -> ${item.action}) for video '${item.video_file}'.`);
                        await loadPostingQueue();
                    } else if (data.status === 'empty') {
                        logTerm('No pending items in queue.');
                    } else {
                        alert('Dispatch failed: ' + (data.message || 'Unknown error'));
                    }
                } catch(e) {
                    alert('Dispatch error: ' + e.message);
                }
            }

            async function autoDispatchQueue() {
                try {
                    const res = await fetch('/api/fleet/queue/run-all', { method: 'POST' });
                    const data = await res.json();
                    if (data.status === 'started') {
                        logTerm(data.message || 'Started auto-posting queued videos.');
                        await loadPostingQueue();
                    } else if (data.status === 'empty') {
                        logTerm('No queued videos to dispatch.');
                    }
                } catch(e) {
                    alert('Auto-dispatch error: ' + e.message);
                }
            }

            async function deleteQueueItem(itemId) {
                try {
                    const res = await fetch(`/api/fleet/queue/${itemId}`, { method: 'DELETE' });
                    if (res.ok) {
                        await loadPostingQueue();
                    }
                } catch(e) {}
            }

            async function clearPostingQueue() {
                if (!confirm('Clear all queued and posted items from the queue?')) return;
                try {
                    const res = await fetch('/api/fleet/queue/clear', { method: 'POST' });
                    if (res.ok) {
                        await loadPostingQueue();
                        logTerm('Posting queue cleared.');
                    }
                } catch(e) {}
            }

            // Init
            updatePlatformActions();
            checkAuth();
            loadServerInfo();
            loadRawFiles();
            loadMusicTracks();
            loadOnlineMusicCatalog();
            loadSfxCatalog();
            loadStylesAndWatermarks();
            loadMediaFiles();
            loadSavedTemplates();
            renderCaptionLines();
            applyCaptionPreset();
            loadPostingQueue();
            setInterval(loadPostingQueue, 3500);
            setInterval(pollDevices, 2000);
            pollDevices();
            setInterval(pollFleetLogs, 1000);
            pollFleetLogs();
        </script>
        <!-- AI DIRECTOR SETTINGS & MOOD MODAL -->
        <div id="modal-ai-settings" class="modal-overlay" onclick="if(event.target === this) closeAiSettingsModal()">
            <div class="ai-modal-card" style="max-width: 620px;">
                <div class="ai-modal-header">
                    <div class="ai-modal-title">
                        <span style="color: #38bdf8;">[LOCAL AI DIRECTOR]</span>
                        <span>AI Video Director Studio (CineCut 3B)</span>
                    </div>
                    <button type="button" class="ai-modal-close" onclick="closeAiSettingsModal()" title="Close">&times;</button>
                </div>
                <div class="ai-modal-body">
                    
                    <!-- 1. Video Mood & Creative Aesthetic (The Core AI Prompting Section) -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">
                            <span>1. Video Mood & Creative Vibe</span>
                            <span id="modal-mood-badge" style="font-size: 11px; color: #38bdf8; font-weight: 700;">HYPE & ENERGETIC</span>
                        </div>
                        <div class="ai-setting-desc">Direct your local CineCut 3B neural model. The AI will evaluate all footage cuts, select the soundtrack, and pace storytelling to match this mood.</div>
                        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px; margin-top: 8px;">
                            <div class="pacing-card active" id="mood-hype" onclick="selectVideoMood('Hype & Energetic')">
                                <div class="pacing-title">Hype & Energetic</div>
                                <div class="pacing-sub">Fast viral cuts, high beat intensity, punchy transitions.</div>
                            </div>
                            <div class="pacing-card" id="mood-chill" onclick="selectVideoMood('Chill Lo-Fi Aesthetic')">
                                <div class="pacing-title">Chill Lo-Fi Aesthetic</div>
                                <div class="pacing-sub">Smooth relaxed flow, artistic visual reveals, coffee-shop vibe.</div>
                            </div>
                            <div class="pacing-card" id="mood-dark" onclick="selectVideoMood('Dark & Gritty Street')">
                                <div class="pacing-title">Dark & Gritty Street</div>
                                <div class="pacing-sub">Raw contrast, underground urban focus, intense shadows.</div>
                            </div>
                            <div class="pacing-card" id="mood-cinematic" onclick="selectVideoMood('Cinematic Dramatic')">
                                <div class="pacing-title">Cinematic Dramatic</div>
                                <div class="pacing-sub">Story arc progression, wide-to-detail reveals, atmospheric pacing.</div>
                            </div>
                            <div class="pacing-card" id="mood-viral" onclick="selectVideoMood('Fast-Paced Viral Hook')">
                                <div class="pacing-title">Fast-Paced Viral Hook</div>
                                <div class="pacing-sub">Rapid retention hooks, sub-2s cuts, high curiosity gap.</div>
                            </div>
                            <div class="pacing-card" id="mood-custom" onclick="selectVideoMood('Custom')">
                                <div class="pacing-title">Custom Creative Mood</div>
                                <div class="pacing-sub">Type your own directorial vibe or vision prompt below.</div>
                            </div>
                        </div>
                        <div id="custom-mood-input-wrap" style="display: none; margin-top: 8px;">
                            <input type="text" id="input-modal-custom-mood" class="input-control" placeholder="e.g. Cyberpunk night alley graffiti with raw spray paint sounds..." style="width: 100%; font-size: 11px;">
                        </div>
                        <div style="margin-top: 10px;">
                            <div style="font-size: 11px; color: #7dd3fc; font-weight: 600; margin-bottom: 4px;">Creative Niche, Subtitles &amp; Brand Logo Prompt (Optional — works for silent B-roll &amp; any niche):</div>
                            <textarea id="input-modal-niche-prompt" rows="2" class="input-control" placeholder="e.g. These are clips of our specialty coffee roast popup — write punchy captions about craftsmanship &amp; morning ritual, add an Iron Roast logo" style="width: 100%; font-size: 11px; resize: vertical;"></textarea>
                        </div>
                    </div>

                    <!-- 2. Final Video Duration -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">
                            <span>2. Target Video Duration</span>
                            <span id="modal-duration-display" style="font-family: ui-monospace, monospace; color: #fff;">30.0s</span>
                        </div>
                        <div class="ai-setting-desc">Set the target length for your exported YouTube Shorts or Instagram Reel. The AI Director paces cuts to fit this exact duration.</div>
                        <div style="display: flex; gap: 8px; align-items: center; margin-top: 4px; flex-wrap: wrap;">
                            <button type="button" class="btn btn-secondary btn-sm modal-dur-btn" id="modal-dur-15" onclick="setModalDuration(15)">15s (Shorts Fast)</button>
                            <button type="button" class="btn btn-secondary btn-sm modal-dur-btn active" id="modal-dur-30" onclick="setModalDuration(30)">30s (Default Reel)</button>
                            <button type="button" class="btn btn-secondary btn-sm modal-dur-btn" id="modal-dur-60" onclick="setModalDuration(60)">60s (Deep Story)</button>
                            <div style="display: flex; align-items: center; gap: 6px; margin-left: auto;">
                                <span style="font-size: 11px; color: #71717a;">Custom (s):</span>
                                <input type="number" id="input-modal-custom-dur" min="5" max="180" step="1" value="30" oninput="setModalDuration(this.value)" style="width: 65px; padding: 4px 6px; text-align: center; font-size: 12px; background: #070709; border: 1px solid #27272a; color: #fff; border-radius: 4px;">
                            </div>
                        </div>
                    </div>

                    <!-- 3. Pacing & Energy Mode -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">3. Pacing Arc & Cut Speed</div>
                        <div class="ai-setting-desc">Determines how quickly the AI director cuts between camera angles and actions.</div>
                        <div class="pacing-grid">
                            <div class="pacing-card active" id="pacing-hyper_viral" onclick="setPacingMode('hyper_viral')">
                                <div class="pacing-title">Hyper-Viral</div>
                                <div class="pacing-sub">1.5s - 2.5s rapid cuts. High kinetic energy and instant hook.</div>
                            </div>
                            <div class="pacing-card" id="pacing-balanced" onclick="setPacingMode('balanced')">
                                <div class="pacing-title">Balanced Reel</div>
                                <div class="pacing-sub">3.0s - 4.5s cuts. Ideal for mural storytelling and progression.</div>
                            </div>
                            <div class="pacing-card" id="pacing-cinematic" onclick="setPacingMode('cinematic')">
                                <div class="pacing-title">Cinematic</div>
                                <div class="pacing-sub">5.0s - 8.0s cuts. Extended aesthetic appreciation & slow pan.</div>
                            </div>
                        </div>
                    </div>

                    <!-- 4. Soundtrack & Audio Choice -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">4. Soundtrack & Audio Choice</div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Soundtrack Option:</div>
                                <select id="select-modal-music" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="auto_match" selected>Auto-Match to Mood (AI Selected)</option>
                                    <option value="none">No Music (Original Audio Only)</option>
                                    <option value="wallpaper.mp3">Wallpaper (Documentary Storytelling)</option>
                                    <option value="groove_grove.mp3">Groove Grove (Soulful Rhodes & Bass)</option>
                                    <option value="lofi_chill_vibe.mp3">Lo-Fi Chill Vibe (Relaxed Aesthetic)</option>
                                    <option value="viral_hype_beat.mp3">Viral Hype Beat (Shorts Energy)</option>
                                    <option value="aggressive_phonk_2025.mp3">Aggressive Phonk (Dark / Drift)</option>
                                    <option value="cinematic_ambient.mp3">Cinematic Ambient (Epic Reveal)</option>
                                    <option value="funkorama.mp3">Funkorama (Upbeat & Vibrant)</option>
                                </select>
                            </div>
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Auto-Ducking Level:</div>
                                <select id="select-modal-ducking" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="-12">-12 dB (Subtle Background)</option>
                                    <option value="-18" selected>-18 dB (Standard Voice Priority)</option>
                                    <option value="-24">-24 dB (Heavy Ducking)</option>
                                </select>
                            </div>
                        </div>
                        <div style="margin-top: 8px; display: flex; flex-direction: column; gap: 6px;">
                            <label style="display: flex; align-items: center; gap: 6px; font-size: 11px; color: #7dd3fc; cursor: pointer;">
                                <input type="checkbox" id="chk-modal-separate-stems" checked>
                                <span>AI Stem Separation: Separate dialogue from old music &amp; mix our soundtrack cleanly</span>
                            </label>
                            <label style="display: flex; align-items: center; gap: 6px; font-size: 11px; color: #a7f3d0; cursor: pointer;">
                                <input type="checkbox" id="chk-modal-music-detect">
                                <span>Smart Audio Guard: Skip adding music if non-separated footage exceeds -10.5dB</span>
                            </label>
                        </div>
                    </div>

                    <!-- 5. Media Bin Auto-Fill -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">5. Footage Sourcing</div>
                        <div style="display: flex; flex-direction: column; gap: 8px;">
                            <label style="display: flex; align-items: flex-start; gap: 8px; font-size: 12px; color: #e4e4e7; cursor: pointer;">
                                <input type="checkbox" id="chk-modal-autofill" checked style="margin-top: 2px;">
                                <div>
                                    <b>Smart Fill from Media Bin:</b> If timeline clips are shorter than target duration, pull real user footage and photos to reach desired length.
                                </div>
                            </label>
                        </div>
                    </div>

                    <!-- 6. Auto-Captions -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">6. Dynamic Captions</div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Caption Mode:</div>
                                <select id="select-modal-caption-mode" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="speech_only" selected>Speech-Only (Captions when speech detected)</option>
                                    <option value="ai_narrative">AI Niche Captions (Prompt-Directed for B-Roll &amp; Niches)</option>
                                    <option value="none">No Captions</option>
                                </select>
                            </div>
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Viral Caption Style Preset:</div>
                                <select id="select-modal-captions" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="slumart" selected>Slum Art Official (Website Amber Gold + White)</option>
                                    <option value="hormozi">Hormozi Viral (Impact + Vivid Yellow Pop)</option>
                                    <option value="mrbeast">MrBeast Hype (Arial Black + Neon Yellow/Cyan)</option>
                                    <option value="tiktok">TikTok Clean (Montserrat + White &amp; Cyan)</option>
                                    <option value="cinematic">Cinematic Minimal (Futura + Emerald)</option>
                                </select>
                            </div>
                        </div>
                    </div>

                    <!-- 7. Brand Watermark -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">7. Brand Logo Watermark (Fade-In Overlay)</div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Logo Badge Style:</div>
                                <select id="select-modal-watermark" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="slum_art_website_pill.png" selected>Slum Art Website Official (Amber Glass Pill)</option>
                                    <option value="slum_art_website_logo.png">Slum Art Website Official (Clean White &amp; Gold)</option>
                                    <option value="slum_art_badge.png">Slum Art (Retina Neon Cyan Pill)</option>
                                    <option value="slum_art_gold.png">Slum Art Gold (Streetwear Gold)</option>
                                    <option value="slum_art_neon.png">Slum Art Cyber (Purple/Cyan)</option>
                                    <option value="none">-- No Watermark --</option>
                                </select>
                            </div>
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Badge Placement:</div>
                                <select id="select-modal-watermark-pos" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="top_right" selected>Top Right (44px)</option>
                                    <option value="top_left">Top Left</option>
                                    <option value="bottom_right">Bottom Right</option>
                                    <option value="bottom_left">Bottom Left</option>
                                </select>
                            </div>
                        </div>
                        <div style="margin-top: 8px;">
                            <label style="display: flex; align-items: center; gap: 6px; font-size: 11px; color: #e4e4e7; cursor: pointer;">
                                <input type="checkbox" id="chk-modal-watermark" checked>
                                <span>Overlay Slum Art Logo on final video (Smooth Fade-In enabled)</span>
                            </label>
                        </div>
                    </div>

                </div>
                <div class="ai-modal-footer" style="display: flex; justify-content: space-between; align-items: center;">
                    <button type="button" class="btn btn-secondary btn-sm" onclick="closeAiSettingsModal()">Cancel</button>
                    <div style="display: flex; gap: 8px;">
                        <button type="button" class="btn btn-secondary btn-sm" onclick="saveAiSettingsOnly()" style="border-color: #3f3f46;">Save Settings Only</button>
                        <button type="button" class="btn btn-cyan btn-sm" id="btn-modal-run-director" onclick="runAiDirectorFromModal()" style="background: #2563eb; color: #ffffff; font-weight: 700; border: 1px solid #3b82f6; border-radius: 6px; box-shadow: none; padding: 6px 18px;">
                            Run AI Director (CineCut 3B)
                        </button>
                    </div>
                </div>
            </div>
        </div>

        <!-- FLEET POSTING QUEUE MODAL -->
        <div id="modal-queue-posting" class="modal-overlay" onclick="if(event.target === this) closeQueueModal()">
            <div class="ai-modal-card" style="max-width: 580px;">
                <div class="ai-modal-header">
                    <div class="ai-modal-title">
                        <span style="color: #38bdf8;">[APK FLEET POSTING QUEUE]</span>
                        <span>Queue Video for Autonomous Posting</span>
                    </div>
                    <button type="button" class="ai-modal-close" onclick="closeQueueModal()" title="Close">&times;</button>
                </div>
                <div class="ai-modal-body" style="padding: 16px 20px; display: flex; flex-direction: column; gap: 14px; overflow-y: auto;">
                    
                    <div class="field">
                        <label style="font-weight: 700; font-size: 11px; color: #e4e4e7; margin-bottom: 4px; display: block;">Video File to Post</label>
                        <select id="queue-modal-video" class="input-control" style="width: 100%; font-size: 12px;" onchange="onQueueVideoSelectChange()"></select>
                        <div id="queue-custom-video-wrap" style="display: none; margin-top: 6px;">
                            <input type="text" id="queue-custom-video-input" class="input-control" placeholder="e.g. stitched_master_16s_viral.mp4" style="width: 100%; font-size: 11px;">
                        </div>
                    </div>

                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px;">
                        <div class="field">
                            <label style="font-weight: 700; font-size: 11px; color: #e4e4e7; margin-bottom: 4px; display: block;">Target Platform</label>
                            <select id="queue-modal-platform" class="input-control" style="width: 100%; font-size: 12px;" onchange="updateQueueModalActions()">
                                <option value="whatsapp" selected>WhatsApp</option>
                                <option value="instagram">Instagram</option>
                                <option value="twitter">X / Twitter</option>
                                <option value="youtube">YouTube</option>
                                <option value="linkedin">LinkedIn</option>
                            </select>
                        </div>
                        <div class="field">
                            <label style="font-weight: 700; font-size: 11px; color: #e4e4e7; margin-bottom: 4px; display: block;">Action</label>
                            <select id="queue-modal-action" class="input-control" style="width: 100%; font-size: 12px;" onchange="onQueueModalActionChange()"></select>
                        </div>
                    </div>

                    <div class="field">
                        <label style="font-weight: 700; font-size: 11px; color: #e4e4e7; margin-bottom: 4px; display: block;">Target Hardware Device</label>
                        <select id="queue-modal-device" class="input-control" style="width: 100%; font-size: 12px;">
                            <option value="all">Broadcast to All Connected Devices</option>
                        </select>
                    </div>

                    <div class="field" id="queue-recipient-wrap" style="display: none;">
                        <label id="queue-recipient-lbl" style="font-weight: 700; font-size: 11px; color: #e4e4e7; margin-bottom: 4px; display: block;">Recipient</label>
                        <input type="text" id="queue-modal-recipient" class="input-control" placeholder="e.g. +919100401241" style="width: 100%; font-size: 12px;">
                    </div>

                    <div class="field">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                            <label style="font-weight: 700; font-size: 11px; color: #e4e4e7; display: block;">Post Caption / Message</label>
                            <button type="button" class="btn btn-secondary btn-sm" onclick="copyCaptionToQueueModal()" style="font-size: 10px; padding: 2px 6px;">Copy from Editor AI Caption</button>
                        </div>
                        <textarea id="queue-modal-caption" class="input-control" style="width: 100%; height: 70px; font-size: 11px; resize: vertical;" placeholder="Video caption or direct message text... Use {name} for personalization."></textarea>
                    </div>

                    <div class="field">
                        <label style="font-weight: 700; font-size: 11px; color: #e4e4e7; margin-bottom: 4px; display: block;">Hashtags</label>
                        <input type="text" id="queue-modal-hashtags" class="input-control" value="#streetart #slumart #viral" style="width: 100%; font-size: 12px;">
                    </div>

                </div>
                <div class="ai-modal-footer" style="display: flex; justify-content: space-between; align-items: center; padding: 12px 20px; border-top: 1px solid #1e1e24; background: #090a0e;">
                    <button type="button" class="btn btn-secondary btn-sm" onclick="closeQueueModal()">Cancel</button>
                    <button type="button" class="btn btn-cyan btn-sm" onclick="submitAddToQueue()" style="background: #2563eb; color: #ffffff; font-weight: 700; border: 1px solid #3b82f6; border-radius: 6px; padding: 7px 18px;">
                        Add Video to Posting Queue
                    </button>
                </div>
            </div>
        </div>

        <!-- TRANSITION PICKER MODAL -->
        <div id="modal-transition-picker" class="modal-overlay" onclick="if(event.target === this) closeTransitionModal()">
            <div class="ai-modal-card" style="max-width: 650px;">
                <div class="ai-modal-header">
                    <div class="ai-modal-title">
                        <span style="color: #c084fc;">[TRANSITIONS & SFX]</span>
                        <span id="trans-modal-cut-title">Cut Transition Settings</span>
                    </div>
                    <button type="button" class="ai-modal-close" onclick="closeTransitionModal()" title="Close">&times;</button>
                </div>
                <div class="ai-modal-body" style="gap: 14px; padding: 16px 20px;">
                    <div>
                        <div style="font-size: 11px; font-weight: 700; color: #e4e4e7; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.5px;">Select Transition Style:</div>
                        <div class="trans-grid" id="trans-modal-grid">
                            <div class="trans-card selected" data-trans-type="cut" onclick="selectTransitionTypeInModal('cut')">
                                <div class="trans-card-title">Straight Cut</div>
                                <div class="trans-card-desc">Hard instant cut between clips (0.0s).</div>
                            </div>
                            <div class="trans-card" data-trans-type="fade" onclick="selectTransitionTypeInModal('fade')">
                                <div class="trans-card-title">Cross Dissolve</div>
                                <div class="trans-card-desc">Classic smooth cinematic crossfade blend.</div>
                            </div>
                            <div class="trans-card" data-trans-type="slideleft" onclick="selectTransitionTypeInModal('slideleft')">
                                <div class="trans-card-title">Whip Pan Left</div>
                                <div class="trans-card-desc">High kinetic horizontal sweep to the left.</div>
                            </div>
                            <div class="trans-card" data-trans-type="slideright" onclick="selectTransitionTypeInModal('slideright')">
                                <div class="trans-card-title">Whip Pan Right</div>
                                <div class="trans-card-desc">High kinetic horizontal sweep to the right.</div>
                            </div>
                            <div class="trans-card" data-trans-type="zoomin" onclick="selectTransitionTypeInModal('zoomin')">
                                <div class="trans-card-title">Zoom Push In</div>
                                <div class="trans-card-desc">Aggressive focal push zoom into next scene.</div>
                            </div>
                            <div class="trans-card" data-trans-type="fadewhite" onclick="selectTransitionTypeInModal('fadewhite')">
                                <div class="trans-card-title">Flash White</div>
                                <div class="trans-card-desc">Camera flash / overexposure impact pop.</div>
                            </div>
                            <div class="trans-card" data-trans-type="fadeblack" onclick="selectTransitionTypeInModal('fadeblack')">
                                <div class="trans-card-title">Dip to Black</div>
                                <div class="trans-card-desc">Dramatic chapter reset & cinematic pause.</div>
                            </div>
                            <div class="trans-card" data-trans-type="wipeleft" onclick="selectTransitionTypeInModal('wipeleft')">
                                <div class="trans-card-title">Wipe Left</div>
                                <div class="trans-card-desc">Clean directional wipe from right to left.</div>
                            </div>
                            <div class="trans-card" data-trans-type="wiperight" onclick="selectTransitionTypeInModal('wiperight')">
                                <div class="trans-card-title">Wipe Right</div>
                                <div class="trans-card-desc">Clean directional wipe from left to right.</div>
                            </div>
                            <div class="trans-card" data-trans-type="smoothleft" onclick="selectTransitionTypeInModal('smoothleft')">
                                <div class="trans-card-title">Smooth Pan</div>
                                <div class="trans-card-desc">Soft continuous camera motion slide.</div>
                            </div>
                            <div class="trans-card" data-trans-type="circlecrop" onclick="selectTransitionTypeInModal('circlecrop')">
                                <div class="trans-card-title">Circle Iris</div>
                                <div class="trans-card-desc">Retro circular spotlight reveal iris.</div>
                            </div>
                            <div class="trans-card" data-trans-type="pixelize" onclick="selectTransitionTypeInModal('pixelize')">
                                <div class="trans-card-title">Glitch Pixelize</div>
                                <div class="trans-card-desc">Urban digital glitch and pixel dissolution.</div>
                            </div>
                        </div>
                    </div>

                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 14px; background: #0c0d11; padding: 12px; border-radius: 8px; border: 1px solid #1f2028;">
                        <div>
                            <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
                                <label style="font-size: 11px; font-weight: 600; color: #d4d4d8;">Transition Duration:</label>
                                <span id="trans-modal-dur-lbl" style="font-size: 11px; color: #c084fc; font-family: ui-monospace, monospace; font-weight: 700;">0.40s</span>
                            </div>
                            <input type="range" id="trans-modal-dur-slider" min="0.15" max="1.0" step="0.05" value="0.4" style="width: 100%; cursor: pointer;" oninput="document.getElementById('trans-modal-dur-lbl').innerText = parseFloat(this.value).toFixed(2) + 's';">
                            <div style="display: flex; justify-content: space-between; font-size: 9px; color: #71717a; margin-top: 2px;">
                                <span>Fast (0.15s)</span>
                                <span>Standard (0.40s)</span>
                                <span>Slow (1.00s)</span>
                            </div>
                        </div>

                        <div>
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                <label style="font-size: 11px; font-weight: 600; color: #d4d4d8;">Paired Sound Effect (SFX):</label>
                                <button type="button" class="btn btn-secondary btn-sm" style="padding: 1px 6px; font-size: 9px;" onclick="testModalSfx()">Test Audio</button>
                            </div>
                            <select id="trans-modal-sfx-select" class="form-select" style="width: 100%; background: #181920; border: 1px solid #27272a; color: #fff; padding: 6px 8px; border-radius: 6px; font-size: 11px;">
                                <option value="none">-- No SFX (Silent Transition) --</option>
                                <option value="whoosh_fast" selected>Fast Transition Whoosh (0.35s)</option>
                                <option value="whip_pan_swish">Whip Pan Swish (0.20s)</option>
                                <option value="sub_boom_impact">Sub Boom Impact (1.20s)</option>
                                <option value="vinyl_scratch_stop">Vinyl Scratch Stop (0.42s)</option>
                                <option value="tape_rewind">Cassette Tape Rewind (0.50s)</option>
                                <option value="camera_shutter_snap">Camera Shutter & Flash (0.18s)</option>
                                <option value="bass_drop_thud">Bass Drop Thud (0.75s)</option>
                                <option value="bubble_word_pop">Bubble Word Pop (0.08s)</option>
                            </select>
                            <div style="font-size: 9.5px; color: #71717a; margin-top: 4px;">Automatically mixes audio whoosh/swish on cut boundary.</div>
                        </div>
                    </div>
                </div>

                <div class="ai-modal-footer" style="display: flex; justify-content: space-between; align-items: center; padding: 14px 20px; border-top: 1px solid #1e1e24; background: #090a0e;">
                    <div>
                        <button type="button" class="btn btn-secondary btn-sm" onclick="removeTransitionFromModal()" style="color: #f87171;" title="Revert this cut to a standard hard cut">Remove Transition (Cut)</button>
                    </div>
                    <div style="display: flex; gap: 8px;">
                        <button type="button" class="btn btn-secondary btn-sm" onclick="closeTransitionModal()">Cancel</button>
                        <button type="button" class="btn btn-secondary btn-sm" onclick="saveTransitionFromModal(true)" style="border-color: #a855f7; color: #e9d5ff;" title="Apply this transition style and SFX across every cut in timeline">Apply to All Cuts</button>
                        <button type="button" class="btn btn-primary btn-sm" onclick="saveTransitionFromModal(false)" style="background: #9333ea; border-color: #a855f7;">Apply to This Cut</button>
                    </div>
                </div>
            </div>
        </div>
    </body>
    </html>
    """
