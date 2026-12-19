"""
Scene Vision Engine (Cross-Platform Offline VLM Frame Captioner)
Uses quantized/compact `HuggingFaceTB/SmolVLM-256M-Instruct` (`do_image_splitting=False`)
in CPU/accelerator batches (~0.45-0.65s per keyframe) to describe what people, objects,
settings, and physical actions actually appear on screen in each chapter of ANY movie.
"""

import logging
import os
import re
import threading
from typing import Any, List, Optional, Tuple

import cv2
from PIL import Image

from .runtime_paths import is_ad_or_bumper_frame

logger = logging.getLogger("video_editor.scene_vision")

SMOLVLM_REPO_ID = "HuggingFaceTB/SmolVLM-256M-Instruct"
_LOCAL_MODEL_DIR = os.path.abspath(os.path.join("assets", "models", "smolvlm_256m"))
_VLM_LOCK = threading.Lock()
_VLM_CACHE: dict[str, Any] = {"proc": None, "model": None, "failed": False}

_SCENE_PROMPT = (
    "Describe what the people are doing, key objects, and physical setting in one clear active sentence. "
    "Never mention a movie title."
)


def resolve_scene_vision_dir() -> str:
    """Finds local bundled `smolvlm_256m` directory across workspace or packaged app roots."""
    candidates = [
        _LOCAL_MODEL_DIR,
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "models", "smolvlm_256m"),
    ]
    for cand in candidates:
        p = os.path.abspath(cand)
        if os.path.isfile(os.path.join(p, "config.json")) and os.path.isfile(os.path.join(p, "model.safetensors")):
            return p
    return _LOCAL_MODEL_DIR


def ensure_scene_vision_downloaded(progress_cb: Optional[Any] = None) -> Optional[str]:
    """Ensures `SmolVLM-256M-Instruct` is cached locally; returns directory path or None if offline."""
    target_dir = resolve_scene_vision_dir()
    if os.path.isfile(os.path.join(target_dir, "config.json")) and os.path.isfile(os.path.join(target_dir, "model.safetensors")):
        return target_dir
    try:
        from huggingface_hub import snapshot_download
        if progress_cb:
            progress_cb(68, "Downloading Scene Vision AI model (first run only)...")
        os.makedirs(target_dir, exist_ok=True)
        snapshot_download(
            repo_id=SMOLVLM_REPO_ID,
            local_dir=target_dir,
            ignore_patterns=["onnx/*", "*.onnx", "*.onnx_data", "README.md", ".gitattributes"],
        )
        if os.path.isfile(os.path.join(target_dir, "model.safetensors")):
            return target_dir
    except Exception as exc:
        logger.debug("Scene Vision VLM download skipped/failed (%s)", exc)
    return None


def _ensure_transformers_available(progress_cb: Optional[Any] = None) -> bool:
    """Self-heals missing transformers/huggingface_hub on OTA-updated desktop installs."""
    try:
        import transformers  # noqa: F401
        import huggingface_hub  # noqa: F401
        return True
    except ImportError:
        pass
    try:
        import subprocess
        import sys
        py_bin = sys.executable
        if sys.platform.startswith("win") and os.path.basename(py_bin).lower().startswith("cinecut"):
            cand = os.path.join(os.path.dirname(py_bin), "_internal", "python_embed", "python.exe")
            if os.path.isfile(cand):
                py_bin = cand
        if progress_cb:
            progress_cb(64, "Installing Scene Vision dependencies (one-time OTA setup)...")
        kw = {"capture_output": True, "text": True, "check": False}
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000
        chk_pip = subprocess.run([py_bin, "-m", "pip", "--version"], **kw)
        if chk_pip.returncode != 0:
            subprocess.run([py_bin, "-m", "ensurepip", "--upgrade"], **kw)
        res = subprocess.run(
            [py_bin, "-m", "pip", "install", "--no-cache-dir", "transformers>=4.46.0", "huggingface_hub>=0.25.0"],
            timeout=180,
            **kw,
        )
        if res.returncode == 0:
            import importlib
            importlib.invalidate_caches()
            import transformers  # noqa: F401
            return True
    except Exception as exc:
        logger.warning("Could not auto-install transformers (%s)", exc)
    return False


