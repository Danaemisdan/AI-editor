"""
Local AI Video Director
Powered by Llama-3.2-3B-Instruct (Apple MLX on macOS Apple Silicon, GGUF via llama-cpp-python on Windows/Linux)
running 100% locally offline on your machine.
"""

import atexit
import glob
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import re
import json
import logging
import threading
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

class LLMDirector:
    _SHARED_BACKEND = None
    _SHARED_MODEL = None
    _SHARED_TOKENIZER = None
    _SHARED_SERVER_PROC = None
    _SHARED_SERVER_URL = None
    _LOAD_LOCK = threading.Lock()
    # MLX shares one Metal command queue across director instances. Concurrent
    # calls can corrupt/coalesce command buffers on Apple Silicon and abort the
    # native app, so serialize all generation through the shared model.
    _MLX_GENERATE_LOCK = threading.RLock()

    def __init__(self, defer_load: bool = False):
        self.backend = None
        self.model = None
        self.tokenizer = None
        self.gguf_model = None
        self.server_url = None
        self.has_llm = False
        self._load_attempted = False
        if not defer_load:
            self._load_local_model()

    def ensure_loaded(self) -> bool:
        """Thread-safe lazy loader so desktop UI boots instantly before 3B weights load."""
        if self._load_attempted and self.has_llm:
            return True
        with LLMDirector._LOAD_LOCK:
            if not self._load_attempted:
                self._load_local_model()
        return bool(self.has_llm)

    def _find_local_gguf(self) -> Optional[str]:
        """Resolves unified CineCut AI (Qwen2.5-1.5B-Instruct Q4_K_M GGUF) or fallback GGUF."""
        all_matches: List[str] = []
        for subdir in ("cinecut_ai_gguf", "llama_3b_gguf"):
            bundled_dir = os.path.abspath(os.path.join("assets", "models", subdir))
            if os.path.isdir(bundled_dir):
                all_matches.extend(sorted(glob.glob(os.path.join(bundled_dir, "*.gguf"))))
        if all_matches:
            # Prefer unified Qwen2.5-1.5B model ahead of legacy 0.6B/3B if both exist on disk
            for pref in ("qwen2.5-1.5b", "1.5b", "qwen3-1.7b"):
                for p in all_matches:
                    if pref in os.path.basename(p).lower():
                        return p
            return all_matches[0]
        for hf_dir in (
            "models--Qwen--Qwen2.5-1.5B-Instruct-GGUF",
            "models--unsloth--Qwen3-0.6B-GGUF",
            "models--Qwen--Qwen2.5-0.5B-Instruct-GGUF",
            "models--bartowski--Llama-3.2-3B-Instruct-GGUF",
        ):
            hf_snaps = os.path.expanduser(f"~/.cache/huggingface/hub/{hf_dir}/snapshots")
            if os.path.isdir(hf_snaps):
                for snap in sorted(os.listdir(hf_snaps), reverse=True):
                    cand = sorted(glob.glob(os.path.join(hf_snaps, snap, "*.gguf")))
                    if cand:
                        q4 = next((c for c in cand if "q4_k_m" in c.lower()), cand[0])
                        return os.path.realpath(q4)
        # Self-heal OTA updates on Windows/Linux: download unified Qwen2.5-1.5B-Instruct Q4_K_M GGUF once
        try:
            dst_dir = os.path.abspath(os.path.join("assets", "models", "cinecut_ai_gguf"))
            os.makedirs(dst_dir, exist_ok=True)
            dst_gguf = os.path.join(dst_dir, "qwen2.5-1.5b-instruct-q4_k_m.gguf")
            if not os.path.isfile(dst_gguf):
                url = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"
                req = urllib.request.Request(url, headers={"User-Agent": "CineCut-Studio/1.0"})
                with urllib.request.urlopen(req, timeout=180) as resp, open(dst_gguf + ".part", "wb") as fp:
                    shutil.copyfileobj(resp, fp, length=1024 * 1024)
                os.replace(dst_gguf + ".part", dst_gguf)
            if os.path.isfile(dst_gguf) and os.path.getsize(dst_gguf) > 100_000_000:
                return dst_gguf
        except Exception as exc:
            logger.debug(f"Auto-download Qwen2.5-1.5B GGUF skipped: {exc}")
        return None

    def _find_llama_server_bin(self) -> Optional[str]:
        exe = "llama-server.exe" if sys.platform.startswith("win") else "llama-server"
        cands = [
            os.path.abspath(os.path.join("assets", "bin", "llama", exe)),
            os.path.abspath(os.path.join("assets", "bin", exe)),
        ]
        if hasattr(sys, "_MEIPASS"):
            cands.append(os.path.join(sys._MEIPASS, "assets", "bin", "llama", exe))
        for p in cands:
            if os.path.isfile(p):
                return p
        w = shutil.which(exe)
        if w:
            return w
        # Self-heal OTA updates on Windows if bundled llama-server.exe is not present yet
        if sys.platform.startswith("win"):
            try:
                import zipfile, io
                dst_dir = os.path.abspath(os.path.join("assets", "bin", "llama"))
                os.makedirs(dst_dir, exist_ok=True)
                dl_url = "https://github.com/ggml-org/llama.cpp/releases/download/b13360/llama-b13360-bin-win-cpu-x64.zip"
                with urllib.request.urlopen(urllib.request.Request(dl_url, headers={"User-Agent": "CineCut-Studio"}), timeout=90) as rz:
                    zf = zipfile.ZipFile(io.BytesIO(rz.read()))
                for m in zf.namelist():
                    bn = os.path.basename(m)
                    if bn and (bn.lower() == "llama-server.exe" or (bn.lower().endswith(".dll") and bn.lower().startswith(("ggml", "llama", "libomp", "mtmd")))):
                        with zf.open(m) as sf, open(os.path.join(dst_dir, bn), "wb") as df:
                            df.write(sf.read())
                target = os.path.join(dst_dir, "llama-server.exe")
                if os.path.isfile(target):
                    return target
            except Exception as exc:
                logger.debug(f"Auto-provision llama-server skipped: {exc}")
        return None

    def _start_llama_server(self, srv_bin: str, gguf_path: str, n_ctx: int, n_threads: int) -> Optional[str]:
        if LLMDirector._SHARED_SERVER_URL and LLMDirector._SHARED_SERVER_PROC and LLMDirector._SHARED_SERVER_PROC.poll() is None:
            return LLMDirector._SHARED_SERVER_URL
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        cmd = [
            srv_bin,
            "-m", gguf_path,
            "--host", "127.0.0.1",
            "--port", str(port),
            "-c", str(n_ctx),
            "-t", str(n_threads),
            "--no-webui",
        ]
        kw: Dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "cwd": os.path.dirname(srv_bin),
        }
        if sys.platform.startswith("win"):
            kw["creationflags"] = 0x08000000
        proc = subprocess.Popen(cmd, **kw)

        def _cleanup_srv():
            try:
                if proc.poll() is None:
                    proc.terminate()
            except Exception:
                pass

        atexit.register(_cleanup_srv)
        base_url = f"http://127.0.0.1:{port}"
        deadline = time.time() + 25.0
        while time.time() < deadline:
            if proc.poll() is not None:
                return None
            try:
                with urllib.request.urlopen(f"{base_url}/health", timeout=1.5) as resp:
                    if resp.status == 200:
                        LLMDirector._SHARED_SERVER_PROC = proc
                        LLMDirector._SHARED_SERVER_URL = base_url
                        return base_url
            except Exception:
                time.sleep(0.25)
        _cleanup_srv()
        return None

    def _load_local_model(self):
        self._load_attempted = True
        if LLMDirector._SHARED_BACKEND == "llama_server" and LLMDirector._SHARED_SERVER_URL:
            self.backend = "llama_server"
            self.server_url = LLMDirector._SHARED_SERVER_URL
            self.has_llm = True
            return
        if LLMDirector._SHARED_MODEL is not None:
            self.backend = LLMDirector._SHARED_BACKEND
            if self.backend == "mlx":
                self.model = LLMDirector._SHARED_MODEL
                self.tokenizer = LLMDirector._SHARED_TOKENIZER
            else:
                self.gguf_model = LLMDirector._SHARED_MODEL
            self.has_llm = True
            return
        try:
            import mlx_lm
            lite_bundled = os.path.abspath(os.path.join("assets", "models", "cinecut_ai_mlx"))
            legacy_bundled = os.path.abspath(os.path.join("assets", "models", "llama_3b_mlx"))
            unified_repo = "mlx-community/Qwen2.5-1.5B-Instruct-4bit"
            # Check bundled weights first, but prefer unified Qwen2.5-1.5B over legacy bundled 0.6B
            use_bundled = False
            if os.path.isfile(os.path.join(lite_bundled, "config.json")):
                try:
                    cfg_m = json.load(open(os.path.join(lite_bundled, "config.json"), "r", encoding="utf-8"))
                    if int(cfg_m.get("hidden_size") or 0) >= 1536:
                        use_bundled = True
                except Exception:
                    use_bundled = True
            if use_bundled:
                model_ref = lite_bundled
            elif os.path.isfile(os.path.join(legacy_bundled, "config.json")):
                model_ref = legacy_bundled
            else:
                model_ref = unified_repo
            logger.info(f"Initializing CineCut AI (Unified 1.5B) via MLX ({model_ref})...")
            try:
                self.model, self.tokenizer = mlx_lm.load(model_ref)
            except Exception:
                if os.path.isfile(os.path.join(lite_bundled, "config.json")):
                    self.model, self.tokenizer = mlx_lm.load(lite_bundled)
                else:
                    raise
            self.backend = "mlx"
            LLMDirector._SHARED_BACKEND = "mlx"
            LLMDirector._SHARED_MODEL = self.model
            LLMDirector._SHARED_TOKENIZER = self.tokenizer
            self.has_llm = True
            logger.info("CineCut AI (MLX) ready.")
            return
        except Exception as e:
            logger.debug(f"MLX backend skipped ({e}); trying cross-platform GGUF...")

        try:
            from llama_cpp import Llama
            from .low_spec_optimizer import HardwareOptimizer
            gguf_path = self._find_local_gguf()
            if not gguf_path or not os.path.isfile(gguf_path):
                raise FileNotFoundError("Bundled CineCut AI GGUF not found in assets/models/cinecut_ai_gguf")
            hw = HardwareOptimizer.get_hardware_profile()
            n_ctx = max(2048, int(hw.get("llm_n_ctx") or 2048))
            n_threads = max(2, int(hw.get("max_threads") or 4))
            logger.info(f"Initializing CineCut AI GGUF (ctx={n_ctx}, threads={n_threads}): {os.path.basename(gguf_path)}")
            self.gguf_model = Llama(
                model_path=gguf_path,
                n_ctx=n_ctx,
                n_batch=512,
                n_threads=n_threads,
                n_gpu_layers=(-1 if sys.platform == "darwin" else 0),
                use_mmap=True,
                verbose=False,
            )
            self.backend = "llama_cpp"
            LLMDirector._SHARED_BACKEND = "llama_cpp"
            LLMDirector._SHARED_MODEL = self.gguf_model
            self.has_llm = True
            logger.info("CineCut AI (GGUF) ready.")
            return
        except Exception as e:
            logger.debug(f"Could not load llama_cpp python binding ({e}); trying prebuilt llama-server binary...")

        try:
            from .low_spec_optimizer import HardwareOptimizer
            gguf_path = self._find_local_gguf()
            if not gguf_path or not os.path.isfile(gguf_path):
                raise FileNotFoundError("Bundled CineCut AI GGUF not found in assets/models/cinecut_ai_gguf")
            srv_bin = self._find_llama_server_bin()
            if not srv_bin:
                raise FileNotFoundError("llama-server executable not found")
            hw = HardwareOptimizer.get_hardware_profile()
            n_ctx = max(2048, int(hw.get("llm_n_ctx") or 2048))
            n_threads = max(2, int(hw.get("max_threads") or 4))
            url = self._start_llama_server(srv_bin, gguf_path, n_ctx=n_ctx, n_threads=n_threads)
            if not url:
                raise RuntimeError("llama-server failed health check")
            self.backend = "llama_server"
            self.server_url = url
            LLMDirector._SHARED_BACKEND = "llama_server"
            self.has_llm = True
            logger.info(f"CineCut AI (llama-server CPU) ready at {url}.")
            return
        except Exception as e:
            logger.warning(f"Could not load local CineCut AI LLM ({e}). Falling back to fast local NLP.")
            self.has_llm = False

    def _generate_raw(self, prompt: str, max_tokens: int = 240) -> str:
        """Unified local LLM inference across MLX (macOS) and llama-cpp GGUF (Windows/Linux)."""
        if "<|start_header_id|>system<|end_header_id|>" in (prompt or "") and "<|start_header_id|>user<|end_header_id|>" in (prompt or ""):
            m_chat = re.search(
                r"<\|start_header_id\|>system<\|end_header_id\|>\s*(.*?)\s*<\|eot_id\|>\s*<\|start_header_id\|>user<\|end_header_id\|>\s*(.*?)\s*(?:<\|eot_id\|>|$)",
                prompt,
                re.DOTALL,
            )
            if m_chat:
                return self.generate_chat(m_chat.group(1), m_chat.group(2), max_tokens=max_tokens)
        if not self._load_attempted:
            self.ensure_loaded()
        if not getattr(self, "has_llm", False):
            return ""
        txt = ""
        if self.backend == "llama_server" and self.server_url:
            return self.generate_chat("Respond concisely and accurately.", prompt, max_tokens=max_tokens)
        elif self.backend == "mlx" and self.model is not None and self.tokenizer is not None:
            import mlx_lm
            gen_kw: Dict[str, Any] = {"prompt": prompt, "max_tokens": max_tokens, "verbose": False}
            try:
                from mlx_lm.sample_utils import make_sampler
                gen_kw["sampler"] = make_sampler(temp=0.22, top_p=0.88)
            except Exception:
                pass
            with LLMDirector._MLX_GENERATE_LOCK:
                try:
                    txt = mlx_lm.generate(self.model, self.tokenizer, **gen_kw)
                except TypeError:
                    gen_kw.pop("sampler", None)
                    txt = mlx_lm.generate(self.model, self.tokenizer, **gen_kw)
        elif self.backend == "llama_cpp" and self.gguf_model is not None:
            out = self.gguf_model(prompt, max_tokens=max_tokens, stop=["<|im_end|>", "<|eot_id|>", "</s>"], echo=False)
            choices = out.get("choices") or []
            txt = str(choices[0].get("text") or "") if choices else ""
        return re.sub(r"<think>.*?(?:</think>|$)", "", txt or "", flags=re.DOTALL).strip()

    def generate_chat(self, system_msg: str, user_msg: str, max_tokens: int = 240) -> str:
        """Cross-platform chat generation using unified Qwen2.5-1.5B (MLX or GGUF)."""
        if not self.ensure_loaded():
            return ""
        sys_clean = system_msg or ""
        msgs = [{"role": "system", "content": sys_clean}, {"role": "user", "content": user_msg}]

        if self.backend == "llama_server" and self.server_url:
            try:
                body = json.dumps({
                    "messages": msgs,
                    "max_tokens": max_tokens,
                    "temperature": 0.25,
                    "repeat_penalty": 1.15,
                }).encode("utf-8")
                req = urllib.request.Request(
                    f"{self.server_url}/v1/chat/completions",
                    data=body,
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=110) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                choices = data.get("choices") or []
                txt = str((choices[0].get("message") or {}).get("content") or "") if choices else ""
                return re.sub(r"<think>.*?(?:</think>|$)", "", txt, flags=re.DOTALL).strip()
            except Exception as exc:
                logger.debug(f"llama_server chat request skipped: {exc}")
                return ""

        if self.backend == "llama_cpp" and self.gguf_model is not None:
            try:
                out = self.gguf_model.create_chat_completion(
                    messages=msgs,
                    max_tokens=max_tokens,
                    temperature=0.25,
                    repeat_penalty=1.15,
                )
                choices = out.get("choices") or []
                txt = str((choices[0].get("message") or {}).get("content") or "") if choices else ""
                return re.sub(r"<think>.*?(?:</think>|$)", "", txt, flags=re.DOTALL).strip()
            except Exception as exc:
                logger.debug(f"llama_cpp chat request skipped: {exc}")
                return ""

        prompt = (
            f"<|im_start|>system\n{sys_clean}<|im_end|>\n"
            f"<|im_start|>user\n{user_msg}<|im_end|>\n"
            "<|im_start|>assistant\n"
        )
        if self.backend == "mlx" and self.tokenizer is not None and hasattr(self.tokenizer, "apply_chat_template"):
            try:
                prompt = self.tokenizer.apply_chat_template(
                    msgs,
                    tokenize=False,
                    add_generation_prompt=True,
                )
            except Exception:
                pass
        return self._generate_raw(prompt, max_tokens=max_tokens)

    @staticmethod
    def _language_directive(language: Optional[str], script_style: str = "native") -> tuple[str, str]:
        """Returns (normalized_lang_code, system_prompt_instruction) for EN / TE / HI."""
        raw = str(language or "en").strip().lower()
        if raw in ("te", "telugu", "tenglish"):
            if script_style == "romanized" or raw == "tenglish":
                return "te", "Write ALL hooks, captions, titles, and hashtags in crisp, natural conversational Tenglish (Telugu written in clean English/Latin script, e.g., 'Ee story chudandi')."
            return "te", "Write ALL hooks, captions, titles, and hashtags natively in expressive Telugu script (తెలుగు లిపి, e.g., 'ఈ కథ మీ హృదయాన్ని హత్తుకుంటుంది'). Keep hashtags clean in Telugu or transliterated."
        if raw in ("hi", "hindi", "hinglish"):
            if script_style == "romanized" or raw == "hinglish":
                return "hi", "Write ALL hooks, captions, titles, and hashtags in punchy natural Hinglish (Hindi written in clean English/Latin script, e.g., 'Yeh kahani dil chhoo legi')."
            return "hi", "Write ALL hooks, captions, titles, and hashtags natively in natural Hindi Devanagari script (हिन्दी देवनागरी, e.g., 'यह कहानी आपका दिल छू लेगी'). Keep hashtags natural."
        if raw in ("ta", "tamil", "tanglish"):
            if script_style == "romanized" or raw == "tanglish":
                return "ta", "Write ALL hooks, captions, titles, and hashtags in crisp natural Tanglish (Tamil written in clean English/Latin script, e.g., 'Indha padam mass ah irukkum')."
            return "ta", "Write ALL hooks, captions, titles, and hashtags natively in natural Tamil script (தமிழ், e.g., 'இந்த படம் எப்படி இருக்கு பாருங்க'). Keep hashtags clean."
        if raw in ("ml", "malayalam", "manglish"):
            if script_style == "romanized" or raw == "manglish":
                return "ml", "Write ALL hooks, captions, titles, and hashtags in crisp natural Manglish (Malayalam written in clean English/Latin script, e.g., 'Ee movie climax miss cheyyaruthu')."
            return "ml", "Write ALL hooks, captions, titles, and hashtags natively in natural Malayalam script (മലയാളം, e.g., 'ഈ കഥയുടെ അവസാനം നിങ്ങളെ ഞെട്ടിക്കും'). Keep hashtags clean."
        if raw in ("kn", "kannada", "kanglish"):
            if script_style == "romanized" or raw == "kanglish":
                return "kn", "Write ALL hooks, captions, titles, and hashtags in crisp natural Kanglish (Kannada written in clean English/Latin script, e.g., 'Ee kathe chivari twist miss madbedi')."
            return "kn", "Write ALL hooks, captions, titles, and hashtags natively in natural Kannada script (ಕನ್ನಡ, e.g., 'ಈ ಕಥೆಯ ಕೊನೆಯ ತಿರುವು ನಿಮ್ಮನ್ನು ಅಚ್ಚರಿಗೊಳಿಸುತ್ತದೆ'). Keep hashtags clean."
        return "en", "Write ALL hooks, captions, titles, and hashtags in crisp, punchy English."

    @staticmethod
    def _default_copy_for_lang(lang: str, script_style: str = "native") -> Dict[str, Any]:
        if lang == "te":
            if script_style == "romanized":
                return {
                    "hook_text": "Ee katha chudandi",
                    "caption": "Ee short story chivari varaku chudandi.",
                    "lines": ["Ee katha chudandi", "Prati kshanam lo nijam", "Chivari varaku miss kakandi", "Share cheyyandi"],
                    "hashtags": ["#telugu", "#tollywood", "#reels", "#shorts"],
                }
            return {
                "hook_text": "ఈ కథ చివరి వరకు చూడండి",
                "caption": "ఈ అద్భుతమైన కథను చివరి వరకు చూడండి.",
                "lines": ["ఈ కథ చివరి వరకు చూడండి", "ప్రతి దృశ్యంలో ఒక నిజం", "గుండెను హత్తుకునే క్షణాలు", "మీ మిత్రులతో షేర్ చేయండి"],
                "hashtags": ["#telugu", "#telugustory", "#reels", "#shorts"],
            }
        if lang == "hi":
            if script_style == "romanized":
                return {
                    "hook_text": "Yeh kahani dil chhoo legi",
                    "caption": "Aakhri second tak zaroor dekhein.",
                    "lines": ["Yeh kahani dil chhoo legi", "Har pal mein ek sachai", "Aakhri tak zaroor dekhein", "Apno ke saath share karein"],
                    "hashtags": ["#hindi", "#hindistory", "#reels", "#shorts"],
                }
            return {
                "hook_text": "यह कहानी दिल छू लेगी",
                "caption": "इस कहानी को आखिरी पल तक ज़रूर देखें।",
                "lines": ["यह कहानी दिल छू लेगी", "हर पल में छुपी एक सच्चाई", "अंत तक ज़रूर देखें", "दोस्तों के साथ शेयर करें"],
                "hashtags": ["#hindi", "#hindishorts", "#reels", "#shorts"],
            }
        if lang == "ta":
            if script_style == "romanized":
                return {
                    "hook_text": "Indha kadhai ungalai asathum",
                    "caption": "Kadaisi varai paarunga, miss pannadheenga.",
                    "lines": ["Indha kadhai miss pannadheenga", "Ovvoru nimishamum mass", "Kadaisi varai paarunga", "Friends kooda share pannunga"],
                    "hashtags": ["#tamil", "#kollywood", "#reels", "#shorts"],
                }
            return {
                "hook_text": "இந்த கதை உங்களை அசத்தும்",
                "caption": "கடைசி நொடி வரை தவறாமல் பாருங்கள்.",
                "lines": ["இந்த கதை உங்களை அசத்தும்", "ஒவ்வொரு காட்சியிலும் திருப்பம்", "கடைசி வரை பாருங்கள்", "நண்பர்களுடன் பகிருங்கள்"],
                "hashtags": ["#tamil", "#tamilshorts", "#reels", "#shorts"],
            }
        if lang == "ml":
            if script_style == "romanized":
                return {
                    "hook_text": "Ee kadha climax miss cheyyaruthu",
                    "caption": "Avasanam vare kaanuka, njettikkum.",
                    "lines": ["Ee kadha miss cheyyaruthu", "Ella scenelum oru twist", "Avasanam vare kaanuka", "Friendsinu share cheyyuka"],
                    "hashtags": ["#malayalam", "#mollywood", "#reels", "#shorts"],
                }
            return {
                "hook_text": "ഈ കഥയുടെ ക്ലൈമാക്സ് നഷ്ടമാക്കരുത്",
                "caption": "അവസാനം വരെ കാണുക, ഞെട്ടിക്കുന്ന ട്വിസ്റ്റ്!",
                "lines": ["ഈ കഥയുടെ അവസാനം കാണുക", "ഓരോ സീനിലും ട്വിസ്റ്റ്", "അവസാനം വരെ കാണുക", "കൂട്ടുകാർക്ക് ഷെയർ ചെയ്യുക"],
                "hashtags": ["#malayalam", "#mollywood", "#reels", "#shorts"],
            }
        if lang == "kn":
            if script_style == "romanized":
                return {
                    "hook_text": "Ee kathe climax miss madbedi",
                    "caption": "Koneyavaregu nodi, shock agutte.",
                    "lines": ["Ee kathe miss madbedi", "Prathi scene nalli twist", "Koneyavaregu nodi", "Friends ge share madi"],
                    "hashtags": ["#kannada", "#sandalwood", "#reels", "#shorts"],
                }
            return {
                "hook_text": "ಈ ಕಥೆಯ ಕ್ಲೈಮ್ಯಾಕ್ಸ್ ಮಿಸ್ ಮಾಡಬೇಡಿ",
                "caption": "ಕೊನೆಯವರೆಗೂ ನೋಡಿ, ರೋಚಕ ತಿರುವು!",
                "lines": ["ಈ ಕಥೆಯ ಕೊನೆಯ ತಿರುವು", "ಪ್ರತಿ ದೃಶ್ಯದಲ್ಲೂ ಕುತೂಹಲ", "ಕೊನೆಯವರೆಗೂ ನೋಡಿ", "ಸ್ನೇಹಿತರಿಗೆ ಶೇರ್ ಮಾಡಿ"],
                "hashtags": ["#kannada", "#sandalwood", "#reels", "#shorts"],
            }
        return {
            "hook_text": "Watch this story unfold",
            "caption": "Watch the full story unfold.",
            "lines": ["Inside this moment", "Every frame tells a story", "Watch till the reveal", "Share this cut"],
            "hashtags": ["#storytelling", "#creators", "#reels", "#shorts"],
        }

    def analyze_transcript(
        self,
        segments: List[Dict[str, Any]],
        full_text: str,
        language: Optional[str] = "en",
        script_style: str = "native",
    ) -> Dict[str, Any]:
        """
        Runs local Llama-3.2-3B inference to evaluate hook retention, select optimal cut,
        and write audience-retention captions in English, Telugu, or Hindi.
        """
        lang_code, lang_instr = self._language_directive(language, script_style)
        lang_defaults = self._default_copy_for_lang(lang_code, script_style)

        if not segments or not full_text.strip():
            return {
                "hook_text": lang_defaults["hook_text"],
                "hook_reasoning": "Visual curiosity trigger.",
                "retention_score": 88,
                "caption": lang_defaults["caption"],
                "hashtags": lang_defaults["hashtags"],
            }

        is_slum_art = "slum" in full_text.lower()
        default_tags = ["#streetart", "#slumart", "#viral", "#shorts"] if is_slum_art else lang_defaults["hashtags"]

        if self.ensure_loaded():
            try:
                transcript_block = "\n".join([f"[{s['start']:.1f}s - {s['end']:.1f}s] {s['text']}" for s in segments[:15]])
                
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an elite multilingual short-form video director fluent in Telugu, Hindi, and English.
{lang_instr}
Analyze this transcript accurately and determine the strongest opening hook (under 8 words) matching the ACTUAL topic in the transcript (never invent unrelated topics).

