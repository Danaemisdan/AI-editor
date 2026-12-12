---
name: pro-video-editor
description: Professional NLE video editor runbook covering viral retention curves, transition psychology, FFmpeg xfade filter graphs, acoustic SFX pairing, Hormozi kinetic typography, J/L-cuts, broadcast audio ducking, and target-aware 9:16 reframing.
---

# Professional Video Editor Runbook & Agent Skill

This skill equips autonomous agents with the technical and psychological principles of broadcast-grade non-linear video editing (NLE) tailored for high-retention vertical short-form platforms (TikTok, Instagram Reels, YouTube Shorts).

---

## 1. The High-Retention Storytelling Arc (15s to 60s)

A video that stops the feed scroll must adhere to an intentional dopamine curve:

| Timeline Segment | Narrative Function | Visual Strategy | Acoustic & SFX Treatment |
|---|---|---|---|
| **0.0s - 2.5s** | **The Hook (Scroll-Stopper)** | Extreme close-up of spray nozzle burst, high motion velocity, or curious artist eye-line. No slow intros or logos. | Instant sound entry (no silence). Crisp riser or fast whoosh paired with vocal hook. |
| **2.5s - 7.0s** | **Rapid Escalation** | 1.8s - 2.5s cuts. Alternating between wide wall perspective and hyper-detailed stencil action. | Bass drop / 808 thud on first major cut. High-tempo background beat engages. |
| **7.0s - 12.0s** | **Craft & Suspense** | Medium close-ups, dynamic 1.15x zooms on intricate line work. Curiosity building: "How will this turn out?" | Subtle audio ducking (-16dB) under spoken explanations or rhythmic graffiti foley. |
| **12.0s - 16.5s** | **The Climax & Reveal** | Smooth wide panoramic sweep of the finished wall art with clean depth and color saturation. | Flash white (`fadewhite`) or whip pan into reveal paired with Sub Boom Impact (`sub_boom_impact`). |
| **Outro (Last 1.5s)** | **Seamless Loop / CTA** | Final frame composition matches the color or motion of frame 1 to encourage infinite repeat viewing loops. | Beat tails smoothly without sudden abrupt cutoff. |

---

## 2. Transition Theory & Psychological Impact

Transitions must never be applied arbitrarily. Every transition communicates meaning to the viewer's subconscious:

### Transition Matrix

1. **Straight Cut (`cut`)**:
   - **Meaning**: Immediate continuation of action, high realism, documentary pacing.
   - **Usage**: Between angles of the same continuous painting sequence.
   - **Duration**: 0.0s (instantaneous).

2. **Cross Dissolve (`fade`)**:
   - **Meaning**: Passage of time, emotional connection, transformation.
   - **Usage**: Between early chalk sketch and intermediate shaded mural.
   - **Duration**: 0.45s - 0.60s.
   - **SFX**: None or subtle ambient air chime.

3. **Whip Pan Left / Right (`slideleft` / `slideright`)**:
   - **Meaning**: High kinetic displacement, energetic change of setting or angle.
   - **Usage**: Switching from artist profile to fresh wall canvas.
   - **Duration**: 0.25s - 0.35s.
   - **SFX**: Must pair with `whip_pan_swish.mp3` or `whoosh_fast.mp3`.

4. **Zoom Push In (`zoomin`)**:
   - **Meaning**: Focusing viewer attention onto critical detail or dramatic focal point.
   - **Usage**: Punching in from full wall view to spray can tip or stencil edge.
   - **Duration**: 0.25s - 0.35s.
   - **SFX**: `whoosh_fast.mp3` or `clean_ui_click.mp3`.

5. **Flash White (`fadewhite`)**:
   - **Meaning**: Sudden realization, overexposure burst, climactic impact.
   - **Usage**: Landing the final completed mural reveal or color highlight drop.
   - **Duration**: 0.20s - 0.30s.
   - **SFX**: `camera_shutter_snap.mp3` or high-pass sweep.

