---
name: svg-reality-animator
description: Reality-grounded multi-beat SVG drawing, volumetric cel shading, and frame-by-frame keyframe video animation skill for the CineCut Qwen2.5-1.5B SVG Harness.
---

# SVG Reality Animator Skill

Use this skill whenever extending, prompting, or debugging `video_editor/qwen_svg_engine.py` and the standalone `Qwen-SVG AI Motion Graphics` studio template (`tpl_qwen_svg_studio`).

## 1. Reality Context Retrieval Before Drawing
Never let the local 1.5B LLM invent facts blindly from a short prompt. Always ground planning in real-world context first:
1. Extract meaningful nouns/actions from the user prompt (`_meaningful_tokens`).
2. Query live **Wikipedia Summary Extract** (`_fetch_wikipedia_reality_context`) for both the subject and activity (e.g., `"Biryani"` reveals basmati rice layering, saffron, marinated chicken, sealed handi/dum cooking, and raita; `"Family Guy"` resolves lead character `"Peter Griffin"`).
3. Pass that real-world summary directly into `_decompose_storyboard_plan` so the 1.5B director understands *what objects look like*, *what environment/props belong in reality*, and *what physical causal steps happen over time*.

## 2. Directional Lighting, Form & Volumetric Cel Shading
Flat solid blobs break realism. Every traced raster or geometric vector layer MUST follow studio 3-tone cel lighting:
1. **Contact Ground Anchor**: Place an elliptical ambient-occlusion shadow (`#09090b`, blurred via `softGlow`, `opacity ~ 0.36`) directly under the subject's base or plate bottom so characters never float in mid-air.
2. **Directional Core Shadow & Rim Highlight**:
   - Key light comes from upper-left (`x1="15%" y1="10%"` -> `x2="85%" y2="95%"`).
   - Overlay a clipped/softened specular rim highlight strip + bottom-right shade gradient inside `#focal-art` to give cylindrical 3D depth to faces, pots, and food.
3. **Smooth Ink Contours**:
   - Convert sharp polyline polygon strokes (`L x y`) into quadratic Bézier curves (`Q cx cy mx my`) so inked outlines look organic and hand-drawn.
   - Use bold dark ink outlines on cartoon cutouts (`#09090b`) and restrained dark warm ink at `stroke-opacity="0.35"` on raster food/scene photos to preserve appetizing texture.

## 3. Physics & Environmental Effects Layer
Match physical phenomena to the real-world scene context:
- **`steam_heat`** (hot food, cooking, coffee, biryani, soup, pancakes): Animated upward-drifting translucent Bézier vapor ribbons (`stroke-linecap="round"`, alternating phase delays) rising from the dish top.
- **`sizzle_sparks`** (frying, grill, spices, fire, action impact): Rising warm golden/ember sparks with parabolic drift and opacity decay.
- **`syrup_glaze`** (pancakes, dessert, glossy metal): Slow diagonal specular light sweep across the foreground plane.
- **`rain_streaks`** (storm, night, noir city, chase): Parallax angled raindrops + subtle elliptical puddle ripples on the ground plane.
- **`speed_lines`** (anime, action, running, fight): Radial action streaks expanding subtly around the subject perimeter.

## 4. Sequential Causality & Multi-Beat Frame Animation
A video is NOT one static image zoomed by FFmpeg. Break any prompt + duration into sequential causal beats:
1. **Chronological Beats (2–4 beats)**:
   - *Process / Cooking prompts* (e.g., `"Making chicken biriyani"`):
     - Beat 1: Spiced Chicken Marinade / Preparation (`stir_simmer` / prep motion + warm glaze)
     - Beat 2: Cooking Pot / Sealed Dum Heat (`steam_heat` rising ribbons + simmer bounce)
     - Beat 3: Final Steaming Biryani Plated (`zoom_reveal` + rising aromatic steam + cast glow)
   - *Character + Action / Eating prompts* (e.g., `"Family guy eating pancakes"`):
     - Beat 1: Establish Character & Hot Food on Table (`breath_tilt` + `steam_heat` + `syrup_glaze`)
     - Beat 2: Active Action Beat (`lift_bite` — forward lean toward plate, rhythmic chew/arm arc, plate highlight)
     - Beat 3: Reaction / Closing Beat (`happy_bounce` + warm spotlight climax)
2. **Anatomical Anchoring & Continuous Per-Frame Capture**:
   - Animate `#subject-rig` with `transform-origin` anchored at base/hips (`50% 88%`) and `#prop-rig` anchored at the table contact point so articulated sways, leans, and sizzle vibrations run smoothly at every `window.__seek(t_sec)` timestamp rendered through Chromium -> 24fps H.264 MP4 with `xfade` beat transitions.
