"""Shared Playwright headless browser launcher (supports bundled Chromium, Google Chrome, and Windows Edge)."""

from __future__ import annotations

from typing import Any, List, Optional


def launch_headless_browser(p: Any, args: Optional[List[str]] = None) -> Any:
    """Launches headless Chromium cleanly across macOS, Windows, and Linux without requiring pre-cached binaries."""
    launch_args = list(args or ["--enable-webgl", "--ignore-gpu-blocklist", "--use-gl=angle"])
    errors: List[str] = []
    for kw in (
        {"headless": True, "args": launch_args},
        {"channel": "chrome", "headless": True, "args": launch_args},
        {"channel": "msedge", "headless": True, "args": launch_args},
    ):
        try:
            return p.chromium.launch(**kw)
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("No Chromium/Chrome/Edge browser found for rendering: " + " | ".join(errors[:2]))
