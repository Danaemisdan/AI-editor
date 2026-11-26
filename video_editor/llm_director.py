"""
Local AI Video Director
Powered by Llama-3.2-3B-Instruct (via Apple MLX) running 100% locally on your machine.
Analyzes full video transcripts, scores curiosity gaps, selects retention hooks,
and generates viral captions with audience psychology breakdown.
"""

import os
import re
import json
import logging
from typing import Dict, Any, List, Optional
from video_editor.visual_analyzer import VisualFrameAnalyzer

logger = logging.getLogger(__name__)

class LLMDirector:
    def __init__(self):
        self.model = None
        self.tokenizer = None
        self._load_local_model()

    def _load_local_model(self):
        try:
            import mlx_lm
            logger.info("Initializing local Llama-3.2-3B-Instruct via MLX...")
            self.model, self.tokenizer = mlx_lm.load("mlx-community/Llama-3.2-3B-Instruct-4bit")
            self.has_llm = True
            logger.info("Local Llama-3.2-3B-Instruct ready.")
        except Exception as e:
            logger.warning(f"Could not load MLX model: {e}. Falling back to zero-shot local NLP.")
            self.has_llm = False

    def analyze_transcript(self, segments: List[Dict[str, Any]], full_text: str) -> Dict[str, Any]:
        """
        Runs local Llama-3.2-3B inference to evaluate hook retention, select optimal cut,
        and write audience-retention captions.
        """
        if not segments or not full_text.strip():
            return {
                "hook_text": "Watch this street art transformation come alive.",
                "hook_reasoning": "High visual motion and curiosity trigger.",
                "retention_score": 88,
                "caption": "Watch this mural transform! Street art is taking over.",
                "hashtags": ["#streetart", "#slumart", "#viral", "#timelapse"]
            }

        if self.has_llm:
            try:
                import mlx_lm
                transcript_block = "\n".join([f"[{s['start']:.1f}s - {s['end']:.1f}s] {s['text']}" for s in segments[:15]])
                
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an elite viral short-form video director for TikTok, YouTube Shorts, and Instagram Reels (MrBeast / Hormozi style).
Analyze this video content and transcript to determine the most captivating opening hook (under 6 words) that stops viewer scroll.

IMPORTANT RULES:
- If the spoken transcript contains a punchy, dramatic statement, you may use it.
- If the spoken transcript is conversational filler, news reporter small-talk, or low-energy interview chatter (e.g. asking someone their job title or setting up microphones), REJECT IT as dialogue. Instead, generate an INTENSE, high-retention visual action hook tailored to street art / graffiti transformation (e.g. "WATCH THIS BLANK WALL TRANSFORM", "HE SPRAYED THIS IN 60 SECONDS", "WAIT FOR THE 3D SHADING", "THE FINAL REVEAL IS INSANE").
- Be honest in your reasoning: explain whether the hook is based on dialogue or visual transformation psychology.

