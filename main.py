#!/usr/bin/env python3
"""
Slum Art Automation Master Suite
Integrates:
1. Viral Intelligence Scout (YouTube Shorts & Instagram Reels discovery)
2. AI Style Video Editor (Local AI, runs on low-spec hardware, learns styles from reference videos)
3. Autonomous Android Poster (ADB & Multi-Platform Fleet Farm Controller)
"""

import os
import sys

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

_vault_bin = os.path.join(ROOT_DIR, "engine_core.bin")
if os.path.isfile(_vault_bin):
    try:
        from boot_vault import install_encrypted_import_hook
    except ImportError:
        from fleet_manager.crypto_vault import install_encrypted_import_hook
    install_encrypted_import_hook(_vault_bin)

try:
    from video_editor.runtime_paths import configure_bundled_ai_environment
    configure_bundled_ai_environment(ROOT_DIR)
except Exception:
    pass

import yaml
import json
import argparse
from typing import Dict, Any

from video_editor import VideoEditorPipeline, StyleLearner, HardwareOptimizer
from phone_poster import PosterOrchestrator, ADBController

def load_config(config_path: str = "config.yaml") -> Dict[str, Any]:
    if not os.path.exists(config_path):
        return {}
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def cmd_learn(config: Dict[str, Any], args):
    """Learns editing style DNA from a viral reference video."""
    print("=" * 65)
    print("🧠 TEACHING LOCAL AI: LEARNING VIRAL EDITING STYLE")
    print("=" * 65)
    if not args.input or not os.path.exists(args.input):
        print(f"Error: Reference video not found at '{args.input}'")
        sys.exit(1)

    style_name = args.name or "custom_viral"
    learner = StyleLearner()
    profile = learner.learn_style_from_video(args.input, style_name)

    print("\n--- 📊 LEARNED STYLE METRICS ---")
    m = profile["derived_metrics"]
    print(f"Pacing: {m['words_per_minute']} Words-Per-Minute")
    print(f"Cut Rhythm: Cuts every {m['average_shot_length_sec']}s (Average Shot Length)")
    print(f"Pause Tolerance: {m['average_pause_sec']}s")
    print(f"\nTo apply this style to any raw footage, run:")
    print(f"  python3 main.py edit -i raw_footage.mp4 --style {style_name}")

