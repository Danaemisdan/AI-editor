# 🚀 Slum Art Viral Automation Suite

A unified, full-stack production engine and phone farm control center designed for high-retention short-form video creation and autonomous multi-platform distribution.

```
                      ┌────────────────────────────────────────────────────────┐
                      │    Slum Art All-In-One Web Control Center (Port 8000)  │
                      └───────────────────────────┬────────────────────────────┘
                                                  │
                 ┌────────────────────────────────┴────────────────────────────────┐
                 ▼                                                                 ▼
┌─────────────────────────────────────────┐                     ┌─────────────────────────────────────────┐
│     TAB 1: LOCAL AI VIDEO STUDIO        │                     │       TAB 2: 1000+ PHONE FARM FLEET     │
├─────────────────────────────────────────┤                     ├─────────────────────────────────────────┤
│ • 🧠 Teach AI a Style (From Reference)  │                     │ • 📸 Instagram: Reels, Feed, Story, DM  │
│ • ✂️ One-Click Auto-Edit (Whisper/Cuts) │ ── Push to Farm ──> │ • 💬 WhatsApp: Direct Chats & Status    │
│ • 📱 9:16 In-Browser Video Player       │                     │ • 𝕏 Twitter / X: Tweets & DMs           │
│ • 🚀 Viral Trend Scout (Velocity/Hours) │                     │ • 💼 LinkedIn: Posts & Media Shares     │
│ • 🖥️ 100% Offline (Low-Spec CPU Friendly│                     │ • ▶️ YouTube: Shorts & Community        │
└─────────────────────────────────────────┘                     └─────────────────────────────────────────┘
```

---

## ⚡ Quick Launch: All-in-One Web UI

To launch the complete visual studio and phone farm controller:
```bash
python3 main.py web
```
Open **`http://localhost:8000/`** in your browser.

---

## 🌟 Key Capabilities

### Automation 1: Viral Scout & AI Style Video Editor
1. **Viral Video Discovery (`viral_scout`)**:
   - Searches **YouTube Shorts** and **Instagram Reels** for your niche (`#streetart`, `#slumart`, etc.).
   - Computes **Viral Velocity Ratio (VVR)**:
     $$VVR = \frac{\text{Views}}{(\text{Hours Since Upload})^{1.2}}$$
     Identifies videos currently in algorithmic breakout mode rather than just old viral hits.
   - Calculates statistical **peak posting windows** (best days of the week & peak hours).
2. **AI Style Editor (`video_editor`)**:
   - **Silence & Hesitation Killer**: Auto-detects audio silence below `-32dB` and removes pauses (`>0.35s`), creating rapid-fire viral pacing.
   - **Sub-Second Word Transcription**: Uses local `faster-whisper` for timestamped word extraction.
   - **Viral Hook Analyzer**: Scores sentences based on curiosity gap and power keywords; pinpoints the optimal 0-3 second hook.
   - **Dynamic Hormozi-Style Subtitles**: Generates high-impact `.ass` subtitles with active yellow word highlighting and bold black outlines.
   - **9:16 Vertical Reframing & Dopamine Zooms**: Reframes landscape/portrait into crisp 1080x1920 with alternating 1.16x punch zooms every 4 seconds to maintain retention.

---

### Automation 2: Autonomous Android Phone Social Media Poster (`phone_poster`)
1. **Direct Hardware Control**:
   - Uses native **Android Debug Bridge (ADB)** to control your physical Android phone (USB or Wireless).
   - Operates the **real official Instagram and YouTube mobile apps**.
   - **Zero API Risk**: Completely bypasses private API restrictions and token limits; your account posts with authentic device fingerprints and residential IP.
2. **Instant Media Ingestion**:
   - Pushes rendered video directly to phone storage (`/sdcard/Movies/SlumArt/`).
   - Fires `android.intent.action.MEDIA_SCANNER_SCAN_FILE` so the video instantly appears as the **#1 newest item** in gallery pickers.
3. **End-to-End Hands-Free Posting**:
   - Automatically navigates into Reels / Shorts creation.
   - Selects the fresh video, progresses through the edit preview.
   - Inputs AI-generated viral captions and hashtags directly into the text fields.
   - Hits "Share" / "Upload" and logs a verification screenshot.

---

## 🛠️ Quick Start

### 1. Requirements & Setup
All core tools (`ffmpeg`, `adb`, `python3`, `faster-whisper`, `yt-dlp`) are already installed on your Mac.

To verify your environment:
```bash
python3 main.py --help
```

---

### 2. Connect Your Android Phone

1. **Enable Developer Options**: Go to your phone's **Settings > About Phone** and tap **Build Number** 7 times.
2. **Enable USB Debugging**: Go to **Settings > System > Developer Options** and enable **USB Debugging** (and **USB Debugging (Security settings)** if on Xiaomi/MIUI/HyperOS/OnePlus).
3. **Connect via USB**: Plug your phone into your Mac. Tap **"Always allow from this computer"** on your phone screen.
4. **Verify connection**:
   ```bash
   adb devices
   ```
   *(Your device serial will show with status `device`).*

> **Optional: Wireless Mode (No Cable Needed)**:
> 1. Plug in once via USB and run: `adb tcpip 5555`
> 2. Unplug the cable, find your phone's Wi-Fi IP address (e.g. `192.168.1.50`), and run:
>    ```bash
>    adb connect 192.168.1.50:5555
>    ```

---

## 💻 CLI Usage

