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
import time
import uuid
import json
import shutil
import re
import asyncio
import logging
import subprocess
from typing import Dict, Any, Optional, List
import urllib.request
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from PIL import Image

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
from viral_scout import StealthChromeScout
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
llm_director = LLMDirector()
MEDIA_DIR = os.path.abspath("output")
TEMP_DIR = os.path.abspath("temp")
STYLES_DIR = os.path.abspath("styles")
MUSIC_DIR = os.path.abspath("assets/music")
SOUNDS_DIR = os.path.abspath("assets/sounds")
WATERMARK_DIR = os.path.abspath("assets/watermarks")
THUMBS_DIR = os.path.abspath("temp/thumbs")
DIST_DIR = os.path.abspath("dist")
DATA_DIR = os.path.abspath("data")
APK_PATH = os.path.abspath("dist/SlumArtFleetAgent.apk")

os.makedirs(MEDIA_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(STYLES_DIR, exist_ok=True)
os.makedirs(MUSIC_DIR, exist_ok=True)
os.makedirs(SOUNDS_DIR, exist_ok=True)
os.makedirs(WATERMARK_DIR, exist_ok=True)
os.makedirs(THUMBS_DIR, exist_ok=True)
os.makedirs(DIST_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)

def get_or_create_thumbnail(file_path: str, filename: str) -> Optional[str]:
    thumb_name = filename + ".jpg"
    thumb_path = os.path.join(THUMBS_DIR, thumb_name)
    if not os.path.exists(thumb_path) and os.path.exists(file_path):
        try:
            cmd = ["ffmpeg", "-y", "-ss", "00:00:01", "-i", file_path, "-vframes", "1", "-vf", "scale=480:-1", thumb_path]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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

    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=width,height,duration",
        "-of", "json", path
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        data = json.loads(res.stdout)
        dur = float(data.get("format", {}).get("duration", 0) or 0)
        streams = data.get("streams", [{}])
        w = 1080
        h = 1920
        for s in streams:
            if "width" in s and "height" in s:
                w = int(s["width"])
                h = int(s["height"])
                break
        info = {"duration": round(dur, 2), "width": w, "height": h, "media_type": "video"}
        VIDEO_INFO_CACHE[path] = {"mtime": mtime, "info": info}
        return info
    except Exception:
        return {"duration": 0.0, "width": 1080, "height": 1920, "media_type": "video"}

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
                if (ext in ALL_MEDIA_EXT and 
                    not f.startswith("norm_") and 
                    not f.startswith("temp_") and 
                    not f.startswith("trim_") and 
                    not f.startswith("conv_") and 
                    not f.startswith("thumb_") and 
                    not f.startswith("action_thumb_") and 
                    not f.startswith("stitched_") and 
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
                        elif directory == MEDIA_DIR or f.endswith("_viral.mp4"):
                            folder = "Exported Renders"
                        elif f.startswith("yt_"):
                            folder = "YouTube & Web"
                        elif info["media_type"] == "image":
                            folder = "Photos"
                        else:
                            folder = "Footage"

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
                            "folder": folder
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

    cmd_dl = [
        "yt-dlp",
        "-f", "ba*+bv*/b",
        "--download-sections", f"*{int(start_t)}-{int(end_t)}",
        query,
        "-o", f"{raw_prefix}.%(ext)s",
        "--force-overwrites",
        "--no-playlist"
    ]
    proc = await asyncio.to_thread(subprocess.run, cmd_dl, capture_output=True, text=True)

    downloaded_file = None
    for f in os.listdir(TEMP_DIR):
        if f.startswith(f"yt_raw_{ts_id}."):
            downloaded_file = os.path.join(TEMP_DIR, f)
            break

    if not downloaded_file or not os.path.exists(downloaded_file):
        raise HTTPException(status_code=500, detail=f"YouTube download failed: {proc.stderr[:200]}")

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

@app.post("/api/editor/ai-auto-edit")
async def ai_auto_edit_endpoint(req: AiAutoEditRequest):
    # Collect available media from media bins
    available_files = []
    if req.include_bin_media:
        seen = set()
        for directory in [TEMP_DIR, MEDIA_DIR]:
            if os.path.exists(directory):
                for f in sorted(os.listdir(directory)):
                    ext = os.path.splitext(f)[1].lower()
                    if (ext in ALL_MEDIA_EXT and 
                        not f.startswith("norm_") and 
                        not f.startswith("temp_") and 
                        not f.startswith("conv_") and 
                        not f.startswith("thumb_") and 
                        not f.startswith("action_thumb_") and 
                        not f.startswith("stitched_") and 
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
        available_files
    )

    edited_clips = plan.get("edited_clips", req.timeline_clips)
    total_dur = plan.get("total_duration", sum(c["duration"] for c in edited_clips))
    chosen_music = req.music_track or plan.get("music_track", "viral_hype_beat.mp3")

    return {
        "status": "success",
        "edited_clips": edited_clips,
        "total_duration": total_dur,
        "music_track": chosen_music,
        "music_duration": total_dur,
        "blur_in_duration": 0.45,
        "caption_lines": plan.get("caption_lines", []),
        "hook_text": plan.get("hook_text", "Watch this street art transformation."),
        "reasoning": plan.get("reasoning", f"Paced to {total_dur:.0f}s with curiosity hook and dynamic motion."),
        "retention_score": plan.get("retention_score", 96),
        "caption": plan.get("caption", "Watch this street art piece transform!"),
        "hashtags": plan.get("hashtags", ["#streetart", "#slumart", "#viral", "#timelapse"])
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
            shutil.copyfileobj(f.file, buffer)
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

@app.post("/api/editor/transcribe-captions")
async def transcribe_captions_endpoint(req: TranscribeCaptionsRequest):
    target_fn = req.filename
    if not target_fn and req.timeline_clips and len(req.timeline_clips) > 0:
        for c in req.timeline_clips:
            fn = c.get("filename", "")
            ext = os.path.splitext(fn)[1].lower()
            if ext in VIDEO_EXTENSIONS:
                target_fn = fn
                break
        if not target_fn:
            target_fn = req.timeline_clips[0].get("filename")

    if not target_fn:
        target_fn = "sample_test.mp4"

    p = os.path.join(TEMP_DIR, target_fn)
    if not os.path.exists(p):
        p = os.path.join(MEDIA_DIR, target_fn)
    if not os.path.exists(p):
        raise HTTPException(status_code=404, detail=f"Video file not found: {target_fn}")

    # 1. OpenCV Smart Video Analysis (Detect Top vs Bottom based on video action)
    placement = SubtitleGenerator.detect_video_caption_placement(p)
    reason = "Dense visual action/details in lower area. Recommended: TOP." if placement == "top" else "Upper region has visual focus. Recommended: BOTTOM."

    # 2. Faster-Whisper Local Transcription
    words = []
    full_text = ""
    try:
        transcriber = AudioTranscriber(model_size="base")
        data = await asyncio.to_thread(transcriber.transcribe_with_words, p)
        full_text = data.get("full_text", "")
        for w in data.get("words", []):
            words.append({
                "word": str(w.get("word", "")),
                "start": float(w.get("start", 0.0)),
                "end": float(w.get("end", 0.0)),
                "probability": float(w.get("probability", 1.0))
            })
    except Exception as e:
        logger.warning(f"Whisper transcription failed: {e}")

    # 3. Format punchy short-form viral segments (2-4 words per card)
    segments = []
    if words and len(words) > 0:
        chunk = []
        line_id = 0
        max_words = 3
        max_gap = 0.45
        for w in words:
            wt = w["word"].strip()
            if not wt:
                continue
            ws = w["start"]
            we = w["end"]
            if chunk:
                if (ws - chunk[-1]["end"] > max_gap) or (len(chunk) >= max_words):
                    segments.append({
                        "id": line_id,
                        "start": round(chunk[0]["start"], 2),
                        "end": round(chunk[-1]["end"], 2),
                        "text": " ".join([c["word"] for c in chunk]).upper()
                    })
                    line_id += 1
                    chunk = []
            chunk.append({"word": wt, "start": ws, "end": we})
        if chunk:
            segments.append({
                "id": line_id,
                "start": round(chunk[0]["start"], 2),
                "end": round(chunk[-1]["end"], 2),
                "text": " ".join([c["word"] for c in chunk]).upper()
            })
    else:
        # Footage is silent or music-only: generate dynamic viral visual beat cards
        vid_dur = 6.0
        try:
            cap = cv2.VideoCapture(p)
            if cap.isOpened():
                fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
                fc = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
                if fc > 0:
                    vid_dur = fc / fps
            cap.release()
        except Exception:
            pass
        segments = await asyncio.to_thread(llm_director.generate_visual_beat_captions, vid_dur, "street art transformation")
        full_text = " ".join([s["text"] for s in segments])

    # 4. Local AI Director Insights (MLX Llama-3.2-3B)
    ai_insights = {}
    try:
        ai_insights = await asyncio.to_thread(llm_director.analyze_transcript, segments, full_text)
    except Exception as e:
        logger.warning(f"AI Director call failed: {e}")
        ai_insights = {
            "hook_text": segments[0]["text"] if segments else "Watch this street art transformation come alive.",
            "hook_reasoning": "Curiosity gap detected with early visual pacing.",
            "retention_score": 92,
            "caption": "Watch this mural transform! Street art is taking over.",
            "hashtags": ["#streetart", "#slumart", "#viral"]
        }

    return {
        "status": "success",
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

@app.post("/api/editor/detect-target")
async def detect_target_endpoint(req: DetectTargetRequest):
    fname = req.filename.strip()
    p = os.path.join(TEMP_DIR, fname)
    if not os.path.exists(p):
        p = os.path.join(MEDIA_DIR, fname)
    if not os.path.exists(p):
        return {"status": "not_found", "target_x": 0.5, "target_x_pct": 50.0}

    from video_editor.reframer import detect_subject_target_x
    target_x = await asyncio.to_thread(detect_subject_target_x, p)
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
    detect_existing_music: bool = True
    enable_watermark: bool = False
    watermark_position: Optional[str] = "top_right"
    watermark_width: Optional[int] = 280
    watermark_motion: Optional[str] = "ai_adaptive"
    caption_mode: Optional[str] = "speech_only"
    sfx_cues: Optional[List[Dict[str, Any]]] = None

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
        p = os.path.join(TEMP_DIR, fname)
        if not os.path.exists(p):
            p = os.path.join(MEDIA_DIR, fname)
        if not os.path.exists(p):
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
    for item in clips_to_process:
        clip_configs.append({
            "reframe_mode": getattr(item, "reframe_mode", "smart_auto") or "smart_auto",
            "zoom_level": getattr(item, "zoom_level", 1.0) or 1.0
        })

    is_multiclip = len(processed_clip_paths) > 1
    composer = MultiClipComposer(temp_dir=TEMP_DIR)
    if is_multiclip:
        stitched_name = f"stitched_{int(time.time())}.mp4"
        stitched_path = os.path.join(TEMP_DIR, stitched_name)
        logger.info(f"Stitching {len(processed_clip_paths)} timeline clips into {stitched_name} with target reframing...")
        video_to_process = await asyncio.to_thread(composer.stitch_clips, processed_clip_paths, stitched_path, clip_configs)
    else:
        # single clip: apply reframe normalization directly
        single_norm = os.path.join(TEMP_DIR, f"norm_single_{int(time.time())}.mp4")
        cfg = clip_configs[0] if clip_configs else {}
        video_to_process = await asyncio.to_thread(
            composer.normalize_clip,
            processed_clip_paths[0],
            single_norm,
            cfg.get("reframe_mode", "smart_auto"),
            cfg.get("zoom_level", 1.0)
        )

    music_path = os.path.join(MUSIC_DIR, req.music_track) if req.music_track and req.music_track != "none" else None
    watermark_path = os.path.join(WATERMARK_DIR, req.watermark) if req.watermark and req.watermark != "none" else None

    try:
        from main import load_config
        config = load_config()
        editor = VideoEditorPipeline(config, style_name=req.style_name)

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
            watermark_motion=req.watermark_motion or "ai_adaptive",
            sfx_cues=req.sfx_cues
        )

        output_name = os.path.basename(result["video_path"])
        return {
            "status": "success",
            "output_video": output_name,
            "video_url": f"/media/{output_name}",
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

# ==========================================
# STEALTH CHROME SCOUT ENDPOINTS
# ==========================================

@app.get("/api/scout/auth-status")
async def get_scout_auth_status():
    def _check():
        scout = StealthChromeScout(headless=True)
        return scout.check_login_status()
    return await asyncio.to_thread(_check)

@app.post("/api/scout/open-login-window")
async def open_login_window():
    def _launch():
        scout = StealthChromeScout(headless=False)
        return scout.open_browser_for_login()

    return await asyncio.to_thread(_launch)

@app.post("/api/scout/run")
async def scout_trends(query: Optional[str] = "#streetart #shorts"):
    def _scout():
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
    custom_params: Optional[Dict[str, Any]] = None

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
                    status=msg.get("status", "IDLE")
                )
                await websocket.send_json({"type": "heartbeat_ack", "timestamp": time.time()})

            elif msg_type == "contacts_sync":
                contacts = msg.get("contacts", [])
                save_fleet_contacts(device_id, contacts)
                if device_conn:
                    device_conn.contacts = contacts
                await websocket.send_json({"type": "contacts_ack", "count": len(contacts)})

            elif msg_type == "task_update":
                task_id = msg.get("task_id")
                progress = msg.get("progress")
                status = msg.get("status")
                logger.info(f"[{device_id}] Task {task_id}: {status} ({progress})")
                registry.update_heartbeat(device_id, status=status)

            elif msg_type == "task_complete":
                task_id = msg.get("task_id")
                success = msg.get("success", False)
                message = msg.get("message", "")
                logger.info(f"[{device_id}] Task {task_id} done: {'SUCCESS' if success else 'FAILED'} - {message}")
                registry.update_heartbeat(device_id, status="IDLE")

    except WebSocketDisconnect:
        logger.warning(f"Device disconnected: {device_id}")
    except Exception as e:
        logger.error(f"Error handling device {device_id}: {e}")
    finally:
        await registry.unregister(device_id)

@app.get("/api/devices")
async def get_online_devices():
    devices = registry.list_all_devices()
    return {"total_online": len(devices), "devices": devices}

@app.get("/api/fleet/contacts")
async def get_fleet_contacts():
    return load_fleet_contacts()

@app.post("/api/fleet/contacts/request-sync")
async def request_contacts_sync(limit: int = 20):
    await registry.broadcast_task({"type": "request_contacts", "limit": limit})
    return {"status": "requested", "message": f"Requested first {limit} contacts from all online devices"}

@app.get("/api/media-files")
async def list_media_files():
    if not os.path.exists(MEDIA_DIR):
        return {"files": []}
    files = [f for f in os.listdir(MEDIA_DIR) if f.lower().endswith((".mp4", ".mov", ".jpg", ".png"))]
    return {"files": files}

@app.get("/media/{file_name}")
async def serve_media(file_name: str):
    file_path = os.path.join(MEDIA_DIR, file_name)
    if not os.path.exists(file_path):
        file_path = os.path.join(TEMP_DIR, file_name)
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

@app.get("/media/thumb/{file_name}")
async def serve_thumbnail(file_name: str):
    file_path = os.path.join(THUMBS_DIR, file_name)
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

@app.post("/api/dispatch")
async def dispatch_task(req: MultiPlatformDispatchRequest):
    task_id = f"task_{uuid.uuid4().hex[:8]}"
    payload = {
        "type": "execute_task",
        "task_id": task_id,
        "platform": req.platform,
        "action": req.action,
        "text": req.text,
        "hashtags": req.hashtags or [],
        "media_url": f"/media/{req.media_file}" if req.media_file else None,
        "recipient": req.recipient,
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
# ENTERPRISE iMOVIE-GRADE DASHBOARD (ZERO EMOJIS)
# ==========================================

@app.get("/", response_class=HTMLResponse)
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
            .track-lane { flex: 1; position: relative; background: #070709; overflow: hidden; display: flex; align-items: center; padding: 4px 0; }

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
                transition: border-color 0.15s; 
                border: 1px solid #2563eb; 
                background: linear-gradient(180deg, rgba(37,99,235,0.22) 0%, rgba(15,23,42,0.92) 100%); 
                user-select: none; 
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
                                Auto-Generate Captions with AI (Whisper)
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
                                        <img id="watermark-preview-img" src="/watermarks/slum_art_badge.png" alt="Badge Preview" style="max-width: 100%; max-height: 100%; object-fit: contain; opacity: 0.2;">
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
                                        <option value="ai_adaptive" selected>AI Auto-Adaptive (Drift & Cut-Aware Corner Hop)</option>
                                        <option value="static">Static (Continuous Fixed Corner)</option>
                                        <option value="drift">Subtle Motion (Organic Cinematic Drift)</option>
                                        <option value="interval_hop">Moving Every Few Frames (Periodic 5s Corner Hop)</option>
                                        <option value="pulse_reveal">Periodic Reveal (Subtle Fade In & Out)</option>
                                    </select>
                                    <div id="watermark-motion-hint" style="font-size: 10px; color: #71717a; margin-top: 4px; line-height: 1.35;">
                                        AI dynamically shifts corner position and drifts across shots to avoid covering faces or captions.
                                    </div>
                                </div>

                            </div>
                        </div>

                        <!-- Audio Detection Config -->
                        <div class="settings-card">
                            <div class="settings-card-header">
                                <div>
                                    <div style="display: flex; align-items: center; gap: 6px;">
                                        <span class="settings-card-title">Smart Audio Detection</span>
                                        <span class="badge-pill badge-green">AI Guard</span>
                                    </div>
                                    <div class="settings-card-desc">Automatically inspects footage via FFmpeg volumedetect (&gt; -28dB). If live audio/soundtrack exists, prevents clashing background music.</div>
                                </div>
                                <label class="toggle-switch" title="Toggle Smart Audio Detection">
                                    <input type="checkbox" id="chk-auto-music-detect" checked>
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
                                <img id="player-watermark-img" src="/watermarks/slum_art_badge.png" alt="Watermark overlay" style="width: 78px; height: auto; opacity: 0.92; filter: drop-shadow(0 2px 6px rgba(0,0,0,0.7)); display: block;">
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
                            <span>LOCAL AI HOOK (LLAMA-3.2-3B)</span>
                            <span class="ai-score" id="diag-score">RETENTION: -- / 100</span>
                        </div>
                        <div id="diag-hook" style="font-weight: 600; color: var(--text); margin-bottom: 6px;">"No video analyzed yet"</div>
                        <div style="font-size: 11px; color: var(--text-muted); border-top: 1px solid var(--border); padding-top: 6px;">
                            <span>Reasoning: </span><span id="diag-reason" style="color: #a1a1aa;">Add footage to timeline to generate AI hook and retention analysis.</span>
                        </div>
                        <button class="btn btn-secondary btn-sm" id="btn-run-director" onclick="runAiDirector()" style="width: 100%; margin-top: 8px;">Run Local AI Director (Llama-3.2-3B)</button>
                    </div>

                    <div class="field">
                        <label>Synthesized Caption & Viral Hashtags</label>
                        <textarea id="diag-caption" readonly style="color: var(--text-muted);" placeholder="Captions and viral hashtags will generate after AI analysis..."></textarea>
                    </div>

                    <button class="btn btn-secondary" onclick="transferToFleet()">
                        Transfer Output to Device Farm Fleet ->
                    </button>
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
                        <div class="track-lane" id="lane-v1"></div>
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

                <div class="field" id="wrap-media">
                    <label>Attached Asset (Downloaded to Phone)</label>
                    <select id="fleet-media"></select>
                </div>

                <div class="field">
                    <label id="lbl-text">Caption / Message</label>
                    <textarea id="fleet-text" placeholder="Message content..."></textarea>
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const validFiles = rawMediaFiles.filter(f => !f.name.startsWith('stitched_'));
                    validFiles.slice(0, 4).forEach(found => {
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
                            zoom_level: 1.0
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
                        <div class="clip-card" draggable="true" ondragstart="onClipCardDragStart(event, '${f.name}')" onclick="previewMediaInPlayer('${f.url}', '${f.media_type}', '${f.name}')">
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

                btn.innerText = 'Transcribing with Faster-Whisper...';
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
                    const d = await res.json();
                    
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
                            logTerm(`Local AI Director (Llama-3.2-3B): Hook "${d.ai_insights.hook_text}" | Score ${d.ai_insights.retention_score}/100`);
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
                btn.innerText = 'Analyzing with Llama-3.2-3B...';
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
                    const d = await res.json();
                    if (d.status === 'success') {
                        document.getElementById('diag-score').innerText = `RETENTION: ${d.retention_score || 92} / 100`;
                        document.getElementById('diag-hook').innerText = `"${d.hook_text}"`;
                        document.getElementById('diag-reason').innerText = d.hook_reasoning;
                        document.getElementById('diag-caption').value = `${d.caption} ${(d.hashtags || []).join(' ')}`;
                        logTerm(`AI Director (Llama-3.2-3B): Hook "${d.hook_text}" (Score: ${d.retention_score}/100)`);
                    }
                } catch(e) {
                    logTerm(`AI Director error: ${e.message}`);
                } finally {
                    btn.innerText = 'Run Local AI Director (Llama-3.2-3B)';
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
            function addClipToTimeline(filename, mediaType, duration) {
                const raw = rawMediaFiles.find(f => f.name === filename);
                const sourceDur = (raw && raw.duration) ? raw.duration : (mediaType === 'image' ? 30.0 : 10.0);
                duration = duration || (mediaType === 'image' ? 3.0 : Math.min(4.0, sourceDur));
                timelineClips.push({
                    filename,
                    media_type: mediaType,
                    source_duration: sourceDur,
                    duration: duration,
                    start_trim: 0.0,
                    end_trim: duration,
                    ken_burns: true,
                    speed: 1.0,
                    reframe_mode: 'smart_auto',
                    zoom_level: 1.0
                });
                hasUserModifiedTimeline = true;
                selectedClipIdx = timelineClips.length - 1;
                renderTimeline();
                updateClipInspector();
                if (timelineClips.length === 1) {
                    previewMediaInPlayer(`/media/${filename}`, mediaType, filename, 0.0, false);
                }
                logTerm(`Added '${filename}' to timeline.`);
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
                        body: JSON.stringify({ filename: c.filename })
                    });
                    const d = await res.json();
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
                        return `
                            <div class="tl-clip-block ${isImg ? 'is-image' : ''} ${isSel ? 'selected' : ''}" 
                                 id="tl-clip-${i}"
                                 data-idx="${i}"
                                 style="width: ${widthPx}px;"
                                 onclick="selectClip(${i})">
                                
                                <!-- Left Trim / Stretch Handle -->
                                <div class="tl-trim-handle handle-left" 
                                     title="Drag left/right to trim start" 
                                     onmousedown="startTrimClip(event, ${i}, 'left')">
                                    <div class="handle-bar"></div>
                                </div>

                                <div class="tl-clip-inner">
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

            // TIMELINE DRAG-TO-REORDER
            let draggedIndex = null;
            function onClipDragStart(e, idx) {
                draggedIndex = idx;
                e.dataTransfer.effectAllowed = 'move';
            }
            function onClipDragOver(e) {
                e.preventDefault();
                e.dataTransfer.dropEffect = 'move';
            }
            function onClipDrop(e, targetIdx) {
                e.preventDefault();
                if (draggedIndex === null || draggedIndex === targetIdx) return;
                const item = timelineClips.splice(draggedIndex, 1)[0];
                timelineClips.splice(targetIdx, 0, item);
                selectedClipIdx = targetIdx;
                renderTimeline();
                updateClipInspector();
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const d = await res.json();
                    loadedMusicTracks = d.tracks || [];

                    const countEl = document.getElementById('music-track-count');
                    if (countEl) countEl.innerText = loadedMusicTracks.length;
                    const localCountEl = document.getElementById('local-music-count');
                    if (localCountEl) localCountEl.innerText = loadedMusicTracks.length;

                    const sel = document.getElementById('select-music-track');
                    if (sel) {
                        sel.innerHTML = '<option value="none">-- No Background Music --</option>' + 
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
                    const d = await res.json();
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
                        const badge = document.getElementById('tl-music-dur-badge');
                        if (badge) {
                            badge.innerText = (w < 110) ? `${dur.toFixed(1)}s` : `${dur.toFixed(1)}s (Auto-Ducked)`;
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
                    const d = await res.json();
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
                    selMusic.innerHTML = '';
                    for (let i = 0; i < curMusicSel.options.length; i++) {
                        const opt = curMusicSel.options[i];
                        const newOpt = document.createElement('option');
                        newOpt.value = opt.value;
                        newOpt.text = opt.text;
                        selMusic.appendChild(newOpt);
                    }
                    if (curMusicSel.value) selMusic.value = curMusicSel.value;
                }

                const selCaps = document.getElementById('select-modal-captions');
                if (selCaps) selCaps.value = captionPreset || 'hormozi';

                const selCapPos = document.getElementById('select-modal-caption-pos');
                if (selCapPos) selCapPos.value = captionPosition || 'smart';

                const selCapMode = document.getElementById('select-modal-caption-mode');
                if (selCapMode) selCapMode.value = captionMode || 'speech_only';

                const chkMusicDetect = document.getElementById('chk-modal-music-detect');
                const chkMainMusicDetect = document.getElementById('chk-auto-music-detect');
                if (chkMusicDetect && chkMainMusicDetect) chkMusicDetect.checked = chkMainMusicDetect.checked;

                const selWm = document.getElementById('select-modal-watermark');
                const selWmMain = document.getElementById('select-watermark');
                if (selWm && selWmMain && selWmMain.value) selWm.value = selWmMain.value;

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
                    if (curMusicSel) {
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

            async function applySettingsAndRunAutoEdit() {
                saveAiSettingsOnly();
                await triggerAiAutoEdit();
            }

            // AI AUTO-EDIT ENGINE (AGENTIC VIDEO DIRECTOR)
            async function triggerAiAutoEdit() {
                if (timelineClips.length === 0) {
                    initStarterTimeline();
                }
                if (timelineClips.length === 0 && !aiIncludeBinMedia) {
                    return alert('Add clips to the timeline or enable Media Bin Auto-Fill before running AI Auto-Edit.');
                }

                const btn = document.getElementById('btn-ai-auto-edit');
                const origText = btn ? btn.innerHTML : 'AI Auto-Edit';
                if (btn) {
                    btn.innerHTML = `AI Director Cutting (${aiTargetDurationSec}s)...`;
                    btn.disabled = true;
                }
                logTerm(`Local AI Director (Llama-3.2-3B) auto-editing footage to hit ${aiTargetDurationSec}s target (${aiPacingMode} pacing)...`);

                try {
                    const musicSel = document.getElementById('select-music-track');
                    const chosenMusic = (musicSel && musicSel.value) ? musicSel.value : 'viral_hype_beat.mp3';

                    const res = await fetch('/api/editor/ai-auto-edit', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            timeline_clips: timelineClips,
                            target_duration: aiTargetDurationSec,
                            pacing_mode: aiPacingMode,
                            include_bin_media: aiIncludeBinMedia,
                            music_track: chosenMusic,
                            caption_preset: captionPreset || 'hormozi'
                        })
                    });
                    const d = await res.json();
                    if (res.ok && d.status === 'success') {
                        // VISIBLY UPDATE TIMELINE CLIPS IN REAL-TIME
                        timelineClips = d.edited_clips;
                        hasUserModifiedTimeline = true;
                        selectedClipIdx = 0;

                        // Sync Music Track A1
                        if (d.music_duration) musicDurationSec = d.music_duration;
                        if (d.music_track && musicSel) {
                            musicSel.value = d.music_track;
                            updateTimelineMusic();
                        }

                        // Sync Blur & Captions Track O1
                        if (d.blur_in_duration) blurDurationSec = d.blur_in_duration;
                        captionStartSec = 0.0;
                        captionEndSec = d.total_duration;

                        // Sync generated caption lines if provided
                        if (d.caption_lines && Array.isArray(d.caption_lines) && d.caption_lines.length > 0) {
                            captionLines = d.caption_lines;
                            renderCaptionLines();
                            updateOverlayText();
                        }

                        // Update AI Intelligence Sidebar
                        const diagScore = document.getElementById('diag-score');
                        if (diagScore) diagScore.innerText = `RETENTION: ${d.retention_score || 96} / 100`;
                        const diagHook = document.getElementById('diag-hook');
                        if (diagHook) diagHook.innerText = `"${d.hook_text}"`;
                        const diagReason = document.getElementById('diag-reason');
                        if (diagReason) diagReason.innerText = d.reasoning || 'Optimized pacing arc with hook visual cut.';
                        const diagCaption = document.getElementById('diag-caption');
                        if (diagCaption) diagCaption.value = `${d.hook_text}\n\n#streetart #viral #shorts`;

                        // Re-render timeline to show live visual adjustments on Track V1, A1, O1
                        renderTimeline();
                        updateClipInspector();
                        if (timelineClips.length > 0) {
                            const first = timelineClips[0];
                            previewMediaInPlayer(`/media/${first.filename}`, first.media_type, first.filename, 0.0, false);
                        }

                        logTerm(`AI Auto-Edit complete! Score: ${d.retention_score}/100. Paced into ${timelineClips.length} cuts (${d.total_duration.toFixed(1)}s total).`);
                    } else {
                        alert('AI Auto-Edit failed: ' + (d.detail || d.message || 'Unknown error'));
                    }
                } catch(e) {
                    alert('AI Auto-Edit error: ' + e.message);
                } finally {
                    if (btn) {
                        btn.innerHTML = `AI Auto-Edit Timeline (${aiTargetDurationSec}s)`;
                        btn.disabled = false;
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
                    const d = await res.json();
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
                    const d = await res.json();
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
                        
                        // Watermark is strictly DISABLED by default
                        selWm.value = 'none';
                        const chkWm = document.getElementById('chk-watermark');
                        if (chkWm) chkWm.checked = false;
                        const wrap = document.getElementById('watermark-controls-wrap');
                        if (wrap) wrap.style.display = 'none';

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
                const watermarkMotion = document.getElementById('select-watermark-motion') ? document.getElementById('select-watermark-motion').value : 'ai_adaptive';
                const detectMusic = document.getElementById('chk-auto-music-detect') ? document.getElementById('chk-auto-music-detect').checked : true;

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
                            enable_watermark: enableWatermark,
                            watermark_position: watermarkPos,
                            watermark_width: watermarkWidth,
                            watermark_motion: watermarkMotion,
                            caption_mode: captionMode,
                            sfx_cues: timelineSfxCues
                        })
                    });
                    const d = await res.json();
                    if (res.ok) {
                        latestRenderedVideo = d.output_video;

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
                    { id: 'whatsapp_status', label: 'Post Status Update (Video)', needsMedia: true, hasTags: false, recipient: false },
                    { id: 'whatsapp_message', label: 'Send Direct Message', needsMedia: false, hasTags: false, recipient: true, recipLabel: 'Phone with Country Code' }
                ],
                twitter: [
                    { id: 'tweet', label: 'Publish Tweet / Post', needsMedia: true, hasTags: true, recipient: false },
                    { id: 'send_dm', label: 'Direct Message', needsMedia: false, hasTags: false, recipient: true, recipLabel: 'Recipient Handle' }
                ],
                linkedin: [
                    { id: 'linkedin_post', label: 'Share Update', needsMedia: true, hasTags: true, recipient: false },
                    { id: 'post_short', label: 'Upload Short', needsMedia: true, hasTags: true, recipient: false }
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
                    const d = await res.json();
                    const sel = document.getElementById('fleet-harvested-contacts');
                    if (!sel) return;
                    sel.innerHTML = `
                        <option value="">-- Harvested Fleet Contacts DB (${d.total_contacts || 0} contacts online) --</option>
                        <option value="auto_contacts" style="color: #38bdf8; font-weight: bold;">Auto-Disperse: Each phone messages its own first 20 contacts</option>
                    `;
                    (d.contacts || []).forEach(c => {
                        const opt = document.createElement('option');
                        opt.value = c.phone;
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
                    return;
                }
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

            async function loadMediaFiles() {
                try {
                    const res = await fetch('/api/media-files');
                    const d = await res.json();
                    document.getElementById('fleet-media').innerHTML = '<option value="">-- No Attachment --</option>' + 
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
                
                let recipient = document.getElementById('fleet-recipient').value.trim();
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
                }

                logTerm(`Dispatching [${platform.toUpperCase()} -> ${action}] to ${target}...`);
                logTerm(`Device will trigger Heads-Up notification alert & execute screen touches.`);

                try {
                    const res = await fetch('/api/dispatch', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            target, platform, action, text, hashtags: tags, media_file: media, recipient
                        })
                    });
                    const d = await res.json();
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
                    const d = await res.json();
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
                            return `<tr>
                                <td><b>${dev.device_id}</b></td>
                                <td>${dev.model}</td>
                                <td>${dev.battery}%</td>
                                <td><span style="font-size:11px; font-weight:600; color:${dev.status==='IDLE'?'#10b981':'#eab308'}">${dev.status}</span></td>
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

            async function checkAuth() {
                try {
                    const res = await fetch('/api/scout/auth-status');
                    const d = await res.json();
                    document.getElementById('dot-ig').className = d.instagram ? 'dot dot-green' : 'dot dot-red';
                    document.getElementById('lbl-ig').innerText = d.instagram ? 'Active' : 'Unauthenticated';
                    document.getElementById('dot-yt').className = d.youtube ? 'dot dot-green' : 'dot dot-red';
                    document.getElementById('lbl-yt').innerText = d.youtube ? 'Active' : 'Unauthenticated';
                } catch(e) {}
            }

            async function openChrome() {
                try {
                    const res = await fetch('/api/scout/open-login-window', { method: 'POST' });
                    const d = await res.json();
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
                    const d = await res.json();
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
                    const d = await res.json();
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
            renderCaptionLines();
            applyCaptionPreset();
            setInterval(pollDevices, 2000);
            pollDevices();
        </script>
        <!-- AI DIRECTOR SETTINGS MODAL -->
        <div id="modal-ai-settings" class="modal-overlay" onclick="if(event.target === this) closeAiSettingsModal()">
            <div class="ai-modal-card">
                <div class="ai-modal-header">
                    <div class="ai-modal-title">
                        <span style="color: #38bdf8;">[AI]</span>
                        <span>AI Director & Auto-Edit Settings</span>
                    </div>
                    <button type="button" class="ai-modal-close" onclick="closeAiSettingsModal()" title="Close">&times;</button>
                </div>
                <div class="ai-modal-body">
                    
                    <!-- Final Video Duration -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">
                            <span>Final Video Duration</span>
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

                    <!-- Pacing & Energy Mode -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">Pacing Arc & Cut Speed</div>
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

                    <!-- Media Bin Auto-Fill -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">Footage Sourcing & Filling</div>
                        <div style="display: flex; flex-direction: column; gap: 8px;">
                            <label style="display: flex; align-items: flex-start; gap: 8px; font-size: 12px; color: #e4e4e7; cursor: pointer;">
                                <input type="checkbox" id="chk-modal-autofill" checked style="margin-top: 2px;">
                                <div>
                                    <b>Smart Fill from Media Bin:</b> If timeline clips are shorter than target duration, automatically pull raw footage and photos from the media bin to reach the desired length.
                                </div>
                            </label>
                            <label style="display: flex; align-items: flex-start; gap: 8px; font-size: 12px; color: #e4e4e7; cursor: pointer;">
                                <input type="checkbox" id="chk-modal-multicut" checked style="margin-top: 2px;">
                                <div>
                                    <b>Multi-Segment Dynamic Slicing:</b> Slice long raw footage (e.g. 26s master shots) into distinct rhythm cuts (opening hook, painting action, climax reveal).
                                </div>
                            </label>
                        </div>
                    </div>

                    <!-- Framing & Ken Burns -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">Framing & Visual Motion</div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Horizontal to 9:16 Framing:</div>
                                <select id="select-modal-framing" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="ambient_blur" selected>Ambient Gaussian Blur (No Head Cutoff)</option>
                                    <option value="crop_center">Center Action Crop (Zoom 9:16)</option>
                                </select>
                            </div>
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Photo Motion (Ken Burns):</div>
                                <select id="select-modal-kenburns" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="enabled" selected>Smooth Pan & Zoom (Ken Burns)</option>
                                    <option value="disabled">Static Still Frame</option>
                                </select>
                            </div>
                        </div>
                    </div>

                    <!-- Music Track & Ducking -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">Soundtrack & Speech Ducking</div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Background Music Track:</div>
                                <select id="select-modal-music" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="viral_hype_beat.mp3" selected>Viral Hype Beat (Shorts Energy)</option>
                                    <option value="dark_phonk_drill.mp3">Dark Phonk Drill (Aggressive)</option>
                                    <option value="cinematic_boom.mp3">Cinematic Boom (Epic Art Reveal)</option>
                                    <option value="ambient_lofi.mp3">Ambient Lo-Fi Chill</option>
                                    <option value="none">-- No Background Music --</option>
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
                        <div style="margin-top: 8px;">
                            <label style="display: flex; align-items: center; gap: 6px; font-size: 11px; color: #a7f3d0; cursor: pointer;">
                                <input type="checkbox" id="chk-modal-music-detect" checked>
                                <span>Smart Audio Detection: Do not add music if video already has music/sound</span>
                            </label>
                        </div>
                    </div>

                    <!-- Auto-Captions Style -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">Auto-Captions & Opening Hook</div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Viral Caption Style Preset:</div>
                                <select id="select-modal-captions" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="hormozi" selected>Hormozi Viral (Impact + Vivid Yellow Pop)</option>
                                    <option value="mrbeast">MrBeast Box (Bold White + Red Highlight)</option>
                                    <option value="cyber">Cyber Neon (Cyan Glow + Uppercase)</option>
                                    <option value="clean">Clean Minimalist (Inter Sans Serif)</option>
                                </select>
                            </div>
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Caption Placement on Video:</div>
                                <select id="select-modal-caption-pos" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="smart" selected>Smart Auto (AI Detects Safe Zone)</option>
                                    <option value="top">Top Zone (High Retention Hook)</option>
                                    <option value="middle">Middle Center Punch</option>
                                    <option value="bottom">Bottom Standard</option>
                                </select>
                            </div>
                        </div>
                        <div style="margin-top: 8px;">
                            <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Caption Trigger Mode:</div>
                            <select id="select-modal-caption-mode" class="input-control" style="width: 100%; font-size: 11px;">
                                <option value="speech_only" selected>Speech-Only (Captions only pop up when speech is detected)</option>
                                <option value="continuous">Continuous Narrative (Captions across all clips)</option>
                            </select>
                        </div>
                    </div>

                    <!-- Brand Watermark & Logo -->
                    <div class="ai-setting-section">
                        <div class="ai-setting-label">Brand Watermark & Logo Badge</div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;">
                            <div>
                                <div style="font-size: 11px; color: #a1a1aa; margin-bottom: 4px;">Logo Badge Style:</div>
                                <select id="select-modal-watermark" class="input-control" style="width: 100%; font-size: 11px;">
                                    <option value="slum_art_badge.png" selected>Slum Art (Retina Neon Cyan Pill)</option>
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
                                <input type="checkbox" id="chk-modal-watermark">
                                <span>Overlay Retina Brand Watermark Logo on final video (off by default)</span>
                            </label>
                        </div>
                    </div>

                </div>
                <div class="ai-modal-footer">
                    <button type="button" class="btn btn-secondary btn-sm" onclick="closeAiSettingsModal()">Cancel</button>
                    <button type="button" class="btn btn-secondary btn-sm" onclick="saveAiSettingsOnly()" style="border-color: #3f3f46;">Save Settings</button>
                    <button type="button" class="btn btn-cyan btn-sm" onclick="applySettingsAndRunAutoEdit()" style="background: #2563eb; color: #ffffff; font-weight: 600; border: 1px solid #3b82f6; border-radius: 6px; box-shadow: none;">
                        Apply & Run AI Auto-Edit
                    </button>
                </div>
            </div>
        </div>
    </body>
    </html>
    """