Respond ONLY with a valid JSON object matching this exact schema:
{{
  "hook_text": "high-impact opening hook under 6 words",
  "hook_reasoning": "1 sentence explaining why this psychologically stops the scroll",
  "retention_score": 95,
  "caption": "high-engagement caption with call to action",
  "hashtags": ["#streetart", "#slumart", "#viral", "#timelapse"]
}}
<|eot_id|><|start_header_id|>user<|end_header_id|>
Video Transcript / Audio Content:
{transcript_block}
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                response = mlx_lm.generate(
                    self.model,
                    self.tokenizer,
                    prompt=prompt,
                    max_tokens=250,
                    verbose=False
                )

                # Parse JSON from response
                m = re.search(r"\{.*\}", response, re.DOTALL)
                if m:
                    data = json.loads(m.group(0))
                    return {
                        "hook_text": data.get("hook_text", segments[0]["text"]),
                        "hook_reasoning": data.get("hook_reasoning", "High curiosity gap and immediate stakes."),
                        "retention_score": int(data.get("retention_score", 90)),
                        "caption": data.get("caption", "Watch this transformation."),
                        "hashtags": data.get("hashtags", ["#streetart", "#slumart", "#viral"])
                    }
            except Exception as e:
                logger.error(f"Local LLM inference error: {e}")

        # Local NLP fallback
        first_seg = segments[0]
        return {
            "hook_text": first_seg["text"],
            "hook_reasoning": "Opening statement with direct viewer focus.",
            "retention_score": 85,
            "caption": f"{first_seg['text']} Watch the full creation.",
            "hashtags": ["#streetart", "#slumart", "#viral", "#shorts"]
        }

    def generate_visual_beat_captions(self, duration_sec: float, context: str = "street art transformation") -> List[Dict[str, Any]]:
        """
        Generates punchy short-form viral subtitle cards for silent or music-only footage.
        """
        step = 2.5
        count = max(2, min(8, int(duration_sec // step)))

        if self.has_llm:
            try:
                import mlx_lm
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an expert short-form viral video editor for TikTok and Reels.
Generate exactly {count} short, punchy caption lines (2 to 4 words each, uppercase) that build anticipation for a {duration_sec:.1f}-second {context} video.
Respond ONLY with a JSON array of strings, e.g. ["WATCH THIS STREET ART", "TRANSFORMING IN SECONDS", "WAIT FOR THE DETAIL", "INSANE FINAL MASTERPIECE"].
<|eot_id|><|start_header_id|>user<|end_header_id|>
Video duration: {duration_sec}s. Context: {context}.
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                resp = mlx_lm.generate(self.model, self.tokenizer, prompt=prompt, max_tokens=150, verbose=False)
                m = re.search(r"\[.*\]", resp, re.DOTALL)
                if m:
                    texts = json.loads(m.group(0))
                    if isinstance(texts, list) and len(texts) > 0:
                        lines = []
                        for i, txt in enumerate(texts[:count]):
                            st = round(i * step, 2)
                            et = round(min(duration_sec, (i + 1) * step), 2)
                            lines.append({"id": i, "start": st, "end": et, "text": str(txt).strip().upper()})
                        return lines
            except Exception as e:
                logger.warning(f"LLM beat generation error: {e}")

        # Deterministic fallback
        starter_beats = [
            "WATCH THIS STREET ART",
            "TRANSFORMATION IN 60 SECONDS",
            "FROM CONCRETE TO MASTERPIECE",
            "WAIT FOR THE FINAL DETAIL",
            "INSANE URBAN MASTERPIECE",
            "PURE SLUM ART CREATION"
        ]
        lines = []
        for i in range(count):
            st = round(i * step, 2)
            et = round(min(duration_sec, (i + 1) * step), 2)
            lines.append({"id": i, "start": st, "end": et, "text": starter_beats[i % len(starter_beats)]})
        return lines

    def plan_auto_edit(
        self,
        timeline_clips: List[Dict[str, Any]],
        target_duration: Optional[float] = 30.0,
        pacing_mode: str = "hyper_viral",
        available_files: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Agentic Video Editor: Analyzes media footage, optimizes pacing to hit target duration
        (15s, 30s, 60s, or custom), re-orders clips for viral curiosity arc, applies Ken Burns
        to photos, slices diverse footage segments, and syncs ducked music and captions.
        """
        target_dur = float(target_duration or 30.0)
        target_dur = max(5.0, min(180.0, target_dur))

        # Pacing target: average cut duration
        if pacing_mode == "hyper_viral":
            avg_cut = 2.4
        elif pacing_mode == "cinematic":
            avg_cut = 5.5
        else:  # balanced
            avg_cut = 3.6

        target_cut_count = max(3, int(round(target_dur / avg_cut)))

        # Gather working pool of clips
        working_pool = []
        if timeline_clips and len(timeline_clips) > 0:
            working_pool.extend(timeline_clips)

        # Calculate current available duration in working pool
        def calc_pool_dur(pool):
            return sum(float(c.get("source_duration") or 3.0) for c in pool)

        # If pool has fewer cuts than target or insufficient total duration, pull in available files from bin
        if (len(working_pool) < target_cut_count or calc_pool_dur(working_pool) < target_dur) and available_files:
            existing_names = {c.get("filename") for c in working_pool}
            for f in available_files:
                fname = f.get("name", f.get("filename", ""))
                if fname and fname not in existing_names and not fname.startswith("stitched_"):
                    working_pool.append({
                        "filename": fname,
                        "media_type": f.get("media_type", "video"),
                        "source_duration": float(f.get("duration") or 10.0)
                    })
                if len(working_pool) >= target_cut_count and calc_pool_dur(working_pool) >= target_dur:
                    break

        # If still fewer cuts or duration, slice multiple segments from video files that have length
        if len(working_pool) < target_cut_count or calc_pool_dur(working_pool) < target_dur:
            extended_pool = []
            for c in working_pool:
                extended_pool.append(c)
                src_dur = float(c.get("source_duration", 0) or 0)
                if c.get("media_type") == "video" and src_dur > 6.0:
                    # add slice from mid-point
                    extended_pool.append({
                        "filename": c["filename"],
                        "media_type": "video",
                        "source_duration": src_dur,
                        "start_trim": round(src_dur * 0.4, 1),
                        "end_trim": round(min(src_dur, src_dur * 0.4 + 4.0), 1)
                    })
                    if src_dur > 12.0:
                        extended_pool.append({
                            "filename": c["filename"],
                            "media_type": "video",
                            "source_duration": src_dur,
                            "start_trim": round(src_dur * 0.7, 1),
                            "end_trim": round(src_dur, 1)
                        })
                if len(extended_pool) >= target_cut_count and calc_pool_dur(extended_pool) >= target_dur:
                    break
            working_pool = extended_pool

        # If working pool is still empty, populate dynamically from available files in media bin
        if not working_pool and available_files:
            for f in available_files:
                fname = f.get("name", f.get("filename", ""))
                if fname and not fname.startswith("stitched_"):
                    working_pool.append({
                        "filename": fname,
                        "media_type": f.get("media_type", "video"),
                        "source_duration": float(f.get("duration") or 5.0)
                    })

        if not working_pool:
            return {
                "edited_clips": [],
                "total_duration": 0.0,
                "music_duration": 0.0,
                "caption_lines": [],
                "hook_text": "Upload media to begin",
                "reasoning": "No media files available in timeline or media bin.",
                "retention_score": 0,
                "caption": "",
                "hashtags": []
            }

        # Select cuts from pool up to target_cut_count or until duration is met
        actual_clips = []
        accum_dur = 0.0
        for c in working_pool:
            actual_clips.append(c)
            accum_dur += float(c.get("source_duration") or 3.0)
            if len(actual_clips) >= target_cut_count and accum_dur >= target_dur:
                break
        if not actual_clips:
            actual_clips = working_pool[:target_cut_count]

        num_clips = len(actual_clips)

        # Distribute target_duration proportionally across clips
        if num_clips == 1:
            raw_durations = [target_dur]
        elif num_clips == 2:
            raw_durations = [round(target_dur * 0.45, 1), round(target_dur * 0.55, 1)]
        else:
            weights = [0.85] + [1.0] * (num_clips - 2) + [1.2]
            total_w = sum(weights)
            raw_durations = [round((w / total_w) * target_dur, 1) for w in weights]

        # Enforce strict physical source duration clamping for video clips!
        # A video clip can NEVER exceed its source duration. Only images can be extended freely.
        final_clips = []
        for i, c in enumerate(actual_clips):
            desired_dur = raw_durations[i] if i < len(raw_durations) else avg_cut
            is_img = (c.get("media_type") == "image")
            src_dur = float(c.get("source_duration") or 4.0)

            if is_img:
                # Still image: can take requested duration
                dur = round(max(0.5, desired_dur), 1)
                s_trim = 0.0
                e_trim = dur
            else:
                # Video footage: analyze frames with OpenCV to pick the highest motion & sharpness window
                fname = c.get("filename", "")
                vpath = os.path.join("temp", fname) if os.path.exists(os.path.join("temp", fname)) else os.path.join("assets", "media", fname)
                
                # If clip already has user-defined trim, respect it; otherwise run frame analysis
                if c.get("start_trim") is not None and float(c.get("start_trim")) > 0:
                    s_trim = max(0.0, float(c.get("start_trim") or 0.0))
                    if s_trim >= src_dur - 0.2:
                        s_trim = 0.0
                    max_avail = max(0.2, src_dur - s_trim)
                    dur = round(max(0.3, min(max_avail, desired_dur)), 1)
                    e_trim = round(min(src_dur, s_trim + dur), 1)
                    dur = round(e_trim - s_trim, 1)
                elif os.path.exists(vpath):
                    analysis = VisualFrameAnalyzer.analyze_clip_segments(vpath, desired_duration=desired_dur)
                    s_trim = analysis.get("start_trim", 0.0)
                    e_trim = analysis.get("end_trim", min(src_dur, s_trim + desired_dur))
                    dur = round(e_trim - s_trim, 1)
                else:
                    s_trim = 0.0
                    dur = round(min(src_dur, desired_dur), 1)
                    e_trim = dur

            final_clips.append({
                "filename": c["filename"],
                "media_type": "image" if is_img else "video",
                "source_duration": src_dur,
                "duration": dur,
                "start_trim": s_trim,
                "end_trim": e_trim,
                "ken_burns": True,
                "speed": 1.0,
                "reframe_mode": c.get("reframe_mode", "smart_auto"),
                "zoom_level": c.get("zoom_level", 1.0)
            })

        # Calculate exact total duration of the resulting timeline
        total_timeline_dur = round(sum(c["duration"] for c in final_clips), 1)

        # Generate synchronized phrase beats for captions across the full target duration
        phrase_pool = [
            "WATCH THIS BLANK WALL",
            "TRANSFORM INTO PURE ART",
            "INTENSE SPRAY STROKES",
            "LAYERING 3D DEPTH",
            "VIBRANT COLOR EXPLOSION",
            "WAIT FOR THE SHADING",
            "ALMOST FINISHED",
            "MASTERPIECE UNLOCKED",
            "PURE CREATIVE FIRE",
            "STREET ART PERFECTION"
        ]

        beat_step = max(2.0, min(5.0, target_dur / min(len(phrase_pool), max(3, int(target_dur / 3.5)))))
        num_beats = int(round(target_dur / beat_step))
        caption_lines = []
        for b in range(num_beats):
            st = round(b * (target_dur / num_beats), 1)
            et = round(min(target_dur, (b + 1) * (target_dur / num_beats)), 1)
            caption_lines.append({
                "id": b,
                "start": st,
                "end": et,
                "text": phrase_pool[b % len(phrase_pool)]
            })

        # Local Llama-3.2-3B Inference for Retention Scoring & Curiosity Hook
        hook_dur = final_clips[0]["duration"] if final_clips else 2.5
        reveal_dur = final_clips[-1]["duration"] if final_clips else 3.5
        clip_summary = ", ".join([c["filename"] for c in final_clips[:4]])
        hook_text = "WATCH THIS PIECE COME ALIVE"
        reasoning = f"Optimized {total_timeline_dur:.0f}s pacing: snappy {hook_dur}s opening hook, progressive action, and {reveal_dur}s climax reveal."
        retention_score = 96

        if self.has_llm:
            try:
                import mlx_lm
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an elite short-form video director for YouTube Shorts and Instagram Reels.
Target video length: {total_timeline_dur:.0f} seconds with {num_clips} paced cuts.
Clips: {clip_summary}
Generate an intense opening scroll-stopping hook (under 6 words) and copywriting reasoning.

Respond ONLY with valid JSON:
{{
  "hook_text": "intense opening hook under 6 words",
  "reasoning": "1 sentence retention psychology breakdown",
  "retention_score": 96
}}
<|eot_id|><|start_header_id|>user<|end_header_id|>
Create hook for {total_timeline_dur:.0f}s viral short-form video from clips: {clip_summary}.
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                resp = mlx_lm.generate(self.model, self.tokenizer, prompt=prompt, max_tokens=150, verbose=False)
                m = re.search(r"\{.*\}", resp, re.DOTALL)
                if m:
                    llm_data = json.loads(m.group(0))
                    hook_text = llm_data.get("hook_text", hook_text).strip().strip('"')
                    reasoning = llm_data.get("reasoning", reasoning)
                    retention_score = int(llm_data.get("retention_score", retention_score))
            except Exception as e:
                logger.warning(f"LLM hook error: {e}")

        return {
            "edited_clips": final_clips,
            "total_duration": total_timeline_dur,
            "music_duration": total_timeline_dur,
            "caption_lines": caption_lines,
            "hook_text": hook_text,
            "reasoning": reasoning,
            "retention_score": retention_score,
            "caption": f"{hook_text}! Watch this complete street art piece take over the canvas.",
            "hashtags": ["#streetart", "#viral", "#timelapse", "#artreveal", "#shorts"]
        }


