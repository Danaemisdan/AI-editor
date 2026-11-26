#!/usr/bin/env python3
"""
Slum Art Fleet CLI
Multi-Platform Remote Farm Controller:
- Instagram (Reels, Feed, Stories, DMs)
- WhatsApp (Direct Chat Message, Status Updates)
- Twitter / X (Tweets, DMs)
- LinkedIn (Posts)
- YouTube (Shorts)
"""

import sys
import argparse
import requests
import uvicorn
from typing import Dict, Any

SERVER_URL = "http://localhost:8000"

def cmd_start_server(args):
    """Starts the Fleet WebSocket Master Server."""
    print("=" * 65)
    print(f"🚀 STARTING SLUM ART FLEET MASTER SERVER ON PORT {args.port}")
    print("=" * 65)
    print(f"Web Dashboard: http://localhost:{args.port}/")
    print(f"Device WebSocket URL: ws://<YOUR_PC_IP>:{args.port}/ws/device/<DEVICE_ID>")
    print("Ready to accept connections from 1,000+ Android phones...\n")
    uvicorn.run("fleet_manager.server:app", host=args.host, port=args.port, log_level="info")

def cmd_list_devices(args):
    """Queries online devices from server."""
    try:
        res = requests.get(f"{SERVER_URL}/api/devices", timeout=5)
        data = res.json()
        total = data.get("total_online", 0)
        devices = data.get("devices", [])

        print("=" * 65)
        print(f"📱 ONLINE FLEET STATUS: {total} DEVICE(S) CONNECTED")
        print("=" * 65)

        if not devices:
            print("No devices currently connected.")
            print("1. Start the server: python3 fleet_cli.py start-server")
            print("2. Open the SlumArt Fleet Agent APK on your phones.")
            return

        print(f"{'DEVICE ID':<18} {'MODEL':<20} {'BATTERY':<10} {'STATUS':<12} {'IP ADDRESS'}")
        print("-" * 75)
        for d in devices:
            print(f"{d['device_id']:<18} {d['model'][:18]:<20} {str(d['battery'])+'%':<10} {d['status']:<12} {d['ip_address']}")
    except Exception as e:
        print(f"Error connecting to Fleet Master server: {e}")
        print("Is the server running? Start it with: python3 fleet_cli.py start-server")

def cmd_dispatch(args):
    """Dispatches multi-platform mass posting or actions to the fleet."""
    target = "all" if args.all else (args.device or "all")
    text = args.text or args.caption or ""
    tags = args.tags.split() if args.tags else []

    payload = {
        "target": target,
        "platform": args.platform,
        "action": args.action,
        "media_file": args.media,
        "text": text,
        "hashtags": tags,
        "recipient": args.recipient
    }

    print(f"\n🚀 Dispatching [{args.platform.upper()} -> {args.action.upper()}] to [{target.upper()}]...")
    try:
        res = requests.post(f"{SERVER_URL}/api/dispatch", json=payload, timeout=10)
        if res.status_code == 200:
            data = res.json()
            print("✅ Task successfully dispatched!")
            print(f"Task ID: {data.get('task_id')}")
            if "dispatched_count" in data:
                print(f"Total Phones Triggered: {data['dispatched_count']}")
        else:
            print(f"❌ Dispatch failed: {res.text}")
    except Exception as e:
        print(f"Error connecting to server: {e}")

def main():
    parser = argparse.ArgumentParser(description="Slum Art Universal Fleet Farm Manager")
    subparsers = parser.add_subparsers(dest="cmd", help="Sub-command")

    # start-server
    p_srv = subparsers.add_parser("start-server", help="Launch central fleet WebSocket server")
    p_srv.add_argument("--host", default="0.0.0.0", help="Host IP")
    p_srv.add_argument("--port", type=int, default=8000, help="Port")

    # list
    subparsers.add_parser("list", help="List all connected phones")

    # dispatch
    p_post = subparsers.add_parser("dispatch", help="Send mass actions across platforms")
    p_post.add_argument("--all", action="store_true", help="Send to ALL connected devices")
    p_post.add_argument("--device", help="Specific device ID")
    p_post.add_argument("--platform", default="instagram", choices=["instagram", "whatsapp", "twitter", "linkedin", "youtube"], help="Target platform")
    p_post.add_argument("--action", default="post_reel", help="Action: post_reel, post_feed, post_story, send_dm, whatsapp_message, whatsapp_status, tweet, linkedin_post, post_short")
    p_post.add_argument("--media", help="Media file inside output/ (e.g. sample_test_viral.mp4)")
    p_post.add_argument("--text", "--caption", dest="text", help="Message or caption text")
    p_post.add_argument("--tags", help="Space separated tags")
    p_post.add_argument("--recipient", help="Target username or WhatsApp phone number with country code")

    args = parser.parse_args()
    if args.cmd == "start-server":
        cmd_start_server(args)
    elif args.cmd == "list":
        cmd_list_devices(args)
    elif args.cmd == "dispatch":
        cmd_dispatch(args)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