Respond ONLY with a valid JSON object matching this exact schema:
{{
  "hook_text": "high-impact opening hook under 8 words matching transcript",
  "hook_reasoning": "1 sentence explaining why this stops viewer scroll",
  "retention_score": 95,
  "caption": "high-engagement social post caption matching this specific video",
  "hashtags": ["#topic1", "#topic2", "#shorts", "#storytelling"]
}}
<|eot_id|><|start_header_id|>user<|end_header_id|>
Video Transcript / Audio Content:
{transcript_block}
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                response = self._generate_raw(prompt, max_tokens=260)

                m = re.search(r"\{.*\}", response, re.DOTALL)
                if m:
                    data = json.loads(m.group(0))
                    return {
                        "hook_text": data.get("hook_text", segments[0]["text"]),
                        "hook_reasoning": data.get("hook_reasoning", "High curiosity gap and immediate stakes."),
                        "retention_score": int(data.get("retention_score", 90)),
                        "caption": data.get("caption", segments[0]["text"]),
                        "hashtags": data.get("hashtags", default_tags)
                    }
            except Exception as e:
                logger.error(f"Local LLM inference error: {e}")

        first_seg = segments[0]
        return {
            "hook_text": first_seg["text"],
            "hook_reasoning": "Opening statement with direct viewer focus.",
            "retention_score": 85,
            "caption": first_seg["text"],
            "hashtags": default_tags,
        }

    def generate_visual_beat_captions(self, duration_sec: float, context: str = "street art transformation") -> List[Dict[str, Any]]:
        """
        Generates punchy short-form viral subtitle cards for silent or music-only footage.
        """
        step = 2.5
        count = max(2, min(8, int(duration_sec // step)))

        if self.ensure_loaded():
            try:
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an expert short-form viral video editor for TikTok and Reels.
Generate exactly {count} short, punchy caption lines (2 to 4 words each, uppercase) that build anticipation for a {duration_sec:.1f}-second {context} video.
Respond ONLY with a JSON array of strings, e.g. ["WATCH THIS STREET ART", "TRANSFORMING IN SECONDS", "WAIT FOR THE DETAIL", "INSANE FINAL MASTERPIECE"].
<|eot_id|><|start_header_id|>user<|end_header_id|>
Video duration: {duration_sec}s. Context: {context}.
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                resp = self._generate_raw(prompt, max_tokens=150)
                m = re.search(r"\[.*\]", resp, re.DOTALL)
                if m:
                    texts = json.loads(m.group(0))
                    if isinstance(texts, list) and len(texts) > 0:
                        lines = []
                        for i, txt in enumerate(texts[:count]):
                            st = round(i * step, 2)
                            et = round(min(duration_sec, (i + 1) * step), 2)
                            lines.append({"id": i, "start": st, "end": et, "text": str(txt).strip().upper()})
                        return lines
            except Exception as e:
                logger.warning(f"LLM beat generation error: {e}")

        # Deterministic fallback
        starter_beats = [
            "WATCH THIS STREET ART",
            "TRANSFORMATION IN 60 SECONDS",
            "FROM CONCRETE TO MASTERPIECE",
            "WAIT FOR THE FINAL DETAIL",
            "INSANE URBAN MASTERPIECE",
            "PURE SLUM ART CREATION"
        ]
        lines = []
        for i in range(count):
            st = round(i * step, 2)
            et = round(min(duration_sec, (i + 1) * step), 2)
            lines.append({"id": i, "start": st, "end": et, "text": starter_beats[i % len(starter_beats)]})
        return lines

    def plan_auto_edit(
        self,
        timeline_clips: List[Dict[str, Any]],
        target_duration: Optional[float] = 30.0,
        pacing_mode: str = "hyper_viral",
        available_files: Optional[List[Dict[str, Any]]] = None,
        music_track: Optional[str] = None,
        video_mood: str = "Hype & Energetic",
        custom_mood_prompt: Optional[str] = None,
        music_preference: str = "auto_match",
        language: Optional[str] = "en",
        script_style: str = "native",
    ) -> Dict[str, Any]:
        """
        Agentic Local AI Video Director powered by Llama-3.2-3B via MLX.
        Sequences clips, selects music, and writes multilingual (EN/TE/HI) hooks & captions.
        """
        lang_code, lang_instr = self._language_directive(language, script_style)
        lang_defaults = self._default_copy_for_lang(lang_code, script_style)
        target_dur = float(target_duration or 30.0)
        target_dur = max(5.0, min(180.0, target_dur))

        # Pacing target: average cut duration for clips
        if pacing_mode == "hyper_viral":
            avg_cut = 2.4
        elif pacing_mode == "cinematic":
            avg_cut = 5.2
        else:  # balanced
            avg_cut = 3.5

        # 1. Clean media pool: strictly exclude synthetic badges, watermarks, rendered outputs, and temp prefixes
        excluded_prefixes = ("slum_art_", "badge", "watermark", "norm_", "temp_", "conv_", "stitched_")
        initial_pool = []
        if timeline_clips and len(timeline_clips) > 0:
            for c in timeline_clips:
                fname = (c.get("filename") or c.get("name") or "").lower()
                if not any(fname.startswith(prefix) for prefix in excluded_prefixes):
                    initial_pool.append(c)

        if available_files:
            existing_names = {c.get("filename") or c.get("name") for c in initial_pool}
            for f in available_files:
                fname = f.get("name", f.get("filename", ""))
                fname_lower = fname.lower()
                if (fname and fname not in existing_names and 
                    not any(fname_lower.startswith(p) for p in excluded_prefixes)):
                    initial_pool.append({
                        "filename": fname,
                        "media_type": f.get("media_type", "video"),
                        "source_duration": float(f.get("duration") or (3.0 if f.get("media_type") == "image" else 10.0)),
                        "role": "body"
                    })

        if not initial_pool:
            return {
                "edited_clips": [],
                "total_duration": 0.0,
                "music_duration": 0.0,
                "music_track": "none",
                "caption_lines": [],
                "hook_text": "Upload media to begin",
                "reasoning": "No user footage files found in timeline or media bin.",
                "retention_score": 0,
                "caption": "",
                "hashtags": [],
                "has_intro_splash": False,
                "intro_splash_duration": 0.0,
                "has_outro_splash": False
            }

        # 2. Smart Music Selection: inspect source underscore first, or match across full catalog
        effective_mood = (custom_mood_prompt or video_mood or "Hype & Energetic").strip()
        mood_lower = effective_mood.lower()

        single_src_path = None
        if len(initial_pool) == 1 and initial_pool[0].get("media_type", "video") == "video":
            _fn = initial_pool[0].get("filename") or initial_pool[0].get("name") or ""
            for _d in ("temp", "output", os.path.join("assets", "media"), os.path.join("narration_showcase", "unedited")):
                _cand = os.path.join(_d, _fn)
                if os.path.exists(_cand):
                    single_src_path = _cand
                    break

        active_music, music_source_note = self._select_smart_music_track(
            vpath=single_src_path,
            mood_lower=mood_lower,
            effective_mood=effective_mood,
            music_preference=music_preference,
            music_track=music_track,
            source_label=(initial_pool[0].get("filename", "") if initial_pool else ""),
        )

        # 3. Single Long Spoken/Documentary Video Mode: Transcribe & let Llama-3.2-3B select complete story beats!
        if len(initial_pool) == 1 and initial_pool[0].get("media_type", "video") == "video":
            single_clip = initial_pool[0]
            fname = single_clip.get("filename") or single_clip.get("name") or ""
            vpath = None
            for candidate_dir in (
                "temp",
                "output",
                os.path.join("assets", "media"),
                os.path.join("narration_showcase", "unedited"),
            ):
                cand = os.path.join(candidate_dir, fname)
                if os.path.exists(cand):
                    vpath = cand
                    break

            src_dur = float(single_clip.get("source_duration") or single_clip.get("duration") or 0.0)
            if vpath and src_dur <= 0.0:
                try:
                    from video_editor.reframer import get_video_duration
                    src_dur = float(get_video_duration(vpath) or 0.0)
                except Exception:
                    pass

            if vpath and src_dur > max(20.0, target_dur * 1.15):
                ai_story_plan = self._plan_single_video_story_edit(
                    vpath=vpath,
                    fname=fname,
                    src_dur=src_dur,
                    target_dur=target_dur,
                    pacing_mode=pacing_mode,
                    effective_mood=effective_mood,
                    mood_lower=mood_lower,
                    active_music=active_music,
                )
                if ai_story_plan is not None:
                    niche_prompt = (custom_mood_prompt or "").strip()
                    niche_pack = self._generate_niche_captions_and_branding(
                        niche_prompt=niche_prompt or effective_mood,
                        final_clips=ai_story_plan["edited_clips"],
                        has_speech=True,
                        tc_meta=ai_story_plan,
                        explicit_prompt=bool(niche_prompt),
                    )
                    ai_story_plan["recommended_caption_mode"] = niche_pack["caption_mode"]
                    ai_story_plan["recommended_caption_preset"] = niche_pack["caption_preset"]
                    ai_story_plan["recommended_watermark"] = niche_pack["watermark"]
                    ai_story_plan["enable_watermark"] = niche_pack["enable_watermark"]
                    if niche_pack["caption_mode"] == "ai_narrative" and niche_pack["caption_lines"]:
                        ai_story_plan["caption_lines"] = niche_pack["caption_lines"]
                    return ai_story_plan

        # 3b. Standard Multi-Clip / Short-Clip Sequencing Pool
        num_target_cuts = max(1, int(round(target_dur / avg_cut)))

        # Expand available pool by slicing video files if needed
        expanded_pool = []
        for c in initial_pool:
            expanded_pool.append(c)
            src_dur = float(c.get("source_duration") or 0.0)
            if c.get("media_type") == "video" and src_dur > 6.0:
                expanded_pool.append({
                    "filename": c["filename"],
                    "media_type": "video",
                    "source_duration": src_dur,
                    "start_trim": round(src_dur * 0.35, 1),
                    "end_trim": round(min(src_dur, src_dur * 0.35 + 3.5), 1),
                    "role": "body"
                })
                if src_dur > 11.0:
                    expanded_pool.append({
                        "filename": c["filename"],
                        "media_type": "video",
                        "source_duration": src_dur,
                        "start_trim": round(src_dur * 0.68, 1),
                        "end_trim": round(src_dur, 1),
                        "role": "body"
                    })

        # 4. Local Llama-3.2-3B Neural Directing
        hook_text = lang_defaults["hook_text"]
        reasoning = f"Directed for {effective_mood} mood with {pacing_mode} pacing across real footage cuts."
        retention_score = 94
        caption_text = lang_defaults["caption"]
        hashtags = list(lang_defaults["hashtags"])

        clip_names = [c["filename"] for c in expanded_pool[:8]]
        if self.ensure_loaded():
            try:
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an expert multilingual short-form video director for TikTok, Reels, and YouTube Shorts.
{lang_instr}
Analyze the user's requested mood and video clips to craft a compelling edit plan.

Creative Direction:
- Target Language: {lang_code} ({script_style})
- Requested Mood & Vibe: {effective_mood}
- Target Duration: {target_dur:.0f} seconds
- Pacing Style: {pacing_mode}
- Music Track: {active_music}
- Available Clips: {', '.join(clip_names)}

Direct the video:
1. Provide a scroll-stopping hook under 7 words in the target language tailored to this mood.
2. Provide a 1-sentence director explanation of your sequencing choices and pacing.
3. Provide an engaging social caption in the target language and 4 hashtags.

Respond ONLY with valid JSON matching this schema:
{{
  "hook_text": "opening hook under 7 words",
  "reasoning": "director rationale for mood and pacing",
  "retention_score": 95,
  "caption": "engaging post caption",
  "hashtags": ["#topic1", "#topic2", "#reels", "#shorts"]
}}
<|eot_id|><|start_header_id|>user<|end_header_id|>
Direct a {target_dur:.0f}s {effective_mood} edit in language '{lang_code}' using clips: {', '.join(clip_names)}.
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                resp = self._generate_raw(prompt, max_tokens=240)
                m = re.search(r"\{.*\}", resp, re.DOTALL)
                if m:
                    llm_data = json.loads(m.group(0))
                    hook_text = llm_data.get("hook_text", hook_text).strip().strip('"')
                    reasoning = llm_data.get("reasoning", reasoning)
                    retention_score = int(llm_data.get("retention_score", 95))
                    caption_text = llm_data.get("caption", caption_text)
                    if llm_data.get("hashtags"):
                        hashtags = llm_data.get("hashtags")
            except Exception as e:
                logger.warning(f"Llama-3.2-3B director inference error: {e}")

        # 5. Distribute durations across clips to hit exact target duration
        chosen_clips = expanded_pool[:num_target_cuts] if len(expanded_pool) >= num_target_cuts else expanded_pool
        num_c = max(1, len(chosen_clips))

        # Weight distribution
        if num_c == 1:
            durations = [target_dur]
        elif num_c == 2:
            durations = [round(target_dur * 0.45, 1), round(target_dur * 0.55, 1)]
        else:
            w_list = [0.85] + [1.0] * (num_c - 2) + [1.2]
            tot_w = sum(w_list)
            durations = [round((w / tot_w) * target_dur, 1) for w in w_list]

        final_clips = []
        for i, c in enumerate(chosen_clips):
            desired_d = durations[i] if i < len(durations) else avg_cut
            is_img = (c.get("media_type") == "image")
            src_dur = float(c.get("source_duration") or 4.0)

            if is_img:
                dur = round(max(0.5, desired_d), 1)
                s_trim = 0.0
                e_trim = dur
            else:
                fname = c.get("filename", "")
                vpath = os.path.join("temp", fname) if os.path.exists(os.path.join("temp", fname)) else os.path.join("assets", "media", fname)
                if not os.path.exists(vpath):
                    vpath = os.path.join("output", fname)

                if c.get("start_trim") is not None and float(c.get("start_trim") or 0.0) > 0:
                    s_trim = max(0.0, float(c.get("start_trim") or 0.0))
                    if s_trim >= src_dur - 0.2:
                        s_trim = 0.0
                    max_avail = max(0.2, src_dur - s_trim)
                    dur = round(max(0.3, min(max_avail, desired_d)), 1)
                    e_trim = round(min(src_dur, s_trim + dur), 1)
                    dur = round(e_trim - s_trim, 1)
                elif os.path.exists(vpath):
                    analysis = VisualFrameAnalyzer.analyze_clip_segments(vpath, desired_duration=desired_d)
                    s_trim = analysis.get("start_trim", 0.0)
                    e_trim = analysis.get("end_trim", min(src_dur, s_trim + desired_d))
                    dur = round(max(0.3, e_trim - s_trim), 1)
                else:
                    s_trim = 0.0
                    dur = round(min(src_dur, desired_d), 1)
                    e_trim = dur

            final_clips.append({
                "filename": c["filename"],
                "media_type": "image" if is_img else "video",
                "source_duration": src_dur,
                "duration": dur,
                "start_trim": s_trim,
                "end_trim": e_trim,
                "ken_burns": True,
                "speed": 1.0,
                "reframe_mode": c.get("reframe_mode", "smart_auto"),
                "zoom_level": c.get("zoom_level", 1.0),
                "role": "body"
            })

        # 6. Assign Contextual AI Transitions & Paired SFX between clips
        auto_sfx_cues = self._assign_transitions_and_sfx(final_clips, mood_lower)
        total_timeline_dur = round(sum(c["duration"] for c in final_clips), 1)
        src_fname = initial_pool[0].get("filename", "") if initial_pool else ""
        niche_prompt = (custom_mood_prompt or "").strip()
        tc_meta = self.generate_title_and_credits(
            source_name=src_fname,
            mood=effective_mood,
            transcript=niche_prompt or hook_text,
            hook_text=hook_text,
            language=lang_code,
            script_style=script_style,
        )

        # 7. Generate AI-directed niche captions & matching brand logo for B-roll / prompt-driven edits
        niche_pack = self._generate_niche_captions_and_branding(
            niche_prompt=niche_prompt or effective_mood,
            final_clips=final_clips,
            has_speech=False,
            tc_meta=tc_meta,
            explicit_prompt=bool(niche_prompt),
            language=lang_code,
            script_style=script_style,
        )

        return {
            "edited_clips": final_clips,
            "total_duration": total_timeline_dur,
            "music_duration": total_timeline_dur,
            "music_track": active_music,
            "video_mood": effective_mood,
            "sfx_cues": auto_sfx_cues,
            "has_intro_splash": True,
            "intro_splash_duration": float(tc_meta["title_card"].get("duration", 2.6)),
            "has_outro_splash": True,
            "outro_splash_duration": float(tc_meta["end_credits"].get("duration", 3.2)),
            "title_card": tc_meta["title_card"],
            "end_credits": tc_meta["end_credits"],
            "caption_lines": niche_pack["caption_lines"],
            "recommended_caption_mode": niche_pack["caption_mode"],
            "recommended_caption_preset": niche_pack["caption_preset"],
            "recommended_watermark": niche_pack["watermark"],
            "enable_watermark": niche_pack["enable_watermark"],
            "hook_text": niche_pack.get("hook_text") or hook_text,
            "reasoning": reasoning,
            "retention_score": retention_score,
            "caption": niche_pack.get("caption") or caption_text,
            "hashtags": niche_pack.get("hashtags") or hashtags,
        }

    def _generate_niche_captions_and_branding(
        self,
        niche_prompt: str,
        final_clips: List[Dict[str, Any]],
        has_speech: bool,
        tc_meta: Dict[str, Any],
        explicit_prompt: bool = False,
        language: Optional[str] = "en",
        script_style: str = "native",
    ) -> Dict[str, Any]:
        """
        Generates timed, clip-aligned niche captions + tailored brand/niche corner logo PNG
        and recommends matching caption preset/mode based on the user's prompt & language.
        """
        lang_code, lang_instr = self._language_directive(language, script_style)
        lang_defaults = self._default_copy_for_lang(lang_code, script_style)
        prompt_l = (niche_prompt or "").lower()
        accent = str((tc_meta.get("title_card") or {}).get("accent") or "amber")

        # Recommend fitting caption style preset
        if "slum art" in prompt_l or "slumart" in prompt_l:
            preset = "slumart"
        elif any(k in prompt_l for k in ("chill", "coffee", "lofi", "calm", "aesthetic", "luxury")):
            preset = "cinematic"
        elif any(k in prompt_l for k in ("tiktok", "minimal", "clean", "tech", "saas")):
            preset = "tiktok"
        elif any(k in prompt_l for k in ("mrbeast", "crazy", "challenge", "insane")):
            preset = "mrbeast"
        else:
            preset = "hormozi"

        # Compute exact timeline intervals [s, e] for each clip after xfade overlaps
        clip_spans: List[Dict[str, Any]] = []
        t_cur = 0.0
        for idx, c in enumerate(final_clips):
            dur = max(1.0, float(c.get("duration") or 3.0))
            tr = c.get("transition_out") or {}
            tr_d = float(tr.get("duration", 0.0) or 0.0) if (idx < len(final_clips) - 1 and tr.get("type", "cut") != "cut") else 0.0
            clip_spans.append({
                "idx": idx,
                "start": round(t_cur, 2),
                "end": round(t_cur + dur - min(tr_d * 0.5, dur * 0.3), 2),
                "filename": c.get("filename", f"clip_{idx + 1}"),
            })
            t_cur += max(0.3, dur - tr_d)

        # Decide whether AI-generated niche captions should be generated & burned
        wants_prompt_captions = (not has_speech) or explicit_prompt and any(
            k in prompt_l for k in ("caption", "subtitle", "sub", "text", "these are clips", "clips of", "niche", "about", "write", "make a video")
        )
        caption_mode = "ai_narrative" if wants_prompt_captions else "speech_only"

        # Decide logo / watermark selection
        wants_logo = explicit_prompt or any(k in prompt_l for k in ("logo", "brand", "watermark", "badge", "slum art"))
        chosen_watermark = "none"
        enable_wm = False
        if "slum art" in prompt_l or "slumart" in prompt_l:
            chosen_watermark = "slum_art_website_pill.png"
            enable_wm = True

        caption_lines: List[Dict[str, Any]] = []
        hook_override = ""
        social_caption = ""
        social_tags: List[str] = []

        if wants_prompt_captions and clip_spans:
            brand_name = ""
            brand_tag = ""
            raw_lines: List[str] = []

            if self.ensure_loaded():
                try:
                    n_lines = len(clip_spans)
                    clips_desc = "\n".join(
                        f"- Clip {cs['idx'] + 1} ({cs['end'] - cs['start']:.1f}s): {cs['filename']}"
                        for cs in clip_spans
                    )
                    llm_p = (
                        "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
                        "You are a viral multilingual short-form video scriptwriter & brand designer fluent in Telugu, Hindi, and English.\n"
                        f"{lang_instr}\n"
                        "Given a user prompt describing raw video clips and niche, write ONE punchy subtitle line "
                        "(4 to 8 words MAX, engaging progression: hook -> context -> payoff) for EACH clip.\n"
                        "Also design a concise brand mark name (1 to 3 words) and 2-word tagline matching the niche.\n"
                        "Respond ONLY with valid JSON:\n"
                        "{\n"
                        '  "clip_captions": ["line for clip 1", "line for clip 2"],\n'
                        '  "brand_name": "Short Brand Title",\n'
                        '  "brand_tagline": "NICHE EDITION",\n'
                        '  "social_caption": "1 sentence social post caption",\n'
                        '  "hashtags": ["#niche", "#reels", "#shorts", "#story"]\n'
                        "}\n"
                        "<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
                        f"Target Language: {lang_code} ({script_style})\n"
                        f"User Prompt / Niche: {niche_prompt}\n"
                        f"Clips ({n_lines} total):\n{clips_desc}\n"
                        "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
                    )
                    resp = self._generate_raw(llm_p, max_tokens=340)
                    m = re.search(r"\{.*\}", resp, re.DOTALL)
                    if m:
                        parsed = json.loads(m.group(0))
                        c_caps = parsed.get("clip_captions") or []
                        if isinstance(c_caps, list):
                            raw_lines = [str(x).strip() for x in c_caps if str(x).strip()]
                        brand_name = str(parsed.get("brand_name") or "").strip()
                        brand_tag = str(parsed.get("brand_tagline") or "").strip()
                        social_caption = str(parsed.get("social_caption") or "").strip()
                        if isinstance(parsed.get("hashtags"), list) and parsed["hashtags"]:
                            social_tags = [str(t) for t in parsed["hashtags"][:6]]
                except Exception as e:
                    logger.debug(f"Niche caption LLM fallback: {e}")

            if not raw_lines:
                if lang_code in ("te", "hi"):
                    defaults = lang_defaults["lines"]
                else:
                    clean_topic = re.sub(r"^(these are clips of|clips of|video of|about)\s+", "", niche_prompt, flags=re.IGNORECASE).strip()
                    topic_short = " ".join(clean_topic.split()[:5]) or "THIS STORY"
                    defaults = [
                        f"INSIDE {topic_short.upper()}",
                        "EVERY DETAIL TELLS A STORY",
                        "WATCH HOW IT COMES TOGETHER",
                        "CRAFTED FOR THE MOMENT",
                        "SHARE THIS WITH SOMEONE",
                    ]
                raw_lines = [defaults[i % len(defaults)] for i in range(len(clip_spans))]

            for idx, cs in enumerate(clip_spans):
                txt = raw_lines[idx] if idx < len(raw_lines) else raw_lines[-1]
                # Leave 0.12s breathing margin inside clip seam
                s_t = round(cs["start"] + 0.08, 2)
                e_t = round(max(s_t + 0.8, cs["end"] - 0.10), 2)
                caption_lines.append({"id": idx, "start": s_t, "end": e_t, "text": txt})

            hook_override = caption_lines[0]["text"] if caption_lines else ""

            if wants_logo and not enable_wm:
                b_name = brand_name or str((tc_meta.get("title_card") or {}).get("footer_tag") or "STUDIO BRIEF").title()
                b_tag = brand_tag or "CURATED SERIES"
                slug = re.sub(r"[^a-z0-9]+", "_", b_name.lower()).strip("_")[:24] or "custom_niche"
                wm_fname = f"ai_brand_{slug}.png"
                wm_path = os.path.join("assets", "watermarks", wm_fname)
                try:
                    from video_editor.title_credits_renderer import render_niche_logo_png
                    render_niche_logo_png(b_name, b_tag, accent, wm_path)
                    chosen_watermark = wm_fname
                    enable_wm = True
                except Exception as wm_err:
                    logger.warning(f"Niche logo render skipped: {wm_err}")

        return {
            "caption_lines": caption_lines,
            "caption_mode": caption_mode,
            "caption_preset": preset,
            "watermark": chosen_watermark,
            "enable_watermark": enable_wm,
            "hook_text": hook_override,
            "caption": social_caption,
            "hashtags": social_tags,
        }

    def _select_smart_music_track(
        self,
        vpath: Optional[str],
        mood_lower: str,
        effective_mood: str,
        music_preference: Optional[str],
        music_track: Optional[str],
        source_label: str = "",
    ) -> tuple[str, str]:
        """
        Checks existing source audio stems first so real music is respected instead of blinded
        by one hardcoded song. When picking a replacement bed, selects dynamically across
        all downloaded and catalog tracks using Llama-3.2-3B + semantic mood/topic fit.
        """
        pref = (music_preference or "auto_match").strip()
        if pref == "no_music" or pref == "none":
            return ("none", "User selected dialogue only.")
        if pref not in ("auto_match", "auto", "keep_original", "replace_music") and pref.endswith(".mp3"):
            return (pref, f"User explicitly requested {pref}.")

        # Step 1: Probe source footage via HDEMUCS to check existing background music
        if vpath and os.path.exists(vpath) and pref in ("auto_match", "auto", "keep_original"):
            try:
                from video_editor.audio_separator import AudioSeparator
                probe = AudioSeparator(temp_dir="temp").analyze_source_audio(vpath)
                if probe.get("has_meaningful_music") and float(probe.get("music_rms_db", -60.0)) > -27.5:
                    note = f"Preserved authentic original score ({probe['music_rms_db']:.1f} dB) sidechain-ducked under isolated voice."
                    return ("keep_original", note)
                if pref == "keep_original":
                    return ("keep_original", "Preserving original soundtrack stem per preference.")
            except Exception as e:
                logger.debug(f"Source music inspection skipped: {e}")

        if music_track and music_track not in ("viral_hype_beat.mp3", "none", "auto_match", "keep_original", "replace_music") and music_track.endswith(".mp3"):
            return (music_track, f"Selected {music_track}.")

        # Step 2: Dynamically choose across the full downloaded + catalog music library
        music_dir = os.path.abspath(os.path.join("assets", "music"))
        local_mp3s = sorted(f for f in os.listdir(music_dir) if f.endswith(".mp3")) if os.path.exists(music_dir) else []
        try:
            from video_editor.music_catalog import ONLINE_MUSIC_CATALOG, download_catalog_track
            catalog_by_file = {item["filename"]: item for item in ONLINE_MUSIC_CATALOG}
        except Exception:
            catalog_by_file = {}
            download_catalog_track = None

        # Filter relevant pool matching mood without collapsing to a single song
        if any(k in mood_lower for k in ("chill", "lofi", "lo-fi", "relax", "aesthetic", "coffee", "calm", "smooth")):
            preferred_pool = ["chill_wave.mp3", "local_forecast.mp3", "lofi_chill_vibe.mp3", "groove_grove.mp3", "airport_lounge.mp3"]
        elif any(k in mood_lower for k in ("dark", "gritty", "phonk", "drift", "underground", "raw", "night", "tense")):
            preferred_pool = ["hitman.mp3", "aggressive_phonk_2025.mp3", "district_four.mp3", "investigations.mp3", "volatile_reaction.mp3"]
        elif any(k in mood_lower for k in ("cinematic", "dramatic", "epic", "story", "documentary", "ambient", "inspir", "history", "ancient")):
            preferred_pool = ["echoes_of_time.mp3", "investigations.mp3", "call_to_adventure.mp3", "cinematic_ambient.mp3", "wallpaper.mp3"]
        elif any(k in mood_lower for k in ("funk", "upbeat", "playful", "vibrant", "retro", "party")):
            preferred_pool = ["carefree.mp3", "funkorama.mp3", "groove_grove.mp3", "district_four.mp3"]
        else:
            preferred_pool = ["district_four.mp3", "viral_hype_beat.mp3", "call_to_adventure.mp3", "funkorama.mp3"]

        available_pool = [f for f in preferred_pool if f in local_mp3s] or local_mp3s or ["cinematic_ambient.mp3"]

        if len(available_pool) > 1 and self.ensure_loaded():
            try:
                menu = "\n".join(
                    f"- {fn}: {catalog_by_file.get(fn, {}).get('genre', 'MUSIC')} — {catalog_by_file.get(fn, {}).get('description', fn)}"
                    for fn in available_pool
                )
                prompt = (
                    "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
                    "You are a film music supervisor. Pick the SINGLE best fitting soundtrack filename from the list below for this video.\n"
                    'Respond ONLY with JSON: {"filename": "exact_filename.mp3", "reason": "brief reason"}\n'
                    "<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
                    f"Source: {source_label}\nMood: {effective_mood}\nCandidate tracks:\n{menu}\n"
                    "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
                )
                raw = self._generate_raw(prompt, max_tokens=120)
                m = re.search(r"\{.*\}", raw, re.DOTALL)
                if m:
                    picked = str(json.loads(m.group(0)).get("filename", "")).strip()
                    if picked in available_pool:
                        return (picked, f"AI music supervisor matched {picked} to '{effective_mood}'.")
                    if picked in catalog_by_file and download_catalog_track:
                        dl = download_catalog_track(catalog_by_file[picked]["id"], music_dir)
                        return (dl["filename"], f"Downloaded and matched {dl['filename']}.")
            except Exception as e:
                logger.debug(f"Music LLM selector fallback: {e}")

        # Deterministic topic-hash rotation across available_pool so different videos vary cleanly
        idx = sum(ord(ch) for ch in (source_label + effective_mood)) % len(available_pool)
        chosen = available_pool[idx]
        return (chosen, f"Matched catalog score {chosen} for '{effective_mood}'.")

    def generate_title_and_credits(
        self,
        source_name: str,
        mood: str,
        transcript: str,
        hook_text: str,
        language: Optional[str] = "en",
        script_style: str = "native",
    ) -> Dict[str, Any]:
        """Use AI Director (Llama-3.2-3B) to craft 21st.dev title card + end credits metadata in EN/TE/HI."""
        lang_code, lang_instr = self._language_directive(language, script_style)
        lang_defaults = self._default_copy_for_lang(lang_code, script_style)
        accent = "amber"
        m_low = (mood or "").lower()
        if any(k in m_low for k in ("chill", "lofi", "calm", "ambient")):
            accent = "cyan"
        elif any(k in m_low for k in ("dark", "phonk", "gritty")):
            accent = "crimson"
        elif any(k in m_low for k in ("nature", "earth", "hope", "vibrant")):
            accent = "emerald"

        clean_stem = os.path.splitext(os.path.basename(source_name or "documentary_clip"))[0]
        clean_title_guess = clean_stem.replace("_unedited", "").replace("_", " ").title()
        snippet = " ".join((transcript or hook_text or "").split())[:650]

        if self.ensure_loaded():
            try:
                llama_prompt = (
                    "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
                    "You are an award-winning multilingual AI Director designing a 21st.dev opening title card and end credits.\n"
                    f"{lang_instr}\n"
                    "Respond ONLY with valid JSON matching this schema:\n"
                    "{\n"
                    '  "eyebrow": "SHORT CATEGORY TAG (max 4 words)",\n'
                    '  "headline": "PUNCHY TITLE (3 to 7 words in target language)",\n'
                    '  "accent_word": "ONE KEYWORD FROM HEADLINE",\n'
                    '  "subtitle": "Compelling 1-sentence hook in target language under 95 chars",\n'
                    '  "footer_tag": "SHORT TOPIC TAG (2-4 words)",\n'
                    '  "source_credit": "Broadcaster or Creator inferred from filename/context",\n'
                    '  "topic_credit": "Featured Subject or Theme (max 6 words)"\n'
                    "}\n"
                    "<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
                    f"Target Language: {lang_code} ({script_style})\nSource file: {clean_stem}\nMood: {mood}\nTranscript excerpt: \"{snippet}\"\n"
                    "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
                )
                raw = self._generate_raw(llama_prompt, max_tokens=240)
                match = re.search(r"\{.*\}", raw, re.DOTALL)
                if match:
                    data = json.loads(match.group(0))
                    headline = str(data.get("headline") or "").strip()
                    if headline and len(headline.split()) >= 2:
                        src_credit = str(data.get("source_credit") or clean_title_guess).strip()
                        topic_credit = str(data.get("topic_credit") or headline).strip()
                        return {
                            "title_card": {
                                "eyebrow": str(data.get("eyebrow") or "FEATURED SERIES")[:44],
                                "headline": headline[:64],
                                "accent_word": str(data.get("accent_word") or headline.split()[-1]).strip(),
                                "subtitle": str(data.get("subtitle") or hook_text or lang_defaults["hook_text"])[:105],
                                "footer_tag": str(data.get("footer_tag") or "STUDIO CUT")[:32],
                                "accent": accent,
                                "duration": 2.6,
                            },
                            "end_credits": {
                                "eyebrow": "END CREDITS",
                                "title": "CREDITS",
                                "credits": [
                                    {"role": "FEATURED STORY", "name": topic_credit[:52]},
                                    {"role": "ORIGINAL SOURCE", "name": src_credit[:52]},
                                    {"role": "AI DIRECTION & EDIT", "name": "Studio AI Director"},
                                    {"role": "SOUND & CAPTIONS", "name": "Broadcast Mix + Multilingual ASR"},
                                ],
                                "footer_note": "TEMPLATE STUDIO PRODUCTION",
                                "accent": accent,
                                "duration": 3.2,
                            },
                        }
            except Exception as e:
                logger.warning("Title/credits LLM fallback triggered: %s", e)

        fallback_headline = hook_text or lang_defaults["hook_text"]
        if lang_code == "en" and not hook_text:
            fallback_headline = clean_title_guess or "THE UNTOLD STORY"
        return {
            "title_card": {
                "eyebrow": "FEATURED CUT" if lang_code == "en" else ("ప్రత్యేక కథనం" if lang_code == "te" and script_style == "native" else ("विशेष प्रस्तुति" if lang_code == "hi" and script_style == "native" else "FEATURED CUT")),
                "headline": str(fallback_headline)[:52],
                "accent_word": (str(fallback_headline).split()[-1] if str(fallback_headline).split() else ""),
                "subtitle": str(lang_defaults["caption"])[:105],
                "footer_tag": lang_code.upper() + " EDITION",
                "accent": accent,
                "duration": 2.6,
            },
            "end_credits": {
                "eyebrow": "END CREDITS",
                "title": "CREDITS",
                "credits": [
                    {"role": "FEATURED STORY", "name": (clean_title_guess or "Narrated Feature")[:52]},
                    {"role": "ORIGINAL SOURCE", "name": clean_title_guess[:52]},
                    {"role": "AI DIRECTION & STEM MIX", "name": "Llama-3.2 AI Director + HDEMUCS"},
                    {"role": "SOUND & CAPTIONS", "name": "Studio SFX + Whisper Timing"},
                ],
                "footer_note": "DIRECTED BY SLUM ART AI STUDIO",
                "accent": accent,
                "duration": 3.2,
            },
        }

    def _assign_transitions_and_sfx(self, final_clips: List[Dict[str, Any]], mood_lower: str) -> List[Dict[str, Any]]:
        """Assigns contextual AI transitions and frame-accurate acoustic SFX cues across timeline cuts."""
        auto_sfx_cues: List[Dict[str, Any]] = []
        accum_time = 0.0

        for i in range(len(final_clips)):
            c_dur = float(final_clips[i]["duration"])
            if i < len(final_clips) - 1:
                if any(k in mood_lower for k in ("chill", "lofi", "relax", "calm", "smooth")):
                    t_type = "fade" if i % 2 == 0 else "smoothleft"
                    t_dur = 0.45
                    t_sfx = "none"
                elif any(k in mood_lower for k in ("dark", "gritty", "phonk", "raw", "night")):
                    opts = [
                        ("fadewhite", 0.3, "whip_pan_swish"),
                        ("pixelize", 0.35, "vinyl_scratch_stop"),
                        ("slideleft", 0.3, "whoosh_fast"),
                        ("wipeleft", 0.35, "bass_drop_thud"),
                    ]
                    t_type, t_dur, t_sfx = opts[i % len(opts)]
                elif any(k in mood_lower for k in ("cinematic", "dramatic", "epic", "story", "documentary", "inspir")):
                    if i == len(final_clips) - 2:
                        t_type, t_dur, t_sfx = ("fadewhite", 0.28, "sub_boom_impact")
                    else:
                        opts = [
                            ("slideleft", 0.30, "whip_pan_swish"),
                            ("zoomin", 0.28, "whoosh_fast"),
                            ("fade", 0.35, "cinema_riser"),
                        ]
                        t_type, t_dur, t_sfx = opts[i % len(opts)]
                else:
                    opts = [
                        ("slideleft", 0.35, "whoosh_fast"),
                        ("zoomin", 0.3, "whip_pan_swish"),
                        ("wiperight", 0.35, "whoosh_fast"),
                        ("fadewhite", 0.25, "camera_shutter_snap"),
                        ("wipeleft", 0.35, "whoosh_fast"),
                    ]
                    t_type, t_dur, t_sfx = opts[i % len(opts)]

                next_dur = float(final_clips[i + 1]["duration"])
                t_dur = round(min(t_dur, min(c_dur, next_dur) * 0.4), 2)
                t_dur = max(0.15, t_dur)

                final_clips[i]["transition_out"] = {
                    "type": t_type,
                    "duration": t_dur,
                    "sfx": t_sfx,
                }

                # Account for xfade overlap when computing exact cut seam timestamp
                cut_seam = accum_time + c_dur - t_dur
                if t_sfx and t_sfx != "none":
                    if t_sfx == "cinema_riser":
                        cue_t = round(max(0.0, cut_seam - 1.15), 2)
                    else:
                        cue_t = round(max(0.0, cut_seam - t_dur * 0.45), 2)
                    auto_sfx_cues.append({
                        "id": t_sfx,
                        "time": cue_t,
                        "gain": 0.26,
                    })
                accum_time = cut_seam
            else:
                final_clips[i]["transition_out"] = {
                    "type": "cut",
                    "duration": 0.0,
                    "sfx": "none",
                }
        return auto_sfx_cues

    def _plan_single_video_story_edit(
        self,
        vpath: str,
        fname: str,
        src_dur: float,
        target_dur: float,
        pacing_mode: str,
        effective_mood: str,
        mood_lower: str,
        active_music: str,
    ) -> Optional[Dict[str, Any]]:
        """
        Uses AudioTranscriber + Llama-3.2-3B to extract complete spoken story beats from a
        long-form video, sequence the strongest narrative arc within target_dur, and preserve
        clean sentence boundaries without clipping dialogue mid-word.
        """
        try:
            from video_editor.audio_transcriber import AudioTranscriber
            from video_editor.reframer import get_video_dimensions

            transcriber = AudioTranscriber()
            tdata = transcriber.transcribe_with_words(vpath)
            segments = tdata.get("segments", [])
            if len(segments) < 2:
                return None

            # Group consecutive spoken segments into complete sentence story beats (<= ~15s per beat)
            beats: List[Dict[str, Any]] = []
            cur_segs: List[Dict[str, Any]] = []
            for seg in segments:
                if not cur_segs:
                    cur_segs.append(seg)
                    continue
                gap = seg["start"] - cur_segs[-1]["end"]
                cur_span = seg["end"] - cur_segs[0]["start"]
                prev_text = cur_segs[-1]["text"].strip()
                ends_sentence = prev_text.endswith((".", "!", "?"))
                if gap > 1.1 or (ends_sentence and cur_span >= 6.0) or cur_span > 14.5:
                    beats.append({
                        "start": max(0.0, round(cur_segs[0]["start"] - 0.18, 2)),
                        "end": min(src_dur, round(cur_segs[-1]["end"] + 0.18, 2)),
                        "text": " ".join(s["text"].strip() for s in cur_segs),
                    })
                    cur_segs = [seg]
                else:
                    cur_segs.append(seg)
            if cur_segs:
                beats.append({
                    "start": max(0.0, round(cur_segs[0]["start"] - 0.18, 2)),
                    "end": min(src_dur, round(cur_segs[-1]["end"] + 0.20, 2)),
                    "text": " ".join(s["text"].strip() for s in cur_segs),
                })

            # Exclude non-English segments (typically subtitled foreign-language cutaways) when primary narration is English
            non_eng_tokens = {"el", "la", "los", "las", "del", "para", "por", "con", "una", "estas", "como", "lugares", "muy", "entre", "sobre"}
            filtered_beats = []
            for b in beats:
                words_lower = [re.sub(r"[^a-z]", "", w.lower()) for w in b["text"].split()]
                if sum(1 for w in words_lower if w in non_eng_tokens) >= 2:
                    continue
                filtered_beats.append(b)
            if filtered_beats:
                beats = filtered_beats

            for idx, b in enumerate(beats):
                b["id"] = idx
                b["duration"] = round(b["end"] - b["start"], 2)

            if not beats:
                return None

            is_slum_art_clip = "slum" in (fname or "").lower()
            selected_indices: List[int] = []
            hook_text = beats[0]["text"][:60]
            reasoning = f"Selected {len(beats)} dialogue beats using local speech transcription and narrative pacing."
            retention_score = 94
            default_tags = ["#SlumArt", "#StreetArt", "#MyFreedomDay", "#Shorts"] if is_slum_art_clip else ["#Documentary", "#Storytelling", "#Discovery", "#Shorts"]
            caption_text = f"{beats[0]['text']} {default_tags[0]}"
            hashtags = list(default_tags)

            if self.ensure_loaded():
                try:
                    beats_summary = "\n".join(
                        f"[{b['id']}] ({b['duration']:.1f}s, {b['start']:.1f}s-{b['end']:.1f}s): {b['text']}"
                        for b in beats[:35]
                    )
                    prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an elite documentary and short-form vertical video editor.
Select an ordered sequence of numbered story beats from the transcript below to build a cohesive, high-retention ~{target_dur:.0f}s vertical edit matching mood "{effective_mood}".

Rules:
- Start with the strongest opening hook beat (usually beat 0 if it sets the stage).
- Include the core mission / quote AND the emotional climax / payoff near the end.
- Avoid reporter sign-off cutoffs (like half-finished names at the very end).
- Keep beats in chronological order so the story builds naturally.
- Aim for total duration roughly near {target_dur:.0f}s (between {max(15, target_dur * 0.75):.0f}s and {target_dur * 1.18:.0f}s).

Respond ONLY with valid JSON matching:
{{
  "selected_beats": [0, 1, 2],
  "hook_text": "punchy hook under 8 words",
  "reasoning": "1 sentence explaining why this sequence creates maximum emotional retention",
  "retention_score": 95,
  "caption": "engaging social post caption",
  "hashtags": ["#SlumArt", "#StreetArt", "#Inspiration", "#Shorts"]
}}
<|eot_id|><|start_header_id|>user<|end_header_id|>
Story beats from {fname} ({src_dur:.1f}s):
{beats_summary}
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                    resp = self._generate_raw(prompt, max_tokens=300)
                    m = re.search(r"\{.*\}", resp, re.DOTALL)
                    if m:
                        llm_data = json.loads(m.group(0))
                        raw_idxs = [int(i) for i in llm_data.get("selected_beats", []) if isinstance(i, (int, float, str)) and str(i).isdigit()]
                        valid_idxs = []
                        for i in sorted(set(raw_idxs)):
                            if 0 <= i < len(beats):
                                valid_idxs.append(i)
                        if len(valid_idxs) >= 2:
                            selected_indices = valid_idxs
                        hook_text = str(llm_data.get("hook_text", hook_text)).strip().strip('"')
                        reasoning = str(llm_data.get("reasoning", reasoning)).strip()
                        retention_score = int(llm_data.get("retention_score", retention_score))
                        caption_text = str(llm_data.get("caption", caption_text)).strip()
                        if llm_data.get("hashtags"):
                            hashtags = llm_data["hashtags"]
                except Exception as e:
                    logger.warning(f"LLM story beat selection error, using deterministic narrative arc: {e}")

            # Deterministic narrative-arc fallback if LLM missed or selected too short/long
            tot_sel_dur = sum(beats[i]["duration"] for i in selected_indices) if selected_indices else 0.0
            if not selected_indices or tot_sel_dur < min(12.0, target_dur * 0.45):
                selected_indices = []
                acc = 0.0
                # Pick beat 0 (hook), last complete inspirational beat, then fill chronologically from middle/climax
                cand_order = [0] + list(range(len(beats) - 2, 0, -1))
                chosen_set = set()
                for idx in cand_order:
                    if idx < 0 or idx >= len(beats):
                        continue
                    # Skip fragmentary reporter sign-off tails (<3s at the very end)
                    if idx == len(beats) - 1 and beats[idx]["duration"] < 3.0:
                        continue
                    if acc + beats[idx]["duration"] <= target_dur * 1.15 or not selected_indices:
                        chosen_set.add(idx)
                        acc += beats[idx]["duration"]
                        if acc >= target_dur * 0.90:
                            break
                selected_indices = sorted(chosen_set)

            # Avoid tiny fragmentary sign-off tails (< 3.5s at end containing reporter sign-off)
            if len(selected_indices) > 2:
                last_b = beats[selected_indices[-1]]
                if last_b["duration"] < 3.5 and "cnn" in last_b["text"].lower():
                    selected_indices.pop()

            from video_editor.reframer import detect_subject_target_x
            from video_editor.subtitle_generator import SubtitleGenerator

            reframe = "smart_auto"
            final_clips = []
            preview_caption_lines = []
            tl_cursor = 0.0
            for c_pos, idx in enumerate(selected_indices):
                b = beats[idx]
                c_dur = round(b["end"] - b["start"], 2)
                beat_target_x = detect_subject_target_x(vpath, float(b["start"]), float(b["end"]))
                final_clips.append({
                    "filename": fname,
                    "media_type": "video",
                    "source_duration": src_dur,
                    "duration": c_dur,
                    "start_trim": b["start"],
                    "end_trim": b["end"],
                    "ken_burns": True,
                    "speed": 1.0,
                    "reframe_mode": reframe,
                    "zoom_level": 1.0,
                    "target_x": beat_target_x,
                    "role": "body",
                    "beat_text": b["text"],
                })
                # Populate timeline-relative preview caption lines from Whisper speech segments
                for seg in segments:
                    if seg["end"] > b["start"] and seg["start"] < b["end"]:
                        rel_s = max(0.0, seg["start"] - b["start"]) + tl_cursor
                        rel_e = min(c_dur, seg["end"] - b["start"]) + tl_cursor
                        if rel_e > rel_s + 0.15:
                            cleaned_txt = " ".join(
                                w["word"] for w in SubtitleGenerator.clean_words(
                                    [{"word": tok, "start": rel_s, "end": rel_e} for tok in seg["text"].split()]
                                )
                            )
                            preview_caption_lines.append({
                                "id": len(preview_caption_lines),
                                "start": round(rel_s, 2),
                                "end": round(rel_e, 2),
                                "text": cleaned_txt or seg["text"].strip(),
                            })
                tl_cursor += c_dur

            auto_sfx_cues = self._assign_transitions_and_sfx(final_clips, mood_lower)
            total_timeline_dur = round(sum(c["duration"] for c in final_clips), 1)
            combined_beat_txt = " ".join(c.get("beat_text", "") for c in final_clips)
            tc_meta = self.generate_title_and_credits(
                source_name=fname,
                mood=effective_mood,
                transcript=combined_beat_txt,
                hook_text=hook_text,
            )

            return {
                "edited_clips": final_clips,
                "total_duration": total_timeline_dur,
                "music_duration": total_timeline_dur,
                "music_track": active_music,
                "video_mood": effective_mood,
                "sfx_cues": auto_sfx_cues,
                "has_intro_splash": True,
                "intro_splash_duration": float(tc_meta["title_card"].get("duration", 2.6)),
                "has_outro_splash": True,
                "outro_splash_duration": float(tc_meta["end_credits"].get("duration", 3.2)),
                "title_card": tc_meta["title_card"],
                "end_credits": tc_meta["end_credits"],
                "caption_lines": preview_caption_lines,
                "recommended_caption_mode": "speech_only",
                "recommended_caption_preset": "hormozi",
                "recommended_watermark": "none",
                "enable_watermark": False,
                "hook_text": hook_text,
                "reasoning": reasoning,
                "retention_score": retention_score,
                "caption": caption_text,
                "hashtags": hashtags,
            }
        except Exception as e:
            logger.warning(f"Single-video AI story planner fallback: {e}")
            return None

    def generate_fleet_captions(
        self,
        topic: str = "street art transformation",
        platform: str = "whatsapp",
        count: int = 5,
        tone: str = "viral_hype"
    ) -> List[Dict[str, Any]]:
        """
        Generates distinct viral caption variants with hooks and hashtag clusters
        using local Llama-3.2-3B (or high-retention algorithmic templates).
        Supports {name} placeholder for contact personalization.
        """
        base_hashtag_clusters = [
            ["#slumart", "#streetart", "#viral", "#arttok", "#muralart"],
            ["#undergroundart", "#creativity", "#graffitiart", "#spraypaint", "#trending"],
            ["#urbanart", "#rawtalent", "#transformation", "#artreveal", "#reelsviral"],
            ["#streetmural", "#dubaistreetart", "#visualart", "#foryoupage", "#artprocess"],
            ["#publicart", "#artrevolution", "#streetarteverywhere", "#viralshort", "#explorepage"]
        ]

        is_dm = platform.lower() in ("whatsapp", "dm", "direct")
        fallback_templates = [
            {
                "hook": "Check this out",
                "caption": "Yo {name} check this out real quick",
                "hashtags": [] if is_dm else base_hashtag_clusters[0]
            },
            {
                "hook": "Saw this and thought of you",
                "caption": "Hey {name} saw this and immediately thought of you",
                "hashtags": [] if is_dm else base_hashtag_clusters[1]
            },
            {
                "hook": "What do you think of this?",
                "caption": "Yo {name} what do you think of this piece?",
                "hashtags": [] if is_dm else base_hashtag_clusters[2]
            },
            {
                "hook": "Quick look at what we made",
                "caption": "Hey {name} quick peek at what we just finished on the wall",
                "hashtags": [] if is_dm else base_hashtag_clusters[3]
            },
            {
                "hook": "Let me know your thoughts",
                "caption": "Yo {name} let me know what you think of this",
                "hashtags": [] if is_dm else base_hashtag_clusters[4]
            },
            {
                "hook": "Just wrapped this up",
                "caption": "Hey {name} hope you're good! Look at this transformation",
                "hashtags": [] if is_dm else base_hashtag_clusters[0]
            }
        ]

        results = []

        if self.ensure_loaded():
            try:
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are a viral social media director generating high-converting short messages for {platform.upper()} (WhatsApp DMs, Instagram Reels, TikTok).
Tone: {tone}. Topic: {topic}.
Rules:
- Generate {count} UNIQUE phrasing variants.
- Each variant must include a curiosity hook and natural conversational body text.
- Include {{name}} placeholder for contact personalization.
- Provide 3-5 high-engagement hashtags per variant.
- Return ONLY valid JSON with schema:
{{
  "variants": [
    {{
      "hook": "opening curiosity hook",
      "caption": "conversational body text with {{name}} placeholder",
      "hashtags": ["#tag1", "#tag2", "#tag3"]
    }}
  ]
}}
<|eot_id|><|start_header_id|>user<|end_header_id|>
Generate {count} viral variants for topic: {topic}.
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                resp = self._generate_raw(prompt, max_tokens=600)
                m = re.search(r"\{.*\}", resp, re.DOTALL)
                if m:
                    data = json.loads(m.group(0))
                    variants = data.get("variants", [])
                    for idx, v in enumerate(variants[:count]):
                        hook = v.get("hook", "").strip()
                        cap = v.get("caption", "").strip()
                        tags = v.get("hashtags", base_hashtag_clusters[idx % len(base_hashtag_clusters)])
                        tag_str = " ".join(tags) if tags else ""
                        full = f"{cap} {tag_str}".strip()
                        results.append({
                            "variant_id": idx + 1,
                            "hook": hook,
                            "caption": cap,
                            "hashtags": tags,
                            "full_text": full
                        })
            except Exception as e:
                logger.warning(f"MLX caption generation error: {e}")

        # If LLM didn't return enough variants, fill from fallback
        if len(results) < count:
            for idx in range(len(results), count):
                item = fallback_templates[idx % len(fallback_templates)]
                tags = item["hashtags"]
                tag_str = " ".join(tags)
                full = f"{item['caption']} {tag_str}".strip()
                results.append({
                    "variant_id": idx + 1,
                    "hook": item["hook"],
                    "caption": item["caption"],
                    "hashtags": tags,
                    "full_text": full
                })

        return results

    def rewrite_human_text(
        self,
        text: str,
        platform: str = "whatsapp",
        tone: str = "casual"
    ) -> str:
        """
        Rewrites a message to sound 100% like a real human texting a friend.
        Ultra-short (under 12 words), zero marketing cringe, preserves {name}, {username}, {phone}.
        """
        if not text or not text.strip():
            return "Hey {name}, what's up?"

        cleaned_text = text.strip()

        if self.ensure_loaded():
            try:
                prompt = f"""<|begin_of_text|><|start_header_id|>system<|end_header_id|>
You are an authentic person texting a friend on {platform.upper()}.
Rewrite the user's message to sound 100% natural, casual, authentic, and short (under 12 words).
Rules:
- Sound like a real person texting from their phone, not an AI or marketing bot.
- Keep it super short (under 12 words).
- PRESERVE {{name}}, {{username}}, and {{phone}} placeholders exactly as they are.
- NO hashtags. NO robotic or corporate phrases.
- Return ONLY the single rewritten sentence, nothing else.
<|eot_id|><|start_header_id|>user<|end_header_id|>
Rewrite: {cleaned_text}
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""
                resp = self._generate_raw(prompt, max_tokens=40).strip()
                resp = resp.strip('"').strip("'").split("\n")[0].strip()
                if resp and len(resp) > 3:
                    return resp
            except Exception as e:
                logger.warning(f"MLX human rewrite error: {e}")

        # Human-like algorithmic fallbacks
        has_name = "{name}" in cleaned_text
        has_username = "{username}" in cleaned_text
        tag = "{username}" if has_username else ("{name}" if has_name else "")

        if "wassup" in cleaned_text.lower() or "what's up" in cleaned_text.lower() or "sup" in cleaned_text.lower():
            return f"Yo {tag} what's up?".replace("  ", " ").strip()
        if "check" in cleaned_text.lower() or "look" in cleaned_text.lower() or "watch" in cleaned_text.lower():
            return f"Hey {tag} check this out real quick".replace("  ", " ").strip()
        if "think" in cleaned_text.lower() or "opinion" in cleaned_text.lower():
            return f"Yo {tag} what do you think of this?".replace("  ", " ").strip()

        return f"Hey {tag} hope you're good! Look at this".replace("  ", " ").strip()



