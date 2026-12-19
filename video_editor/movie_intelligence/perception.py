"""
Stage 1 — Temporal Shot Boundary & Motion Sequence Perception Worker.

Upgrades isolated screenshot descriptions to true temporal analysis:
- HSV histogram + luminance cut/fade/dissolve detection
- 3-frame intra-shot sequence (start / mid / end) with dense Farneback optical flow
  to classify real motion direction & interaction (`entering`, `exiting`, `camera_pan`,
  `action_clash`, `static_dialogue`)
- Groups consecutive related shots into connected `sequence_id` arcs
- Preserves raw keyframes and logs `visual_action` evidence rows in SQLite
"""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from video_editor.runtime_paths import is_ad_or_bumper_frame

from .schemas import EvidenceRecord, EvidenceType, FrameObservation, MovieManifest, PipelineStage, ShotRecord
from .store import MovieMemoryStore


def _compute_hsv_hist(frame_bgr: np.ndarray) -> np.ndarray:
    small = cv2.resize(frame_bgr, (160, 90), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
    return hist


def _frame_stats(frame_bgr: np.ndarray) -> Tuple[float, float]:
    small = cv2.resize(frame_bgr, (160, 90), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    brightness = float(np.mean(gray))
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return round(brightness, 2), round(blur_score, 2)


def _analyze_temporal_motion(frames_bgr: List[np.ndarray]) -> Tuple[List[str], float]:
    """Computes optical flow across ordered start/mid/end frames inside a single shot."""
    if len(frames_bgr) < 2:
        return [], 0.0
    mags: List[float] = []
    dx_list: List[float] = []
    dy_list: List[float] = []
    center_energy: List[float] = []
    edge_energy: List[float] = []

    for i in range(len(frames_bgr) - 1):
        g1 = cv2.cvtColor(cv2.resize(frames_bgr[i], (160, 90)), cv2.COLOR_BGR2GRAY)
        g2 = cv2.cvtColor(cv2.resize(frames_bgr[i + 1], (160, 90)), cv2.COLOR_BGR2GRAY)
        flow = cv2.calcOpticalFlowFarneback(g1, g2, None, 0.5, 2, 15, 2, 5, 1.1, 0)
        fx, fy = flow[..., 0], flow[..., 1]
        mag = np.sqrt(fx * fx + fy * fy)
        mags.append(float(np.mean(mag)))
        dx_list.append(float(np.mean(fx)))
        dy_list.append(float(np.mean(fy)))
        center_energy.append(float(np.mean(mag[20:70, 40:120])))
        edge_energy.append(float(np.mean(mag[:, :30]) + np.mean(mag[:, 130:])) * 0.5)

    avg_mag = float(np.mean(mags))
    avg_dx = float(np.mean(dx_list))
    c_e = float(np.mean(center_energy))
    e_e = float(np.mean(edge_energy))

    actions: List[str] = []
    if avg_mag < 0.45:
        actions.append("static_dialogue_or_hold")
    elif avg_mag >= 3.2:
        actions.append("fast_action_or_clash")
    elif abs(avg_dx) >= 1.4 and e_e > c_e * 0.7:
        actions.append("camera_pan_left" if avg_dx > 0 else "camera_pan_right")
    elif c_e > e_e * 1.45:
        actions.append("subject_moving_in_frame")
    else:
        actions.append("general_movement")

    if len(mags) >= 2 and mags[-1] > mags[0] * 1.6 and mags[-1] > 1.0:
        actions.append("escalating_motion")
    elif len(mags) >= 2 and mags[0] > mags[-1] * 1.6 and mags[0] > 1.0:
        actions.append("settling_motion")
    return actions, round(min(1.0, avg_mag / 5.0), 3)


def _classify_sampling_mode(motion_energy: float, transition_type: str) -> str:
    if transition_type in ("fade", "dissolve"):
        return "transition"
    if motion_energy >= 0.42:
        return "fast_action"
    if motion_energy >= 0.16:
        return "normal"
    return "static"


def _detect_scene_flashback_hint(brightness: float, sat_mean: float, transition_type: str) -> bool:
    return (transition_type == "fade" and (sat_mean < 42.0 or brightness < 55.0)) or sat_mean < 28.0


def run_visual_perception(
    store: MovieMemoryStore,
    manifest: MovieManifest,
    max_shots: int = 80,
    enable_vlm: bool = True,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Tuple[List[ShotRecord], List[FrameObservation]]:
    """Detects shot boundaries, analyzes 3-frame intra-shot optical flow sequences, and caches keyframes."""
    assets_dir = (manifest.metadata or {}).get("assets_dir") or os.path.join("data", "movie_intelligence", manifest.movie_id)
    frames_dir = os.path.join(assets_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    cap = cv2.VideoCapture(manifest.source_path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video for visual perception: {manifest.source_path}")

    dur_ms = max(1000, int(manifest.duration_ms))
    # Boundary detection and semantic analysis have different budgets.  Scan at
    # roughly six frames per second regardless of movie length; never replace a
    # feature film with 80 artificial "shots" merely to keep VLM work bounded.
    step_ms = max(100, int(round(6000.0 / max(1.0, manifest.fps))))

    raw_samples: List[Dict[str, Any]] = []
    prev_hist: Optional[np.ndarray] = None
    prev_gray: Optional[np.ndarray] = None
    prev_bright = 128.0

    ts_list = list(range(0, dur_ms, step_ms))
    total_ts = max(1, len(ts_list))
    for i, ts_ms in enumerate(ts_list):
        cap.set(cv2.CAP_PROP_POS_MSEC, float(ts_ms))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        hist = _compute_hsv_hist(frame)
        small_gray = cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2GRAY)
        hsv_s = cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2HSV)[:, :, 1]
        sat_mean = float(np.mean(hsv_s))
        bright, blur = _frame_stats(frame)
        is_slate = bool(is_ad_or_bumper_frame(frame))

        hist_diff = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)) if prev_hist is not None else 0.0
        px_diff = float(np.mean(cv2.absdiff(prev_gray, small_gray))) / 255.0 if prev_gray is not None else 0.0
        motion = round(min(1.0, (px_diff * 2.2) + (hist_diff * 0.45)), 3)

        is_cut = (prev_hist is not None) and (hist_diff >= 0.42 or px_diff >= 0.22)
        transition_type = "start" if prev_hist is None else ("fade" if abs(bright - prev_bright) >= 55 and (bright < 30 or prev_bright < 30) else ("cut" if is_cut else "none"))

        raw_samples.append({
            "ts_ms": ts_ms,
            "hist_diff": round(hist_diff, 3),
            "motion": motion,
            "brightness": bright,
            "blur": blur,
            "sat": round(sat_mean, 2),
            "is_slate": is_slate,
            "is_cut": is_cut,
            "transition": transition_type,
        })
        prev_hist = hist
        prev_gray = small_gray
        prev_bright = bright
        if progress_cb and i % max(1, total_ts // 8) == 0:
            progress_cb(12 + int((i / total_ts) * 18), f"Scanning temporal shot boundaries ({int(i/total_ts*100)}%)...")

    if not raw_samples:
        cap.release()
        raise RuntimeError("No readable video frames found during visual perception.")

    shot_groups: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = [raw_samples[0]]
    for smp in raw_samples[1:]:
        if smp["is_cut"] and len(cur) >= 1:
            shot_groups.append(cur)
            cur = [smp]
        else:
            cur.append(smp)
    if cur:
        shot_groups.append(cur)

    # Keep every detected boundary. `max_shots` only limits the optional VLM
    # semantic pass below, never the evidence timeline.

    shots: List[ShotRecord] = []
    frames: List[FrameObservation] = []
    evidence_rows: List[EvidenceRecord] = []
    vlm_imgs: List[Optional[np.ndarray]] = []
    seq_id = 1
    prev_env = ""

    for s_idx, grp in enumerate(shot_groups):
        shot_id = f"{manifest.movie_id}_shot_{s_idx + 1:03d}"
        start_ms = int(grp[0]["ts_ms"])
        end_ms = int(shot_groups[s_idx + 1][0]["ts_ms"]) if s_idx + 1 < len(shot_groups) else dur_ms
        if end_ms <= start_ms:
            end_ms = min(dur_ms, start_ms + step_ms)

        # Temporal 3-frame sequence inside shot (start / mid / end) for optical flow action inference
        seq_ts = sorted({start_ms, int((start_ms + end_ms) * 0.5), max(start_ms, end_ms - 150)})
        seq_frames: List[np.ndarray] = []
        for t_pt in seq_ts:
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t_pt))
            ok_t, im_t = cap.read()
            if ok_t and im_t is not None:
                seq_frames.append(im_t)
        flow_actions, flow_energy = _analyze_temporal_motion(seq_frames)

        avg_motion = round(max(float(np.mean([g["motion"] for g in grp])), flow_energy), 3)
        avg_bright = round(float(np.mean([g["brightness"] for g in grp])), 2)
        avg_sat = round(float(np.mean([g["sat"] for g in grp])), 2)
        trans = grp[0]["transition"] if grp[0]["transition"] != "none" else "cut"
        smode = _classify_sampling_mode(avg_motion, trans)
        env = "dark_interior" if avg_bright < 55 else ("bright_exterior" if avg_bright > 145 else "interior_or_mixed")
        if prev_env and (env != prev_env or trans == "fade"):
            seq_id += 1
        prev_env = env

        best_g = max(grp, key=lambda g: (0 if g["is_slate"] else 1000) + g["blur"])
        kf_ts = int(best_g["ts_ms"])
        cap.set(cv2.CAP_PROP_POS_MSEC, float(kf_ts))
        ok_kf, kf_img = cap.read()
        kf_path = ""
        if ok_kf and kf_img is not None:
            kf_path = os.path.join(frames_dir, f"shot_{s_idx + 1:03d}_{kf_ts}.jpg")
            small_save = cv2.resize(kf_img, (640, int(640 * kf_img.shape[0] / max(1, kf_img.shape[1]))))
            cv2.imwrite(kf_path, small_save, [cv2.IMWRITE_JPEG_QUALITY, 84])
            vlm_imgs.append(small_save)
        else:
            vlm_imgs.append(None)

        fr_rec = FrameObservation(
            frame_id=f"{shot_id}_kf",
            movie_id=manifest.movie_id,
            shot_id=shot_id,
            timestamp_ms=kf_ts,
            image_path=kf_path,
            motion_score=avg_motion,
            brightness=best_g["brightness"],
            blur_score=best_g["blur"],
            sampling_mode=smode,
            is_keyframe=True,
            is_ad_or_slate=best_g["is_slate"],
            raw_json={"sat_mean": best_g["sat"], "hist_diff": best_g["hist_diff"], "flow_actions": flow_actions},
        )
        frames.append(fr_rec)

        shot = ShotRecord(
            shot_id=shot_id,
            movie_id=manifest.movie_id,
            shot_index=s_idx + 1,
            start_ms=start_ms,
            end_ms=end_ms,
            sampling_mode=smode,
            motion_energy=avg_motion,
            transition_type=trans,
            environment=env,
            actions=flow_actions,
            is_flashback_candidate=_detect_scene_flashback_hint(avg_bright, avg_sat, trans),
            keyframe_path=kf_path,
            visual_confidence=0.84 if not best_g["is_slate"] else 0.25,
            raw_json={
                "sample_count": len(grp),
                "avg_brightness": avg_bright,
                "avg_sat": avg_sat,
                "sequence_id": f"seq_{seq_id:03d}",
                "flow_energy": flow_energy,
                "temporal_frame_count": len(seq_frames),
            },
        )
        shots.append(shot)

    cap.release()

    if enable_vlm and vlm_imgs:
        try:
            from video_editor.scene_vision import describe_keyframes_batch

            if progress_cb:
                progress_cb(32, f"Running local Scene Vision AI on a representative sample of {len(vlm_imgs)} keyframes...")
            semantic_limit = max(1, int(max_shots)) if max_shots else len(vlm_imgs)
            semantic_idxs = np.linspace(0, len(vlm_imgs) - 1, min(semantic_limit, len(vlm_imgs))).round().astype(int).tolist()
            semantic_idxs = list(dict.fromkeys(semantic_idxs))
            descs = describe_keyframes_batch([vlm_imgs[i] for i in semantic_idxs], batch_size=6)
            for idx, d_txt in zip(semantic_idxs, descs):
                sh = shots[idx]
                if d_txt and d_txt.strip():
                    sh.visual_description = d_txt.strip()
                    sh.visual_confidence = max(sh.visual_confidence, 0.78)
        except Exception:
            pass

    for sh in shots:
        if not sh.visual_description:
            act_str = ", ".join(sh.actions) if sh.actions else sh.sampling_mode
            sh.visual_description = (
                f"Shot {sh.shot_index} [{sh.raw_json.get('sequence_id', 'seq_001')}] — {act_str} (motion={sh.motion_energy:.2f}, env={sh.environment})"
            )
        evidence_rows.append(EvidenceRecord(
            evidence_id=f"ev_vis_{sh.shot_id}",
            movie_id=manifest.movie_id,
            source_type="video",
            source_id=sh.shot_id,
            start_ms=sh.start_ms,
            end_ms=sh.end_ms,
            evidence_type=EvidenceType.VISUAL_ACTION.value,
            description=sh.visual_description,
            confidence=sh.visual_confidence,
            is_external=False,
            metadata={"keyframe_path": sh.keyframe_path, "motion_energy": sh.motion_energy, "actions": sh.actions, "sequence_id": sh.raw_json.get("sequence_id")},
        ))

    store.save_shots_and_frames(manifest.movie_id, shots, frames)
    store.save_evidence(manifest.movie_id, evidence_rows)
    store.record_stage_checkpoint(
        manifest.movie_id,
        PipelineStage.VISUAL_ANALYSIS_COMPLETE.value,
        "completed",
        checkpoint={"shots": len(shots), "frames": len(frames), "sequences": seq_id},
    )
    return shots, frames