### A. Teach the Local AI a Viral Style (From Reference Videos)
Feed the AI any viral video whose editing style you admire (Hormozi, MrBeast, or top street art shorts):
```bash
python3 main.py learn -i /path/to/reference_viral_video.mp4 --name hyper_viral
```
- Extracts cut cadence (Average Shot Length), speech velocity (WPM), pause tolerance, and subtitle rhythm.
- Saves a reusable profile to `styles/hyper_viral.json`.

---

### B. Edit Any Raw Video Using a Learned Style (100% Local AI)
Pass any raw footage and apply your learned style profile:
```bash
python3 main.py edit -i /path/to/raw_footage.mp4 --style hyper_viral
```
- Cuts pauses and dead air using C-level FFmpeg filters.
- Runs local quantized `faster-whisper` (`tiny` / `base` in `int8`) with <150MB RAM footprint.
- Pinpoints the golden hook using zero-overhead local NLP heuristics.
- Burns dynamic animated subtitles and 9:16 dopamine punch-in zooms.
- Auto-tunes encoding threads so older dual/quad-core CPUs never overheat or freeze.

---

### C. Scout Viral Trends & Best Posting Times
Scrape YouTube Shorts & Instagram Reels to see what is currently exploding in the genre:
```bash
python3 main.py scout
```
- Analyzes breakout videos, velocity per hour, and optimal upload schedule.
- Output report is saved to `output/viral_intelligence_report.json`.

---

### B. Edit Any Raw Video into a High-Retention Short
Pass any raw video file (horizontal or vertical, with pauses or long takes):
```bash
python3 main.py edit -i /path/to/your/raw_video.mp4
```
- Cuts dead air and pauses.
- Transcribes speech and locates the best hook.
- Burns dynamic Hormozi animated subtitles.
- Reframes to 1080x1920 with punch zooms and color enhancement.
- Output video and metadata saved to `output/<name>_viral.mp4` and `output/<name>_meta.json`.

---

### C. Post Directly to Phone (Instagram & YouTube Shorts)
Post using the generated metadata package:
```bash
python3 main.py post --meta output/your_video_meta.json
```
Or post an arbitrary video directly with custom caption:
```bash
python3 main.py post --video output/sample_video.mp4 --caption "Turning this wall into 3D art! 🎨" --tags "#streetart #viral #shorts"
```

---

### D. Full Autopilot Mode (Scout ➔ Edit ➔ Post)
Run the entire loop from a single command:
```bash
python3 main.py autopilot -i /path/to/raw_video.mp4
```

---

## 🌐 1,000+ Device Cloud Phone Farm (`fleet_manager/`)

Want to scale beyond 1 phone to **hundreds or thousands of phones** controlled from one PC without cables?

See the full architectural guide in [FLEET_FARM_ARCHITECTURE.md](file:///Users/sanjeevn/Downloads/Slum%20Art%20automation/FLEET_FARM_ARCHITECTURE.md).

1. **Launch the Fleet WebSocket Hub**:
   ```bash
   python3 fleet_cli.py start-server --port 8000
   ```
2. **Access Live Web Dashboard**:
   Open `http://localhost:8000/` in your browser.
3. **Install the SlumArt Fleet Agent APK**:
   Source code ready in [`android_agent/`](file:///Users/sanjeevn/Downloads/Slum%20Art%20automation/android_agent).
4. **Broadcast Posts to 1,000 Phones at Once**:
   ```bash
   python3 fleet_cli.py dispatch --all \
     --action post_reel \
     --video sample_test_viral.mp4 \
     --caption "Mass viral art release! 🎨"
   ```

---

## ⚙️ Configuration (`config.yaml`)

You can customize all editing thresholds and platform behaviors in [config.yaml](file:///Users/sanjeevn/Downloads/Slum%20Art%20automation/config.yaml):
- `silence_threshold_db`: Sensitivity of pause cuts (default `-32dB`).
- `min_silence_duration`: Minimum pause length to cut (default `0.35s`).
- `punch_in_interval_sec`: How frequently the camera zooms in to reset attention span (default `4.0s`).
- `words_per_batch`: Words per subtitle screen (default `2`).
- `platforms`: Enable or disable Instagram or YouTube posting individually.

---

## 📁 Repository Structure

```
Slum Art automation/
├── config.yaml                     # Master settings
├── main.py                         # Master CLI orchestrator
├── README.md                       # Comprehensive guide
├── requirements.txt                # Python dependencies
├── viral_scout/                    # MODULE 1: Research & Metrics
│   ├── viral_metrics.py            # Viral Velocity & timing distribution
│   ├── youtube_scout.py            # YouTube Shorts scraper
│   ├── instagram_scout.py          # Instagram Reels discovery
│   └── __init__.py                 # Scout orchestrator
├── video_editor/                   # MODULE 1: AI Video Studio
│   ├── silence_remover.py          # Dead air jump-cut engine
│   ├── audio_transcriber.py        # faster-whisper word timestamps
│   ├── hook_detector.py            # AI hook score & caption generator
│   ├── subtitle_generator.py       # Hormozi animated ASS subtitles
│   ├── style_engine.py             # 9:16 reframing, zooms, color grading
│   └── editor_pipeline.py          # Full studio pipeline
└── phone_poster/                   # MODULE 2: Autonomous Android Agent
    ├── adb_controller.py           # Native ADB UI Automator bridge
    ├── media_sync.py               # MediaStore silent injection
    ├── instagram_agent.py          # Instagram Reels poster
    ├── youtube_agent.py            # YouTube Shorts poster
    └── poster_orchestrator.py      # Cross-platform dispatcher
```