def _get_vlm(progress_cb: Optional[Any] = None) -> Tuple[Optional[Any], Optional[Any]]:
    with _VLM_LOCK:
        if _VLM_CACHE["model"] is not None and _VLM_CACHE["proc"] is not None:
            return _VLM_CACHE["proc"], _VLM_CACHE["model"]
        if _VLM_CACHE["failed"]:
            return None, None
        has_tf = False
        try:
            has_tf = _ensure_transformers_available(progress_cb=progress_cb)
            import torch
            from transformers import AutoModelForImageTextToText, AutoProcessor

            model_src = resolve_scene_vision_dir()
            if not os.path.isfile(os.path.join(model_src, "model.safetensors")):
                dl = ensure_scene_vision_downloaded(progress_cb=progress_cb)
                model_src = dl if dl else SMOLVLM_REPO_ID

            proc = AutoProcessor.from_pretrained(model_src)
            if hasattr(proc, "image_processor") and hasattr(proc.image_processor, "do_image_splitting"):
                # Keep single 384x384 image pass so CPU inference stays ~0.45-0.65s/frame
                proc.image_processor.do_image_splitting = False

            model = AutoModelForImageTextToText.from_pretrained(model_src, dtype=torch.float32).to("cpu")
            model.eval()
            _VLM_CACHE["proc"] = proc
            _VLM_CACHE["model"] = model
            logger.info("Scene Vision AI (SmolVLM-256M) loaded from %s", model_src)
            return proc, model
        except Exception as exc:
            logger.warning("Scene Vision AI unavailable (%s); using OpenCV+YOLO vision.", exc)
            if not has_tf:
                _VLM_CACHE["failed"] = True
            return None, None


def _clean_vlm_caption(raw: str) -> str:
    txt = re.sub(r"\s+", " ", str(raw or "")).strip()
    txt = re.sub(
        r"^(?:Picture of|Image of|This image shows|The image shows|The frame shows|A photo of|Scene with)\s+",
        "",
        txt,
        flags=re.IGNORECASE,
    ).strip()
    # Reject accidental movie/song title hallucinations if any slip through
    if re.search(r"\b(?:titled|movie titled|film titled|album|soundtrack)\b", txt.lower()):
        return ""
    if len(txt.split()) < 2:
        return ""
    return txt[0].upper() + txt[1:]


def extract_clean_chapter_frame(
    cap: Optional[cv2.VideoCapture],
    ts: float,
    duration_sec: float,
) -> Optional[Image.Image]:
    """Reads a clean non-dark, non-bumper PIL RGB keyframe resized to 384x384 around `ts`."""
    if cap is None or not cap.isOpened():
        return None
    safe_dur = max(2.0, float(duration_sec or 30.0))
    for off in (0.0, 1.4, -1.2, 2.8):
        probe_t = max(0.2, min(safe_dur - 0.8, float(ts) + off))
        cap.set(cv2.CAP_PROP_POS_MSEC, probe_t * 1000.0)
        ok, fr = cap.read()
        if not ok or fr is None or is_ad_or_bumper_frame(fr):
            continue
        gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        if float(gray.mean()) < 16.0 or float(gray.std()) < 10.0:
            continue
        rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
        return Image.fromarray(rgb).resize((384, 384))
    return None


