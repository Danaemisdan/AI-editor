"""
Low-Spec Hardware Optimizer
Detects machine capabilities (CPU cores, RAM) and tunes the local AI models
and video encoders so they run smoothly even on older dual/quad-core computers without freezing.
"""

import os
import sys
import subprocess
import logging

logger = logging.getLogger(__name__)

class HardwareOptimizer:
    @staticmethod
    def get_hardware_profile():
        cores = os.cpu_count() or 2
        
        # Estimate available RAM in GB
        ram_gb = 8.0
        try:
            if sys.platform == "darwin":
                out = subprocess.check_output(["sysctl", "-n", "hw.memsize"]).strip()
                ram_gb = int(out) / (1024 ** 3)
            elif sys.platform.startswith("linux"):
                with open("/proc/meminfo", "r") as f:
                    for line in f:
                        if "MemTotal" in line:
                            kb = int(line.split()[1])
                            ram_gb = kb / (1024 ** 2)
                            break
        except Exception:
            pass

        is_low_spec = cores <= 4 or ram_gb <= 8.0

        if is_low_spec:
            # Tuned specifically for older Intel i3/i5 or budget laptops
            return {
                "hardware_tier": "low_spec",
                "whisper_model": "tiny",          # Only ~75MB RAM footprint!
                "compute_type": "int8",           # Integer quantization for fast CPU execution
                "ffmpeg_preset": "ultrafast",     # Lowest CPU strain
                "ffmpeg_crf": "22",               # Clean visual quality with fast encoding
                "max_threads": max(1, cores - 1), # Leaves 1 core for OS so the machine never freezes
                "downscale_render": True,         # Renders at standard 720x1280 if needed, or 1080x1920
                "batch_size": 1
            }
        else:
            return {
                "hardware_tier": "standard",
                "whisper_model": "small" if (cores >= 8 and ram_gb >= 12.0) else "base",
                "compute_type": "int8",
                "ffmpeg_preset": "fast",
                "ffmpeg_crf": "18",
                "max_threads": cores,
                "downscale_render": False,
                "batch_size": 2
            }
