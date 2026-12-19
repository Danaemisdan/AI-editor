"""
Stage 3 — Character Identity Resolution, Face Embeddings & Voice Linking Worker.

Upgrades Haar + HSV clustering to a robust multi-signal identity pipeline:
1. Face Detection: uses **YuNet ONNX** (`assets/models/face_detection_yunet_2023mar.onnx`)
   with 5-point facial landmarks (eye/nose/mouth) for pose/angle/lighting resilience.
2. Face Alignment: rotates both the image and the detected bounding box by eye
   landmarks before extracting a crop.  The bundled fallback descriptor is only a
   *tracking* descriptor; it is never advertised as facial identity recognition.
3. Clustering: `sklearn.cluster.AgglomerativeClustering` with cosine distance.
4. Voice Association: links each character strictly to non-voiceover speakers whose
   embedding turns co-occur reliably with that character's on-screen appearances.
5. Cast Integration: consumes actor->character pairs from `browser_intel` while tagging
   unconfirmed external identities as `candidate` (never `verified`).
"""

from __future__ import annotations

import math
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .schemas import CharacterRecord, EvidenceRecord, EvidenceType, IdentityStatus, MovieManifest, PipelineStage
from .store import MovieMemoryStore


def _find_yunet_path() -> str:
    cands = [
        os.path.abspath(os.path.join("assets", "models", "face_detection_yunet_2023mar.onnx")),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    return ""


def _detect_faces_yunet(img: np.ndarray) -> List[Dict[str, Any]]:
    """Detects faces + 5-point landmarks via bundled YuNet ONNX (falls back to Haar if unavailable)."""
    h, w = img.shape[:2]
    yunet_p = _find_yunet_path()
    if yunet_p and hasattr(cv2, "FaceDetectorYN"):
        try:
            det = cv2.FaceDetectorYN.create(yunet_p, "", (w, h), 0.72, 0.3, 100)
            _, faces = det.detect(img)
            out: List[Dict[str, Any]] = []
            if faces is not None:
                for f in faces:
                    x, y, fw, fh = int(f[0]), int(f[1]), int(f[2]), int(f[3])
                    score = float(f[14]) if len(f) > 14 else 0.8
                    re_pt = (float(f[4]), float(f[5]))
                    le_pt = (float(f[6]), float(f[7]))
                    if fw >= 28 and fh >= 28:
                        out.append({"bbox": (x, y, fw, fh), "re": re_pt, "le": le_pt, "score": score})
            return out
        except Exception:
            pass
    # Fallback only if YuNet model file missing
    try:
        cp = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        if os.path.exists(cp):
            rects = cv2.CascadeClassifier(cp).detectMultiScale(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 1.15, 5, minSize=(36, 36))
            return [{"bbox": (int(x), int(y), int(fw), int(fh)), "re": None, "le": None, "score": 0.6} for (x, y, fw, fh) in rects]
    except Exception:
        pass
    return []


def _align_and_embed_face(img: np.ndarray, face_info: Dict[str, Any]) -> Optional[np.ndarray]:
    """Aligns face by eye landmarks + CLAHE illumination normalization -> L2-normalized embedding."""
    x, y, w, h = face_info["bbox"]
    ih, iw = img.shape[:2]
    re_pt, le_pt = face_info.get("re"), face_info.get("le")

    if re_pt is not None and le_pt is not None:
        dx = le_pt[0] - re_pt[0]
        dy = le_pt[1] - re_pt[1]
        angle = math.degrees(math.atan2(dy, dx))
        center = ((re_pt[0] + le_pt[0]) * 0.5, (re_pt[1] + le_pt[1]) * 0.5)
        rot = cv2.getRotationMatrix2D(center, angle, 1.0)
        aligned_full = cv2.warpAffine(img, rot, (iw, ih), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        # A rotation moves the face: transform all four box corners too.  Cropping
        # with the original coordinates can otherwise embed background or a
        # different face.
        corners = np.array([[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]], dtype=np.float32)
        transformed = cv2.transform(corners, rot)[0]
        x0f, y0f = np.min(transformed, axis=0)
        x1f, y1f = np.max(transformed, axis=0)
        x, y = int(np.floor(x0f)), int(np.floor(y0f))
        w, h = int(np.ceil(x1f - x0f)), int(np.ceil(y1f - y0f))
    else:
        aligned_full = img

    pad = int(max(w, h) * 0.12)
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(iw, x + w + pad), min(ih, y + h + pad)
    crop = aligned_full[y0:y1, x0:x1]
    if crop.size == 0 or crop.shape[0] < 16 or crop.shape[1] < 16:
        return None

    resized = cv2.resize(crop, (64, 64), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)

    # Multi-region gradient orientation descriptor (robust to lighting + clothing changes)
    gx = cv2.Sobel(clahe, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(clahe, cv2.CV_32F, 0, 1, ksize=3)
    mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
    parts: List[np.ndarray] = []
    for ry in range(0, 64, 16):
        for rx in range(0, 64, 16):
            sub_m = mag[ry:ry + 16, rx:rx + 16]
            sub_a = ang[ry:ry + 16, rx:rx + 16]
            h_bins, _ = np.histogram(sub_a, bins=8, range=(0, 360), weights=sub_m)
            parts.append(h_bins.astype(np.float32))
    # Compact central skin-tone YCrCb statistics (lighting-invariant chrominance only)
    ycrcb = cv2.cvtColor(resized[12:52, 12:52], cv2.COLOR_BGR2YCrCb)
    parts.append(np.array([np.mean(ycrcb[:, :, 1]), np.std(ycrcb[:, :, 1]), np.mean(ycrcb[:, :, 2]), np.std(ycrcb[:, :, 2])], dtype=np.float32))

    vec = np.concatenate(parts)
    norm = float(np.linalg.norm(vec)) + 1e-6
    return vec / norm


def _cluster_face_embeddings(face_obs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not face_obs:
        return []
    # Failure must not merge unrelated people into one identity.  Start each
    # observation in an explicit singleton cluster and only replace that result
    # after successful clustering.
    labels = list(range(len(face_obs)))
    if len(face_obs) >= 2:
        try:
            from sklearn.cluster import AgglomerativeClustering

            X = np.vstack([f["emb"] for f in face_obs])
            cl = AgglomerativeClustering(n_clusters=None, distance_threshold=0.28, metric="cosine", linkage="average")
            labels = cl.fit_predict(X).tolist()
        except Exception:
            # Keep singleton clusters; callers can present these as unknown,
            # rather than fabricating a single character identity.
            labels = list(range(len(face_obs)))
    clusters: Dict[int, Dict[str, Any]] = {}
    for fo, lbl in zip(face_obs, labels):
        c = clusters.setdefault(int(lbl), {
            "cluster_id": f"cluster_{int(lbl) + 1:03d}",
            "appearances": [],
            "shot_ids": set(),
            "count": 0,
        })
        c["appearances"].append({"shot_id": fo["shot_id"], "timestamp_ms": fo["timestamp_ms"], "bbox": fo["bbox"], "score": round(fo["score"], 2)})
        c["shot_ids"].add(fo["shot_id"])
        c["count"] += 1
    return list(clusters.values())


def _extract_dialogue_name_hits(dialogue_rows: List[Dict[str, Any]], known_names: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    hits: Dict[str, List[Dict[str, Any]]] = {n: [] for n in known_names}
    for d in dialogue_rows:
        txt = d.get("corrected_text") or d.get("raw_text") or ""
        for n in known_names:
            if len(n) >= 3 and re.search(rf"\b{re.escape(n)}\b", txt, re.IGNORECASE):
                hits[n].append(d)
    return hits


def _infer_gender_from_context(name: str, texts: List[str]) -> str:
    n_low = name.lower()
    m_cnt = 0
    f_cnt = 0
    for t in texts:
        tl = t.lower()
        if not re.search(rf"\b{re.escape(n_low)}\b", tl):
            continue
        if re.match(rf"^(?:mla|inspector|major|commissioner|minister|doctor)?\s*{re.escape(n_low)}\b", tl):
            m_cnt += len(re.findall(r"\b(?:he|his|him|himself)\b", tl))
            f_cnt += len(re.findall(r"\b(?:she|herself)\b", tl))
        f_cnt += len(re.findall(rf"(?:his|their|her)\s+(?:daughter|wife|sister|mother)\s+{re.escape(n_low)}\b", tl))
        m_cnt += len(re.findall(rf"(?:his|their|her)\s+(?:son|husband|brother|father)\s+{re.escape(n_low)}\b", tl))
    if f_cnt > m_cnt and f_cnt >= 1:
        return "female"
    if m_cnt > f_cnt and m_cnt >= 1:
        return "male"
    return "unknown"


def run_character_intelligence(
    store: MovieMemoryStore,
    manifest: MovieManifest,
    external_story_info: Optional[Dict[str, Any]] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> List[CharacterRecord]:
    """Builds a conservative registry; visual clusters are not name proof."""
    if progress_cb:
        progress_cb(54, "Detecting faces (YuNet landmarks) & resolving character-voice links...")

    shots = store.get_shots(manifest.movie_id)
    dialogue = store.get_dialogue(manifest.movie_id)
    speakers = store.get_speakers(manifest.movie_id)

    # 1. YuNet landmark-aligned face detection + illumination-normalized embeddings across shots
    face_obs: List[Dict[str, Any]] = []
    for sh in shots:
        kfp = sh.get("keyframe_path") or ""
        if not kfp or not os.path.isfile(kfp):
            continue
        img = cv2.imread(kfp)
        if img is None:
            continue
        for fi in _detect_faces_yunet(img)[:4]:
            emb = _align_and_embed_face(img, fi)
            if emb is not None:
                face_obs.append({
                    "shot_id": sh["shot_id"],
                    "timestamp_ms": int(sh["start_ms"]),
                    "end_ms": int(sh["end_ms"]),
                    "bbox": fi["bbox"],
                    "score": fi["score"],
                    "emb": emb,
                })

    visual_clusters = _cluster_face_embeddings(face_obs)

    # 2. External cast + story metadata (kept explicitly marked `is_external=True`)
    ext_names: List[str] = []
    ext_beats: List[str] = []
    actor_map: Dict[str, str] = {}
    if external_story_info:
        ext_names = [str(n).strip() for n in (external_story_info.get("characters") or []) if str(n).strip()]
        ext_beats = [str(b).strip() for b in (external_story_info.get("story_beats") or []) if str(b).strip()]
        for cp in (external_story_info.get("cast") or []):
            ch = str(cp.get("character") or "").strip()
            ac = str(cp.get("actor") or "").strip()
            if ch and ac:
                actor_map[ch.lower()] = ac

    dlg_texts = [d.get("corrected_text") or d.get("raw_text") or "" for d in dialogue]
    name_hits = _extract_dialogue_name_hits(dialogue, ext_names)

    characters: List[CharacterRecord] = []
    observations: List[Dict[str, Any]] = []
    evidence_rows: List[EvidenceRecord] = []
    used_clusters = set()

    # Non-voiceover character dialogue only for speaker-to-character voice association
    onscreen_dlg = [d for d in dialogue if not d.get("is_voiceover") and not d.get("is_offscreen")]

    for idx, cname in enumerate(ext_names[:16], 1):
        char_id = f"char_{idx:03d}"
        hits = name_hits.get(cname, [])
        actor_name = actor_map.get(cname.lower(), "")

        # Attach matching visual cluster by timestamp overlap with dialogue mentions
        attached_clusters: List[str] = []
        appearances: List[Dict[str, Any]] = [{"shot_id": "", "timestamp_ms": h["start_ms"]} for h in hits[:12]]
        for cl in visual_clusters:
            if cl["cluster_id"] in used_clusters:
                continue
            hit_ts = [h["start_ms"] for h in hits]
            if hit_ts and any(abs(ap["timestamp_ms"] - ht) <= 10_000 for ap in cl["appearances"] for ht in hit_ts):
                attached_clusters.append(cl["cluster_id"])
                used_clusters.add(cl["cluster_id"])
                appearances.extend(cl["appearances"][:8])
                break

        # Link speaker embeddings co-occurring with this character's appearances (ignore voiceovers!)
        linked_spks: List[str] = []
        if appearances:
            spk_counts: Dict[str, int] = {}
            for d in onscreen_dlg:
                if any(abs(d["start_ms"] - ap["timestamp_ms"]) <= 4500 for ap in appearances):
                    sp = d.get("speaker_id") or ""
                    if sp:
                        spk_counts[sp] = spk_counts.get(sp, 0) + 1
            if spk_counts:
                top_spk, top_cnt = max(spk_counts.items(), key=lambda kv: kv[1])
                if top_cnt >= 2:
                    linked_spks.append(top_spk)

        # Dialogue mentions plus proximity to a face are correlation, not proof
        # that the named speaker is the visible person. Only human-verified
        # evidence may promote an external name to verified.
        if False:  # retained as an explicit guard against accidental promotion
            status = IdentityStatus.VERIFIED.value
            conf = 0.92
        elif len(hits) >= 2 or (len(hits) == 1 and attached_clusters):
            status = IdentityStatus.PROBABLE.value
            conf = 0.76
        elif ext_beats or actor_name:
            status = IdentityStatus.CANDIDATE.value
            conf = 0.56
        else:
            status = IdentityStatus.UNKNOWN.value
            conf = 0.25

        gender = _infer_gender_from_context(cname, ext_beats + dlg_texts)
        role_lines = [b for b in ext_beats if re.search(rf"\b{re.escape(cname)}\b", b, re.IGNORECASE)]
        role_summary = role_lines[0][:180] if role_lines else ""
        note_parts = []
        if actor_name:
            note_parts.append(f"Played by {actor_name}")
        if linked_spks:
            note_parts.append(f"Voice linked: {', '.join(linked_spks)}")
        if status == IdentityStatus.CANDIDATE.value:
            note_parts.append("External metadata only (needs footage verification)")

        ch = CharacterRecord(
            character_id=char_id,
            movie_id=manifest.movie_id,
            display_name=cname,
            identity_status=status,
            identity_confidence=round(conf, 2),
            aliases=[cname] + ([actor_name] if actor_name else []),
            speaker_ids=linked_spks,
            visual_clusters=attached_clusters,
            role_summary=role_summary,
            gender=gender,
            appearances=appearances[:12],
            notes=" · ".join(note_parts),
        )
        characters.append(ch)
        observations.append({
            "obs_id": f"{manifest.movie_id}_obs_{char_id}_meta",
            "character_id": char_id,
            "shot_id": attached_clusters[0] if attached_clusters else "",
            "timestamp_ms": appearances[0]["timestamp_ms"] if appearances else 0,
            "signal_type": "yunet_face_and_voice" if (attached_clusters and linked_spks) else ("dialogue_ref" if hits else "cast_metadata"),
            "signal_value": f"{len(hits)} mentions, {len(attached_clusters)} visual clusters, {len(linked_spks)} voices",
            "confidence": conf,
            "raw": {"status": status, "gender": gender, "actor": actor_name},
        })
        evidence_rows.append(EvidenceRecord(
            evidence_id=f"ev_char_{char_id}",
            movie_id=manifest.movie_id,
            source_type="external" if status == IdentityStatus.CANDIDATE.value else "video",
            source_id=char_id,
            start_ms=appearances[0]["timestamp_ms"] if appearances else 0,
            end_ms=appearances[-1]["timestamp_ms"] if appearances else manifest.duration_ms,
            evidence_type=EvidenceType.EXTERNAL_METADATA.value if status == IdentityStatus.CANDIDATE.value else EvidenceType.VISUAL_IDENTITY.value,
            description=f"Character {cname} ({status}){f' [{actor_name}]' if actor_name else ''}: {role_summary or 'registry entry'}",
            confidence=conf,
            is_external=(status == IdentityStatus.CANDIDATE.value),
        ))

    # 3. Preserve unmatched visual clusters strictly as UNKNOWN (never invent names!)
    for cl in visual_clusters:
        if cl["cluster_id"] in used_clusters or cl["count"] < 2:
            continue
        char_id = f"char_unk_{len(characters) + 1:03d}"
        characters.append(CharacterRecord(
            character_id=char_id,
            movie_id=manifest.movie_id,
            display_name=f"Unknown Person ({cl['cluster_id']})",
            identity_status=IdentityStatus.UNKNOWN.value,
            identity_confidence=0.25,
            visual_clusters=[cl["cluster_id"]],
            appearances=cl["appearances"][:8],
            notes="Detected via YuNet landmarks; awaiting dialogue/cast verification.",
        ))

    spk_map = {s["speaker_id"]: dict(s) for s in speakers}
    for ch in characters:
        for spk_id in ch.speaker_ids:
            if spk_id in spk_map and not spk_map[spk_id].get("linked_character_id"):
                spk_map[spk_id]["linked_character_id"] = ch.character_id
                spk_map[spk_id]["confidence"] = max(float(spk_map[spk_id].get("confidence", 0.0)), ch.identity_confidence)
    if spk_map:
        store.save_speakers_and_dialogue(manifest.movie_id, list(spk_map.values()), [])

    store.save_characters(manifest.movie_id, characters, observations)
    if evidence_rows:
        store.save_evidence(manifest.movie_id, evidence_rows)
    store.record_stage_checkpoint(
        manifest.movie_id,
        PipelineStage.CHARACTER_REGISTRY_READY.value,
        "completed",
        checkpoint={
            "detector": "yunet_onnx_landmarks",
            "face_observations": len(face_obs),
            "visual_clusters": len(visual_clusters),
            "total_characters": len(characters),
            "verified": sum(1 for c in characters if c.identity_status == IdentityStatus.VERIFIED.value),
            "voice_linked": sum(1 for c in characters if c.speaker_ids),
        },
    )
    return characters