6. **Dip to Black (`fadeblack`)**:
   - **Meaning**: Chapter division, dramatic breath, scene transition.
   - **Usage**: Separating daytime painting preparation from night illuminated showcase.
   - **Duration**: 0.50s - 0.70s.
   - **SFX**: Deep `sub_boom_impact.mp3`.

7. **Glitch Pixelize (`pixelize`)**:
   - **Meaning**: Raw urban digital edge, graffiti subversion, cyber aesthetic.
   - **Usage**: Phonk, drift, dark street, and underground hip-hop sequences.
   - **Duration**: 0.30s - 0.40s.
   - **SFX**: `vinyl_scratch_stop.mp3` or tape stutter.

---

## 3. FFmpeg Transition Rendering Pipeline

### Filter Graph Specification
When joining normalized 1080x1920 30fps clips with `xfade` and `acrossfade`:

```bash
# Two clips: Clip 0 (duration D0) and Clip 1 (duration D1) with transition duration T
offset = D0 - T
[0:v][1:v]xfade=transition=slideleft:duration=T:offset=offset[v01];
[0:a][1:a]acrossfade=d=T[a01]
```

### Safety Rules:
1. **Transition Duration Guard**: Transition duration $T$ must never exceed 45% of the shortest adjacent clip:
   $$T \le 0.45 \times \min(D_i, D_{i+1})$$
2. **Audio Sync**: All input clips must possess matching 44.1kHz stereo tracks. Silent clips must be normalized with `anullsrc=channel_layout=stereo:sample_rate=44100` before xfade stitching.
3. **Concat Fallback**: If all transition requests in a timeline are `cut`, bypass filter graphs and execute the `concat` demuxer with `-c copy` for instantaneous zero-loss rendering.

---

## 4. Hormozi Kinetic Typography Rules

Over 70% of viewers browse social feeds with volume muted. Kinetic captions act as the visual narrator.

1. **Font Hierarchy**:
   - Primary: Heavy, condensed sans-serif (Impact, Arial Black, Montserrat ExtraBold, Bebas Neue).
   - Character Spacing: Tight kerning, uppercase text.
2. **Word Chunking**:
   - 2 to 4 words visible simultaneously. Single words pop on key vocal emphasis.
3. **Color Coding**:
   - Base text: Pure white (`#FFFFFF`) with 4px pure black outline (`#000000`) and soft drop shadow.
   - Active highlight word: Vivid Electric Yellow (`#00E6FF` in ASS BGR / `#FFE600` in RGB) or Neon Cyan.
4. **Placement Safe Zones**:
   - Avoid bottom 280px (Instagram caption overlay, TikTok UI buttons).
   - Avoid top 260px (Story bars, search bar).
   - Ideal zone: Vertical center-lower quadrant ($Y = 1250px$ to $1450px$ on a 1920px canvas).

---

## 5. Broadcast Audio Engineering Standards

1. **Voice Priority & Loudness**:
   - Dialogue centered at -6dB True Peak.
   - Target overall loudness: -14 LUFS (standard for mobile short-form).
2. **Intelligent Auto-Ducking**:
   - Background music normally rests at -18dB relative to full scale.
   - When human speech is detected, sidechain compression attenuates background music by an additional 12dB to 16dB with a 0.15s attack and 0.40s release.
3. **Sound Effect Integration**:
   - Transition whooshes mixed at -10dB to -12dB.
   - Sub bass impacts mixed at -6dB with high-pass filter below 35Hz to prevent mobile speaker distortion.

---

## 6. Multi-Clip Timeline Editing Guidelines

1. **Pre-Trimmed Preservation**: Never apply blind silence removal or auto-jump cuts to timelines where the user or AI has already positioned intentional clips. Jump cuts destroy deliberate visual pacing and art reveals.
2. **Media Bin Sourcing**: If clips on the timeline are shorter than the user's target duration, automatically smart-fill with high-motion clips from the media bin.
3. **Brand Watermarks**: Watermarks must remain unobtrusive (top-right corner, 90% opacity, 280px width) and must never occlude the central subject action.
