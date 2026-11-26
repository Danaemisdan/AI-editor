---
name: viral-video-director
description: Complete professional runbook for creating viral 9:16 vertical short-form videos with cinema reframing, high-retention pacing curves, Hormozi kinetic typography, broadcast audio ducking, and retina brand watermarking.
---

# Viral Video Director Skill

This skill provides an end-to-end production framework for assembling, styling, and rendering viral 9:16 vertical short-form videos (TikTok, YouTube Shorts, Instagram Reels) that achieve 90+ retention scores.

---

## 1. 9:16 Vertical Reframing Rules

Horizontal 16:9 or 4:3 footage must never be subjected to blind center crops. Blind cropping cuts off key focal subjects, chopping heads, tools, or art canvasses.

### Two Standard Reframing Strategies:
1. **Portrait Subject Crop (When a single human or object is clearly identified)**:
   - Identify the horizontal bounding region of the subject.
   - For an artist speaking or painting, crop a 9:16 window around their coordinates (for example, `crop=608:1080:240:0,scale=1080:1920,setsar=1`).
   - Keep the subject eye line in the upper third of the vertical frame.

2. **Ambient Gaussian Blur Pillarbox (For wide action, landscapes, and timelapses)**:
   - When the action spans the entire horizontal canvas (such as a wide mural or landscape), do not crop the sides.
   - Split the video into background and foreground:
     - Background: Scaled to fill 1080x1920, cropped, blurred with Gaussian blur (`boxblur=25:12`), and dimmed (`eq=brightness=-0.08`).
     - Foreground: Scaled to fit within 1080x1920 preserving aspect ratio (`scale=1080:1920:force_original_aspect_ratio=decrease`).
     - Overlay foreground centered on background: `overlay=(W-w)/2:(H-h)/2`.
   - Result: 100% of wide visual context preserved with modern social-first aesthetic.

---

## 2. High-Retention Viral Pacing Curve (15-20 Seconds)

A viral short follows an intentional psychological arc:

| Time | Story Phase | Visual Strategy | Caption & Audio Cue |
|---|---|---|---|
| **0.0 - 3.5s** | **The Hook** | High-energy human subject or question; direct eye contact, rapid movement. | Bold punch hook; music begins immediately with sharp riser. |
| **3.5 - 7.5s** | **Rapid Action** | High-speed timelapse or rapid transformation; color saturation explodes. | Dynamic action words; music beat drops. |
| **7.5 - 12.0s** | **Craft & Detail** | Macro close-ups, stencil layering, wildstyle line work, high texture. | Value-building captions; rhythmic edit pacing. |
| **12.0 - 16.5s** | **The Grand Reveal** | Sweeping wide panoramic shot of completed masterpiece; camera sweep. | Climax text; music auto-fades smoothly. |

---

## 3. Kinetic Typography (Hormozi / MrBeast Style)

Captions are essential because over 70% of mobile users watch with muted or low audio.

### Subtitle Rules:
- **Font**: Heavy, punchy sans-serif (Impact, Arial Black, Montserrat ExtraBold, Bebas Neue).
- **Size**: 48px to 54px rendered on 1080x1920 canvas.
- **Word Chunking**: Maximum 3 to 5 words per frame. Single words pop on key beats.
- **Color Accent**: High contrast base (pure white `&H00FFFFFF`) with vivid yellow active word pop (`&H0000E6FF`) or neon cyan (`&H00FFFF00`).
- **Border & Shadow**: 4.0px pure black outline (`&H00000000`) with soft shadow to ensure legibility against any background.
- **Safe Zones**:
  - Top Zone: 260px from top margin (above default UI elements).
  - Bottom Zone: 280px from bottom margin (above caption descriptions and like buttons).

---

## 4. Audio Engineering & Auto-Ducking

- **Music Volume**: Background music rendered at -18dB to -20dB relative to primary speech.
- **Speech Priority**: Automatic ducking drops music by 12dB to 18dB whenever dialogue is detected.
- **Smooth Fades**: 0.35s fade-in at the start; 0.5s fade-out at the timeline boundary.
- **Multi-Clip Audio Consistency**: Ensure all silent clips contain normalized stereo silence (`anullsrc`) to prevent desync during concatenation.

---

## 5. Retina Brand Watermark & Identity

- **Resolution**: 560x140 @2x Retina PNG with transparent background.
- **Design**: Modern dark obsidian pill (`rgba(16, 16, 20, 0.88)`), subtle neon cyan or gold stroke, uppercase typography (`SLUM ART`), and stencil emblem.
- **Placement**: Top-right corner at `overlay=W-w-36:44` with 92% opacity (`aa=0.92`), scaled to 280px display width.

---

## 6. Multi-Clip Timeline Protection

When rendering an edited multi-clip timeline:
- Never apply automatic silence removal on clips that were already deliberately placed and trimmed on the timeline.
- Silence removal should only run on single raw unedited source files, never on multi-clip sequences containing intentional B-roll, reveals, or timelapse visuals.