def describe_keyframes_batch(
    images: List[Optional[Image.Image]],
    batch_size: int = 6,
    progress_cb: Optional[Any] = None,
) -> List[str]:
    """
    Runs batched SmolVLM inference across chapter keyframes (`~0.5s/frame` on CPU),
    returning concise visual action descriptions aligned 1-to-1 with `images`.
    """
    results = [""] * len(images)
    valid_pairs = [(i, im) for i, im in enumerate(images) if im is not None]
    if not valid_pairs:
        return results

    proc, model = _get_vlm(progress_cb=progress_cb)
    if proc is None or model is None:
        return results

    import torch

    prompt_txt = proc.apply_chat_template(
        [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": _SCENE_PROMPT}]}],
        add_generation_prompt=True,
    )
    total_pairs = len(valid_pairs)
    for b_s in range(0, total_pairs, max(1, int(batch_size))):
        chunk = valid_pairs[b_s:b_s + batch_size]
        imgs_b = [[im] for _, im in chunk]
        texts_b = [prompt_txt] * len(chunk)
        try:
            with _VLM_LOCK:
                inputs = proc(text=texts_b, images=imgs_b, padding=True, return_tensors="pt").to("cpu")
                with torch.no_grad():
                    out_ids = model.generate(**inputs, max_new_tokens=36, do_sample=False)
                in_len = int(inputs["input_ids"].shape[1])
                for row_i, (orig_idx, _) in enumerate(chunk):
                    dec = proc.decode(out_ids[row_i][in_len:], skip_special_tokens=True)
                    results[orig_idx] = _clean_vlm_caption(dec)
        except Exception as exc:
            logger.debug("SmolVLM batch skipped (%s)", exc)
        if progress_cb:
            done_n = min(total_pairs, b_s + len(chunk))
            progress_cb(72 + int((done_n / max(1, total_pairs)) * 14), f"Scene Vision reading keyframes {done_n}/{total_pairs}...")
    return results


def classify_title_card_candidates(
    images: List[Image.Image],
    movie_name: str = "",
) -> List[int]:
    """
    Uses offline SmolVLM-256M (when cached/available) to verify which candidate plates are genuine
    movie title cards / stylized graphical title logos in ANY language, vs censor slates, rolling
    crew credit lists, or normal live-action scenes. Returns 0-based indices that scored YES.
    """
    if not images:
        return []
    model_src = resolve_scene_vision_dir()
    if not (os.path.isfile(os.path.join(model_src, "config.json")) and os.path.isfile(os.path.join(model_src, "model.safetensors"))):
        # Never block title detection on first-run network download; return [] gracefully if uncached
        if _VLM_CACHE.get("model") is None:
            return []
    proc, model = _get_vlm()
    if proc is None or model is None:
        return []

    import torch
    title_hint = f" (possibly for the movie '{movie_name}')" if movie_name else ""
    q_prompt = (
        f"Is this frame a movie main title card, stylized title graphic, or opening title logo screen{title_hint}? "
        "Say NO if it is a white government censor certificate, a long rolling list of small crew credits, "
        "a studio distributor logo alone, or a regular live-action people dialogue shot. Answer strictly YES or NO."
    )
    prompt_txt = proc.apply_chat_template(
        [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": q_prompt}]}],
        add_generation_prompt=True,
    )
    hits: List[int] = []
    try:
        imgs_b = [[im.resize((384, 384))] for im in images[:5]]
        texts_b = [prompt_txt] * len(imgs_b)
        with _VLM_LOCK:
            inputs = proc(text=texts_b, images=imgs_b, padding=True, return_tensors="pt").to("cpu")
            with torch.no_grad():
                out_ids = model.generate(**inputs, max_new_tokens=8, do_sample=False)
            in_len = int(inputs["input_ids"].shape[1])
            for idx_r in range(len(imgs_b)):
                ans = proc.decode(out_ids[idx_r][in_len:], skip_special_tokens=True).strip().upper()
                if ans.startswith("YES") or " YES" in f" {ans}":
                    hits.append(idx_r)
    except Exception as exc:
        logger.debug("Title VLM classification skipped (%s)", exc)
    return hits
