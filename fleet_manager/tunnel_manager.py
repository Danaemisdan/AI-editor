"""
Slum Art Worldwide Tunnel Manager
Manages Cloudflare Quick Tunnels for worldwide mobile device fleet connectivity.
Enables instant public HTTPS/WSS URLs, link rotation, safe disconnection, and automatic APK re-baking.
"""

import os
import re
import time
import shutil
import logging
import threading
import subprocess
from typing import Optional, Dict, Any

logger = logging.getLogger("TunnelManager")

class TunnelManager:
    def __init__(self, local_port: int = 8001):
        self.local_port = local_port
        self.process: Optional[subprocess.Popen] = None
        self.public_url: Optional[str] = None
        self.ws_url: Optional[str] = None
        self.status: str = "OFFLINE"  # "OFFLINE", "STARTING", "ONLINE", "ERROR"
        self.started_at: Optional[float] = None
        self.last_error: Optional[str] = None
        self._lock = threading.Lock()

    def get_info(self, lan_ip: str = "192.168.1.22") -> Dict[str, Any]:
        with self._lock:
            is_active = self.process is not None and self.process.poll() is None and self.public_url is not None
            if not is_active and self.status == "ONLINE":
                self.status = "OFFLINE"
                self.public_url = None
                self.ws_url = None

            download_url = f"{self.public_url}/download/SlumArtFleetAgent.apk" if is_active else f"http://{lan_ip}:{self.local_port}/download/SlumArtFleetAgent.apk"
            active_ws = self.ws_url if is_active else f"ws://{lan_ip}:{self.local_port}"

            return {
                "status": self.status,
                "is_active": is_active,
                "public_url": self.public_url,
                "ws_url": active_ws,
                "download_url": download_url,
                "lan_url": f"http://{lan_ip}:{self.local_port}",
                "started_at": self.started_at,
                "uptime_sec": round(time.time() - self.started_at) if self.started_at and is_active else 0,
                "last_error": self.last_error
            }

    def start_tunnel(self, lan_ip: str = "192.168.1.22") -> Dict[str, Any]:
        with self._lock:
            if self.process is not None and self.process.poll() is None and self.public_url:
                logger.info(f"Tunnel already running at {self.public_url}")
                return self.get_info(lan_ip)

            self.stop_tunnel_internal()
            self.status = "STARTING"
            self.last_error = None

            cmd = ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{self.local_port}"]
            try:
                self.process = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1
                )
            except Exception as e:
                self.status = "ERROR"
                self.last_error = str(e)
                logger.error(f"Failed to start cloudflared: {e}")
                return self.get_info(lan_ip)

        # Wait for tunnel URL in background or short blocking window
        discovered_url = None
        start_time = time.time()
        while time.time() - start_time < 15:
            if self.process.poll() is not None:
                err = self.process.stderr.read() if self.process.stderr else "Unknown error"
                with self._lock:
                    self.status = "ERROR"
                    self.last_error = f"cloudflared exited unexpectedly: {err[:200]}"
                return self.get_info(lan_ip)

            line = self.process.stderr.readline()
            if not line:
                time.sleep(0.2)
                continue

            match = re.search(r"https://[a-zA-Z0-9\-]+\.trycloudflare\.com", line)
            if match:
                discovered_url = match.group(0).rstrip("/")
                break

        with self._lock:
            if discovered_url:
                self.public_url = discovered_url
                self.ws_url = discovered_url.replace("https://", "wss://")
                self.status = "ONLINE"
                self.started_at = time.time()
                logger.info(f"Cloudflare Tunnel active: {self.public_url} -> {self.ws_url}")
            else:
                self.status = "ERROR"
                self.last_error = "Timed out waiting for trycloudflare.com URL"
                self.stop_tunnel_internal()

        if self.status == "ONLINE" and self.ws_url:
            self._update_and_rebuild_apk(self.ws_url)

        return self.get_info(lan_ip)

    def stop_tunnel_internal(self):
        if self.process is not None:
            try:
                self.process.terminate()
                self.process.wait(timeout=2)
            except Exception:
                try:
                    self.process.kill()
                except Exception:
                    pass
            self.process = None
        self.public_url = None
        self.ws_url = None
        self.started_at = None
        self.status = "OFFLINE"

    def stop_tunnel(self, lan_ip: str = "192.168.1.22") -> Dict[str, Any]:
        with self._lock:
            logger.info("Stopping Cloudflare tunnel (safe disconnect requested)")
            self.stop_tunnel_internal()

        # Re-bake APK with default LAN IP
        self._update_and_rebuild_apk(f"ws://{lan_ip}:{self.local_port}")
        return self.get_info(lan_ip)

    def restart_tunnel(self, lan_ip: str = "192.168.1.22") -> Dict[str, Any]:
        logger.info("Restarting Cloudflare tunnel to generate a new link")
        self.stop_tunnel(lan_ip)
        time.sleep(0.5)
        return self.start_tunnel(lan_ip)

    def _update_and_rebuild_apk(self, new_ws_url: str):
        """
        Updates DEFAULT_SERVER_URL in MainActivity.kt and triggers a 1-second warm APK build.
        """
        main_activity_path = os.path.abspath("android_agent/app/src/main/java/com/slumart/fleetagent/MainActivity.kt")
        if not os.path.exists(main_activity_path):
            return

        try:
            with open(main_activity_path, "r", encoding="utf-8") as f:
                content = f.read()

            updated = re.sub(
                r'const val DEFAULT_SERVER_URL = ".*?"',
                f'const val DEFAULT_SERVER_URL = "{new_ws_url}"',
                content
            )

            with open(main_activity_path, "w", encoding="utf-8") as f:
                f.write(updated)

            # Rebuild APK in background thread so API doesn't block
            def do_build():
                try:
                    project_dir = os.path.abspath("android_agent")
                    cmd = ["./gradlew", "assembleRelease"]
                    env = os.environ.copy()
                    env["JAVA_HOME"] = os.path.expanduser("~/.jdk17")
                    env["ANDROID_HOME"] = os.path.expanduser("~/Library/Android/sdk")
                    res = subprocess.run(cmd, cwd=project_dir, capture_output=True, text=True, env=env)
                    if res.returncode == 0:
                        built_apk = os.path.join(project_dir, "app/build/outputs/apk/release/app-release.apk")
                        dist_apk = os.path.abspath("dist/SlumArtFleetAgent.apk")
                        assets_apk = os.path.abspath("assets/apk/SlumArtFleetAgent.apk")
                        if os.path.exists(built_apk):
                            os.makedirs(os.path.dirname(dist_apk), exist_ok=True)
                            shutil.copyfile(built_apk, dist_apk)
                            shutil.copyfile(built_apk, assets_apk)
                            static_apk = os.path.abspath("fleet_manager/static/SlumArtFleetAgent.apk")
                            if os.path.exists(os.path.dirname(static_apk)):
                                shutil.copyfile(built_apk, static_apk)
                            logger.info(f"Re-baked SlumArtFleetAgent.apk with default URL: {new_ws_url}")
                except Exception as ex:
                    logger.error(f"Error rebuilding APK: {ex}")

            threading.Thread(target=do_build, daemon=True).start()

        except Exception as e:
            logger.error(f"Failed to update MainActivity with new URL: {e}")
