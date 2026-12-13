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

        # Estimate physical RAM in GB accurately across macOS, Linux, and Windows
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
            elif sys.platform.startswith("win"):
                import ctypes

                class _MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                mem = _MEMORYSTATUSEX()
                mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                    ram_gb = mem.ullTotalPhys / (1024 ** 3)
        except Exception:
            pass

        is_low_spec = cores <= 4 or ram_gb <= 8.5

        if is_low_spec:
            # Tuned specifically for 8 GB RAM / older dual & quad-core laptops
            threads = max(1, min(4, cores - 1))
            return {
                "hardware_tier": "low_spec",
                "cores": cores,
                "ram_gb": round(ram_gb, 1),
                "whisper_model": "tiny",          # ~75 MB RAM footprint
                "compute_type": "int8",           # Fast CPU int8 quantization
                "ffmpeg_preset": "ultrafast",     # Minimum CPU + memory load
                "ffmpeg_crf": "22",
                "max_threads": threads,
                "max_download_height": 720,
                "downscale_render": True,
                "batch_size": 1,
            }
        threads = max(2, min(8, cores))
        return {
            "hardware_tier": "standard",
            "cores": cores,
            "ram_gb": round(ram_gb, 1),
            "whisper_model": "small" if (cores >= 8 and ram_gb >= 12.0) else "base",
            "compute_type": "int8",
            "ffmpeg_preset": "veryfast",
            "ffmpeg_crf": "19",
            "max_threads": threads,
            "max_download_height": 720 if ram_gb < 12.0 else 1080,
            "downscale_render": ram_gb < 12.0,
            "batch_size": 2,
        }

    @staticmethod
    def apply_runtime_memory_caps() -> dict:
        """Sets thread & allocator limits so 8 GB RAM systems remain responsive during AI + FFmpeg runs."""
        prof = HardwareOptimizer.get_hardware_profile()
        t_str = str(prof["max_threads"])
        for env_key in (
            "OMP_NUM_THREADS",
            "MKL_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "NUMEXPR_NUM_THREADS",
        ):
            os.environ.setdefault(env_key, t_str)
        try:
            if "torch" in sys.modules:
                sys.modules["torch"].set_num_threads(int(prof["max_threads"]))
        except Exception:
            pass
        return prof

    @staticmethod
    def release_memory() -> None:
        """Reclaims unused Python/tensor buffers cleanly between heavy pipeline stages."""
        import gc
        gc.collect()
        try:
            torch_mod = sys.modules.get("torch")
            if torch_mod and hasattr(torch_mod, "mps") and hasattr(torch_mod.mps, "empty_cache"):
                torch_mod.mps.empty_cache()
        except Exception:
            pass
