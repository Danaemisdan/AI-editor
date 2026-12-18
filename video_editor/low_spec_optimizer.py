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
    _PROFILE_CACHE = None

    @staticmethod
    def get_hardware_profile():
        if HardwareOptimizer._PROFILE_CACHE is not None:
            return dict(HardwareOptimizer._PROFILE_CACHE)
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

        hw_enc = HardwareOptimizer.detect_hw_h264_encoder()
        has_gpu_enc = hw_enc != "libx264"

        if cores <= 4 or ram_gb <= 6.5:
            threads = max(1, min(3, cores))
            prof = {
                "hardware_tier": "ultra_low_spec",
                "cores": cores,
                "ram_gb": round(ram_gb, 1),
                "hw_encoder": hw_enc,
                "whisper_model": "tiny",
                "compute_type": "int8",
                "ffmpeg_preset": "ultrafast",
                "ffmpeg_crf": "23",
                "max_threads": threads,
                "max_download_height": 720,
                "downscale_render": True,
                "render_width": 720,
                "render_height": 1280,
                "target_fps": 24,
                "ocr_step_sec": 5.0,
                "ocr_max_samples": 20,
                "subject_fps": 1.5,
                "use_yolo": False,
                "parallel_encodes": 1,
                "llm_n_ctx": 2048,
                "batch_size": 1,
            }
            HardwareOptimizer._PROFILE_CACHE = dict(prof)
            return prof

        if cores <= 6 or (ram_gb <= 9.5 and not has_gpu_enc):
            threads = max(2, min(4, cores - 1))
            prof = {
                "hardware_tier": "low_spec",
                "cores": cores,
                "ram_gb": round(ram_gb, 1),
                "hw_encoder": hw_enc,
                "whisper_model": "tiny",
                "compute_type": "int8",
                "ffmpeg_preset": "ultrafast",
                "ffmpeg_crf": "22",
                "max_threads": threads,
                "max_download_height": 720,
                "downscale_render": True,
                "render_width": 720 if ram_gb < 9.0 else 1080,
                "render_height": 1280 if ram_gb < 9.0 else 1920,
                "target_fps": 24,
                "ocr_step_sec": 4.0,
                "ocr_max_samples": 28,
                "subject_fps": 2.0,
                "use_yolo": False,
                "parallel_encodes": 2,
                "llm_n_ctx": 2048,
                "batch_size": 1,
            }
            HardwareOptimizer._PROFILE_CACHE = dict(prof)
            return prof

        threads = max(2, min(8, cores))
        prof = {
            "hardware_tier": "standard",
            "cores": cores,
            "ram_gb": round(ram_gb, 1),
            "hw_encoder": hw_enc,
            "whisper_model": "base",
            "compute_type": "int8",
            "ffmpeg_preset": "superfast" if has_gpu_enc else "veryfast",
            "ffmpeg_crf": "20",
            "max_threads": threads,
            "max_download_height": 720 if ram_gb < 12.0 else 1080,
            "downscale_render": ram_gb < 12.0,
            "render_width": 1080,
            "render_height": 1920,
            "target_fps": 30,
            "ocr_step_sec": 3.0,
            "ocr_max_samples": 40,
            "subject_fps": 2.2,
            "use_yolo": True,
            "parallel_encodes": min(3, max(2, cores // 2)),
            "llm_n_ctx": 2048,
            "batch_size": 2,
        }
        HardwareOptimizer._PROFILE_CACHE = dict(prof)
        return prof

    _HW_ENCODER_CACHE = None

    @staticmethod
    def detect_hw_h264_encoder() -> str:
        """Probes once whether a fast GPU H.264 hardware encoder works cleanly on this PC."""
        if HardwareOptimizer._HW_ENCODER_CACHE is not None:
            return HardwareOptimizer._HW_ENCODER_CACHE
        if sys.platform == "darwin":
            cands = ("h264_videotoolbox",)
        elif sys.platform.startswith("win"):
            cands = ("h264_nvenc", "h264_qsv", "h264_amf")
        else:
            cands = ("h264_nvenc", "h264_qsv")
        kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
        for enc in cands:
            try:
                res = subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-t", "0.1", "-i", "color=c=black:s=128x128:r=30",
                        "-c:v", enc, "-f", "null", os.devnull,
                    ],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4.0, **kw,
                )
                if res.returncode == 0:
                    HardwareOptimizer._HW_ENCODER_CACHE = enc
                    return enc
            except Exception:
                continue
        HardwareOptimizer._HW_ENCODER_CACHE = "libx264"
        return "libx264"

    @staticmethod
    def get_fast_h264_args(intermediate: bool = False) -> list:
        """Returns GPU-accelerated or ultrafast/superfast CPU libx264 flags tuned for Windows & macOS."""
        prof = HardwareOptimizer.get_hardware_profile()
        enc = HardwareOptimizer.detect_hw_h264_encoder()
        if enc == "h264_nvenc":
            return ["-c:v", "h264_nvenc", "-preset", "p1" if intermediate else "p3", "-cq", "21" if not intermediate else "19", "-pix_fmt", "yuv420p"]
        if enc == "h264_qsv":
            return ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "21" if not intermediate else "19", "-pix_fmt", "yuv420p"]
        if enc == "h264_amf":
            return ["-c:v", "h264_amf", "-quality", "speed", "-pix_fmt", "yuv420p"]
        if enc == "h264_videotoolbox":
            return ["-c:v", "h264_videotoolbox", "-b:v", "5500k" if not intermediate else "7500k", "-maxrate", "8500k", "-pix_fmt", "yuv420p"]
        preset = "ultrafast" if (intermediate or prof["hardware_tier"] == "low_spec") else prof.get("ffmpeg_preset", "superfast")
        crf = "19" if intermediate else prof.get("ffmpeg_crf", "20")
        return ["-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p", "-threads", "0"]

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