def cmd_scout(config: Dict[str, Any], args):
    """Runs viral trend scouting across YouTube Shorts & Instagram Reels."""
    print("=" * 65)
    print("🚀 RUNNING VIRAL INTELLIGENCE SCOUT")
    print("=" * 65)
    from viral_scout import ViralScoutOrchestrator
    scout = ViralScoutOrchestrator(config)
    report = scout.run_full_scout()

    print(f"\nAnalyzed {report['total_analyzed']} viral videos.")
    print("\n--- 📈 TOP BREAKOUT VIRAL PERFORMERS ---")
    for idx, v in enumerate(report["top_viral_performers"][:5], 1):
        print(f"[{idx}] {v.get('title')[:45]}...")
        print(f"    Platform: {v.get('platform')} | Views: {v.get('views'):,} | Velocity: {v.get('viral_velocity')} views/hr")
        print(f"    URL: {v.get('url')}")

    print("\n--- ⏰ OPTIMAL POSTING SCHEDULE ---")
    opt = report["optimal_posting_times"]
    print(f"Best Days: {', '.join(opt.get('best_days', []))}")
    print(f"Peak Hours: {', '.join(opt.get('best_hours_utc', []))}")

    out_file = "output/viral_intelligence_report.json"
    os.makedirs("output", exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nFull viral report saved to: {out_file}")

def cmd_edit(config: Dict[str, Any], args):
    """Edits raw video into a high-retention 9:16 short using local AI."""
    print("=" * 65)
    print("🎬 RUNNING LOCAL AI VIRAL VIDEO EDITOR")
    print("=" * 65)
    if not args.input or not os.path.exists(args.input):
        print(f"Error: Input video not found at '{args.input}'")
        sys.exit(1)

    hw = HardwareOptimizer.get_hardware_profile()
    print(f"🖥️ Hardware Tier: {hw['hardware_tier'].upper()} (Whisper: {hw['whisper_model']} / int8, Threads: {hw['max_threads']})")

    editor = VideoEditorPipeline(config, style_name=args.style)
    result = editor.process_video(args.input)

    print("\n--- 🎯 EDITING COMPLETE ---")
    print(f"Viral Video: {result['video_path']}")
    print(f"Generated Hook: {result['hook_text']}")
    print(f"Caption: {result['caption']}")
    print(f"Hashtags: {' '.join(result['hashtags'])}")

def cmd_post(config: Dict[str, Any], args):
    """Posts video to physical Android phone via ADB."""
    print("=" * 65)
    print("📱 RUNNING AUTONOMOUS ANDROID POSTER")
    print("=" * 65)
    poster = PosterOrchestrator(config)

    status = poster.check_phone_status()
    if not status["connected"]:
        print("\n❌ No Android phone detected via ADB.")
        print("Connect your phone via USB or Wi-Fi (adb connect <ip>:5555).")
        return

    print(f"Connected Device: {status['serial']}")

    if args.meta and os.path.exists(args.meta):
        results = poster.publish_from_metadata(args.meta)
    elif args.video and os.path.exists(args.video):
        caption = args.caption or "Watch till the end! 🎨"
        tags = args.tags.split() if args.tags else ["#art", "#shorts", "#viral"]
        results = poster.publish_video(args.video, caption, tags)
    else:
        print("Error: Specify either --video <path> or --meta <meta_json_path>")
        return

    print("\n--- 📊 POSTING RESULTS ---")
    for plat, ok in results.items():
        print(f"{'✅' if ok else '❌'} {plat.capitalize()}: {'Posted' if ok else 'Failed'}")

def cmd_web(config: Dict[str, Any], args):
    """Launches the CineCut AI Studio Web Server."""
    import uvicorn
    port = args.port or 8000
    print("=" * 65)
    print("LAUNCHING CINECUT AI STUDIO - TEMPLATE & MOVIE REVIEW ENGINE")
    print("=" * 65)
    print(f"Open in your browser: http://localhost:{port}/")
    print("  - Multilingual Templates: Telugu, Hindi, Tamil & English")
    print("  - Movie Review + Trolls: Auto Trailer Sync, BG Removal & 60s Cuts")
    print("=" * 65 + "\n")
    uvicorn.run("fleet_manager.server:app", host=args.host or "0.0.0.0", port=port, log_level="info")


def cmd_admin(args):
    """Launches the Isolated Owner Admin Console on its own dedicated port."""
    import threading
    import time
    import webbrowser
    import uvicorn
    from fleet_manager.admin_licensing import get_current_admin_code_for_banner

    port = args.port or 8002
    code = get_current_admin_code_for_banner()
    url = f"http://127.0.0.1:{port}/"
    print("=" * 65)
    print("CINECUT OWNER ADMIN CONSOLE (ISOLATED FROM STUDIO APP)")
    print("=" * 65)
    print(f"Admin URL:           {url}")
    print(f"Single-Use 10-Digit: {code}")
    print("(Code auto-rotates after every login; saved in admin/admin_current_code.txt)")
    print("=" * 65 + "\n")

    if not getattr(args, "no_browser", False):
        def _open():
            time.sleep(1.2)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run("fleet_manager.admin_server:app", host=args.host or "127.0.0.1", port=port, log_level="info")

def main():
    parser = argparse.ArgumentParser(description="CineCut AI Studio Suite")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # web ui
    p_web = subparsers.add_parser("web", help="Launch the All-in-One Web Control Center UI")
    p_web.add_argument("--port", "-p", type=int, default=8000, help="Port to run on (default 8000)")
    p_web.add_argument("--host", default="0.0.0.0", help="Host interface (default 0.0.0.0)")

    # isolated owner admin console
    p_adm = subparsers.add_parser("admin", help="Launch the standalone Owner Admin Console (separate from buyer app)")
    p_adm.add_argument("--port", "-p", type=int, default=8002, help="Admin port to run on (default 8002)")
    p_adm.add_argument("--host", default="127.0.0.1", help="Host interface (default 127.0.0.1)")
    p_adm.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")

    # learn style
    p_learn = subparsers.add_parser("learn", help="Teach AI a new editing style from reference video")
    p_learn.add_argument("--input", "-i", required=True, help="Path to reference viral video")
    p_learn.add_argument("--name", "-n", default="custom_viral", help="Name for this style profile")

    # scout
    subparsers.add_parser("scout", help="Scout viral YouTube Shorts and Instagram Reels")

    # edit
    p_edit = subparsers.add_parser("edit", help="Edit raw video into viral 9:16 short")
    p_edit.add_argument("--input", "-i", required=True, help="Path to raw video")
    p_edit.add_argument("--style", "-s", help="Name of learned style profile (e.g. 'custom_viral')")

    # post
    p_post = subparsers.add_parser("post", help="Post video to Android phone")
    p_post.add_argument("--video", "-v", help="Path to edited video")
    p_post.add_argument("--meta", "-m", help="Path to _meta.json file")
    p_post.add_argument("--caption", "-c", help="Post caption")
    p_post.add_argument("--tags", "-t", help="Hashtags (space separated)")

    args = parser.parse_args()
    config = load_config()

    if args.command == "web":
        cmd_web(config, args)
    elif args.command == "admin":
        cmd_admin(args)
    elif args.command == "learn":
        cmd_learn(config, args)
    elif args.command == "scout":
        cmd_scout(config, args)
    elif args.command == "edit":
        cmd_edit(config, args)
    elif args.command == "post":
        cmd_post(config, args)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
