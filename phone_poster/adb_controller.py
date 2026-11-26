"""
Android Debug Bridge (ADB) Controller
Provides high-level automation for Android devices: element detection via UIAutomator dump,
tap, swipe, text entry, intent firing, and screenshot capture.
"""

import os
import re
import time
import subprocess
import xml.etree.ElementTree as ET
import logging
from typing import Optional, Tuple, Dict, List, Any

logger = logging.getLogger(__name__)

class ADBController:
    def __init__(self, device_serial: Optional[str] = None):
        self.serial = device_serial if device_serial and device_serial != "auto" else None
        self._ensure_device()

    def _build_cmd(self, adb_args: List[str]) -> List[str]:
        cmd = ["adb"]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(adb_args)
        return cmd

    def run_cmd(self, adb_args: List[str], timeout: int = 20) -> str:
        """Executes an adb command and returns stdout."""
        full_cmd = self._build_cmd(adb_args)
        res = subprocess.run(full_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
        if res.returncode != 0 and "warning" not in res.stderr.lower():
            logger.debug(f"ADB stderr: {res.stderr.strip()}")
        return res.stdout.strip()

    def run_shell(self, shell_cmd: str, timeout: int = 20) -> str:
        """Runs a command inside adb shell."""
        return self.run_cmd(["shell", shell_cmd], timeout=timeout)

    def _ensure_device(self):
        """Checks for connected devices and sets active serial if auto."""
        out = self.run_cmd(["devices"])
        lines = [line.strip() for line in out.splitlines() if line.strip() and not line.startswith("*")]
        
        devices = []
        for line in lines[1:]:  # skip header 'List of devices attached'
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])

        if not devices:
            logger.warning("No authorized Android devices currently connected via ADB.")
            self.connected = False
            return

        if not self.serial:
            self.serial = devices[0]
            logger.info(f"Auto-selected Android device: {self.serial}")

        self.connected = True

    def get_screen_size(self) -> Tuple[int, int]:
        """Returns (width, height) of device screen."""
        out = self.run_shell("wm size")
        m = re.search(r"Physical size:\s*(\d+)x(\d+)", out)
        if m:
            return int(m.group(1)), int(m.group(2))
        return 1080, 2400  # standard fallback

    def tap(self, x: int, y: int):
        """Simulates tap at (x, y)."""
        logger.debug(f"Tap at ({x}, {y})")
        self.run_shell(f"input tap {x} {y}")

    def tap_ratio(self, rx: float, ry: float):
        """Taps at relative screen coordinates (0.0 - 1.0)."""
        w, h = self.get_screen_size()
        x = int(w * rx)
        y = int(h * ry)
        self.tap(x, y)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300):
        """Simulates swipe from (x1, y1) to (x2, y2)."""
        self.run_shell(f"input swipe {x1} {y1} {x2} {y2} {duration_ms}")

    def press_key(self, keycode: int):
        """Presses Android keycode (4=BACK, 3=HOME, 66=ENTER)."""
        self.run_shell(f"input keyevent {keycode}")

    def back(self):
        self.press_key(4)

    def home(self):
        self.press_key(3)

    def launch_app(self, package: str, activity: Optional[str] = None):
        """Launches target app package/activity."""
        if activity:
            self.run_shell(f"am start -n {package}/{activity}")
        else:
            self.run_shell(f"monkey -p {package} -c android.intent.category.LAUNCHER 1")

    def input_text(self, text: str):
        """
        Inputs text safely. Escapes spaces and characters for ADB shell,
        or uses base64 broadcast if available.
        """
        # Replace spaces with %s for adb input text
        safe_text = text.replace(" ", "%s").replace("&", "\\&").replace("'", "\\'").replace('"', '\\"')
        self.run_shell(f'input text "{safe_text}"')

    def dump_ui(self) -> Optional[ET.Element]:
        """
        Dumps device UI hierarchy to XML and returns the root Element.
        """
        self.run_shell("uiautomator dump /sdcard/window_dump.xml")
        xml_str = self.run_shell("cat /sdcard/window_dump.xml")
        if not xml_str or not xml_str.startswith("<?xml"):
            return None
        try:
            return ET.fromstring(xml_str)
        except Exception as e:
            logger.debug(f"XML parse error: {e}")
            return None

    def find_node(self, root: ET.Element, text: Optional[str] = None, desc: Optional[str] = None, res_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Recursively searches UI tree for node matching text, content-desc, or resource-id.
        Returns parsed center coordinates (x, y) and bounds.
        """
        for node in root.iter("node"):
            matched = False
            node_text = node.attrib.get("text", "")
            node_desc = node.attrib.get("content-desc", "")
            node_id = node.attrib.get("resource-id", "")

            if text and text.lower() in node_text.lower():
                matched = True
            elif desc and desc.lower() in node_desc.lower():
                matched = True
            elif res_id and res_id in node_id:
                matched = True

            if matched:
                bounds_str = node.attrib.get("bounds", "")
                m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str)
                if m:
                    x1, y1, x2, y2 = map(int, m.groups())
                    cx = (x1 + x2) // 2
                    cy = (y1 + y2) // 2
                    return {
                        "x": cx,
                        "y": cy,
                        "bounds": (x1, y1, x2, y2),
                        "text": node_text,
                        "desc": node_desc,
                        "id": node_id
                    }
        return None

    def tap_element(self, text: Optional[str] = None, desc: Optional[str] = None, res_id: Optional[str] = None, timeout_sec: int = 10) -> bool:
        """
        Polls UI dump until the element appears and taps it.
        """
        start = time.time()
        while time.time() - start < timeout_sec:
            root = self.dump_ui()
            if root is not None:
                node = self.find_node(root, text=text, desc=desc, res_id=res_id)
                if node:
                    self.tap(node["x"], node["y"])
                    return True
            time.sleep(1.0)
        return False

    def take_screenshot(self, local_save_path: str):
        """Captures device screenshot and saves locally."""
        cmd = self._build_cmd(["exec-out", "screencap", "-p"])
        with open(local_save_path, "wb") as f:
            subprocess.run(cmd, stdout=f)
