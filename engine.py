#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
engine.py —— Qwen3-TTS 本地克隆引擎

设计要点：
1. 一次克隆、永久复用
   `create_voice_clone_prompt()` 的产物（声纹 + 声学 token）序列化到 voices/<名字>.qwen3tts，
   以后合成直接 load，**不再重复分析参考音频**。
   若该 torch 版本无法 pickle，自动降级为保存参考音频 + 原文，加载时重算（行为一致，只是慢一点）。

2. 按行合成、按内容命名
   一行一句 → 一个 mp3，文件名 = 序号 + 朗读内容（清洗非法字符、限长），
   重名自动追加 _2/_3，并写 manifest.json 记录原始文本，方便回溯。

3. 可 Mock
   TTS_MOCK=1 时完全不加载模型，生成同长度提示音，用于验证界面/接口/落盘逻辑。
"""
from __future__ import annotations

import array
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import wave
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Iterable, Optional

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"

DEFAULT_CONFIG: dict = {
    "model_id": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    "model_dir": "",
    "device": "auto",          # auto / cuda:0 / mps / cpu
    "dtype": "auto",           # auto / bf16 / fp16 / fp32
    "attn": "auto",            # auto = sdpa（跨平台最稳）
    "language": "Chinese",
    "use_modelscope": True,
    "voices_dir": "voices",
    "output_dir": "output",
    "max_chars_per_file": 40,
    "batch_size": 4,
    "mp3_bitrate": "192k",
    "post": {
        "enabled": True,
        "semitone": -1.5,
        "tempo": 0.94,
        "hall": True,
    },
}


# --------------------------------------------------------------------------- #
# 设备 / 精度 / 注意力实现：三平台自动适配
# --------------------------------------------------------------------------- #
def resolve_device(cfg: dict) -> str:
    """auto -> CUDA > Apple MPS > CPU"""
    want = (cfg.get("device") or "auto").strip()
    if want and want.lower() != "auto":
        return want
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda:0"
        mps = getattr(torch.backends, "mps", None)
        if mps is not None and mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def resolve_dtype(cfg: dict, device: str) -> str:
    """auto -> CUDA:bf16 / MPS:fp16 / CPU:fp32"""
    want = (cfg.get("dtype") or "auto").strip().lower()
    alias = {"float16": "fp16", "float32": "fp32", "bfloat16": "bf16"}
    want = alias.get(want, want)
    if want in ("bf16", "fp16", "fp32"):
        return want
    if device.startswith("cuda"):
        return "bf16"
    if device == "mps":
        return "fp16"
    return "fp32"


def resolve_attn(cfg: dict, device: str) -> str:
    """auto -> sdpa；flash_attention_2 只在 CUDA 上保留"""
    want = (cfg.get("attn") or "auto").strip().lower()
    if want in ("flash_attention_2", "flash-attn", "fa2"):
        return "flash_attention_2" if device.startswith("cuda") else "sdpa"
    if want in ("sdpa", "eager"):
        return want
    return "sdpa"

ROYAL_INSTRUCT_HINT = (
    "提示：文本层面多用「朕」、四字短句、书面文言、句尾下沉，模型自然读出气势。"
)

_INVALID_FS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def safe_filename(text: str, maxlen: int = 40) -> str:
    """把一句台词变成 Windows 合法文件名（保留中文标点，只清真正非法的字符）"""
    s = unicodedata.normalize("NFC", text or "")
    s = _INVALID_FS.sub("", s)
    s = re.sub(r"\s+", "_", s.strip())
    s = s.strip("._- ")
    if len(s) > maxlen:
        s = s[:maxlen].rstrip("._- ")
    return s or "audio"


def ffmpeg_exe() -> Optional[str]:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def build_post_chain(semitone: float, tempo: float, hall: bool) -> str:
    """帝王后期：降调 + 胸腔共鸣 + 去浑浊 + 压缩 + 大殿混响 + 限幅"""
    parts: list[str] = []
    if semitone:
        r = 2 ** (semitone / 12.0)
        parts += [f"asetrate=24000*{r:.6f}", "aresample=24000", f"atempo={1 / r:.6f}"]
    if tempo and abs(tempo - 1.0) > 1e-6:
        parts.append(f"atempo={tempo:.4f}")
    parts += [
        "highpass=f=70",
        "equalizer=f=110:t=q:w=1.1:g=4.5",
        "equalizer=f=280:t=q:w=1.6:g=-2.5",
        "equalizer=f=3200:t=q:w=2:g=1.5",
        "acompressor=threshold=-20dB:ratio=3:attack=10:release=250:makeup=2",
    ]
    if hall:
        parts.append("aecho=0.85:0.9:70|130:0.22|0.12")
    parts.append("alimiter=limit=0.95")
    return ",".join(parts)


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            for k, v in user.items():
                if k == "post" and isinstance(v, dict):
                    cfg["post"].update(v)
                else:
                    cfg[k] = v
        except Exception:
            pass
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def _mock_wav(path: Path, text: str, sr: int = 24000) -> None:
    """Mock：按字数生成一段带起伏的正弦音，用来验证全链路"""
    dur = max(0.6, min(6.0, len(text) * 0.18))
    n = int(sr * dur)
    buf = array.array("h")
    for i in range(n):
        t = i / sr
        env = min(1.0, t / 0.05) * min(1.0, (dur - t) / 0.08)
        buf.append(int(6000 * env * math.sin(2 * math.pi * 180 * t)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(buf.tobytes())


# --------------------------------------------------------------------------- #
# 音色（克隆结果）元数据
# --------------------------------------------------------------------------- #
@dataclass
class VoiceMeta:
    name: str
    created_at: str
    ref_audio: str = ""
    ref_text: str = ""
    x_vector_only: bool = False
    prompt_file: str = ""
    mode: str = "prompt"          # prompt = 已序列化；recompute = 加载时重算
    duration_sec: float = 0.0

    def to_json(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- #
# 任务状态
# --------------------------------------------------------------------------- #
@dataclass
class LineState:
    index: int
    text: str
    status: str = "pending"       # pending / running / done / failed / skipped
    file: str = ""
    error: str = ""
    seconds: float = 0.0


@dataclass
class Job:
    id: str
    voice: str
    lines: list[LineState] = field(default_factory=list)
    status: str = "pending"       # pending / running / done / failed / cancelled
    error: str = ""
    out_dir: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0
    cancel: threading.Event = field(default_factory=threading.Event)

    def snapshot(self) -> dict:
        done = sum(1 for l in self.lines if l.status in ("done", "failed", "skipped"))
        return {
            "id": self.id,
            "voice": self.voice,
            "status": self.status,
            "error": self.error,
            "out_dir": self.out_dir,
            "total": len(self.lines),
            "done": done,
            "elapsed": round((self.finished_at or time.time()) - (self.started_at or time.time()), 2)
            if self.started_at else 0,
            "lines": [
                {"index": l.index, "text": l.text, "status": l.status,
                 "file": l.file, "error": l.error, "seconds": round(l.seconds, 2)}
                for l in self.lines
            ],
        }


# --------------------------------------------------------------------------- #
# 引擎
# --------------------------------------------------------------------------- #
class Engine:
    def __init__(self, cfg: Optional[dict] = None):
        self.cfg = cfg or load_config()
        self.voices_dir = (ROOT / self.cfg["voices_dir"]).resolve()
        self.output_dir = (ROOT / self.cfg["output_dir"]).resolve()
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.mock = os.environ.get("TTS_MOCK") == "1"
        self._model = None
        self._model_lock = threading.Lock()
        self._prompt_cache: dict[str, object] = {}
        self._prompt_lock = threading.Lock()
        self._cancelled = threading.Event()   # 保留给外部（app 用 job.cancel）
        self._fallback = ""

        # 三平台自适应：CUDA / Apple MPS / CPU（MOCK 模式不碰 torch，避免拖慢启动）
        if self.mock:
            self.device, self.dtype, self.attn = "cpu", "fp32", "sdpa"
        else:
            self.device = resolve_device(self.cfg)
            self.dtype = resolve_dtype(self.cfg, self.device)
            self.attn = resolve_attn(self.cfg, self.device)

    # ---------------- 模型 ----------------
    @property
    def model_loaded(self) -> bool:
        return self._model is not None

    def platform_info(self) -> dict:
        return {
            "device": self.device,
            "dtype": self.dtype,
            "attn": self.attn,
            "fallback": self._fallback,
            "platform": sys.platform,
        }

    def resolve_model_path(self) -> str:
        md = (self.cfg.get("model_dir") or "").strip()
        if md and Path(md).exists():
            return md
        if self.cfg.get("use_modelscope"):
            try:
                from modelscope import snapshot_download
                return snapshot_download(
                    self.cfg["model_id"],
                    cache_dir=str(ROOT / "models"),
                )
            except Exception as e:
                print(f"[warn] ModelScope 拉取失败，回退 HuggingFace：{e}", flush=True)
        return self.cfg["model_id"]

    def ensure_model(self):
        if self.mock:
            return None
        with self._model_lock:
            if self._model is not None:
                return self._model
            import torch
            from qwen_tts import Qwen3TTSModel

            device = self.device
            dtype_name = self.dtype
            attn = self.attn
            dtype = {"bf16": torch.bfloat16, "fp16": torch.float16,
                     "fp32": torch.float32}[dtype_name]
            path = self.resolve_model_path()
            print(f"[model] device={device} dtype={dtype_name} attn={attn}", flush=True)
            print(f"[model] loading {path}", flush=True)
            try:
                self._model = Qwen3TTSModel.from_pretrained(
                    path,
                    device_map=device,
                    dtype=dtype,
                    attn_implementation=attn,
                )
            except Exception as e:
                # Apple Silicon / CPU 上 bf16、flash-attn 都可能不被支持，退一步再试
                if dtype is not torch.float32 or attn != "sdpa":
                    print(f"[warn] 首次加载失败（{e}），退回 float32 + sdpa 重试", flush=True)
                    self._model = Qwen3TTSModel.from_pretrained(
                        path, device_map=device, dtype=torch.float32,
                        attn_implementation="sdpa",
                    )
                    self._fallback = "float32+sdpa"
                else:
                    raise
            print("[model] ready", flush=True)
            return self._model

    # ---------------- 音色库 ----------------
    def _voice_meta_path(self, name: str) -> Path:
        return self.voices_dir / f"{safe_filename(name, 60)}.json"

    def list_voices(self) -> list[dict]:
        out = []
        for p in sorted(self.voices_dir.glob("*.json")):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                continue
        out.sort(key=lambda v: v.get("created_at", ""), reverse=True)
        return out

    def get_voice(self, name: str) -> Optional[dict]:
        p = self._voice_meta_path(name)
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def delete_voice(self, name: str) -> bool:
        meta = self.get_voice(name)
        if not meta:
            return False
        for key in ("prompt_file", "ref_audio"):
            f = meta.get(key)
            if f:
                fp = Path(f)
                if fp.exists() and fp.is_file():
                    try:
                        fp.unlink()
                    except Exception:
                        pass
        self._voice_meta_path(name).unlink(missing_ok=True)
        with self._prompt_lock:
            self._prompt_cache.pop(name, None)
        return True

    def create_voice(self, name: str, ref_audio: str, ref_text: str = "",
                     x_vector_only: bool = False) -> dict:
        """一次克隆：算声纹并落盘，之后复用"""
        name = (name or "").strip()
        if not name:
            raise ValueError("音色名不能为空")
        if not safe_filename(name, 60):
            raise ValueError("音色名不合法")
        src = Path(ref_audio)
        if not src.exists():
            raise ValueError(f"参考音频不存在：{src}")

        stem = safe_filename(name, 60)
        keep = self.voices_dir / f"{stem}{src.suffix or '.wav'}"
        if src.resolve() != keep.resolve():
            shutil.copy2(src, keep)

        meta = VoiceMeta(
            name=name,
            created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            ref_audio=str(keep),
            ref_text=ref_text or "",
            x_vector_only=bool(x_vector_only),
            duration_sec=_audio_duration(keep),
        )

        if self.mock:
            meta.mode = "recompute"
            meta.prompt_file = ""
        else:
            model = self.ensure_model()
            import torch
            items = model.create_voice_clone_prompt(
                ref_audio=str(keep),
                ref_text=ref_text or None,
                x_vector_only_mode=bool(x_vector_only),
            )
            pf = self.voices_dir / f"{stem}.qwen3tts"
            try:
                torch.save(items, pf)
                meta.prompt_file = str(pf)
                meta.mode = "prompt"
                with self._prompt_lock:
                    self._prompt_cache[name] = items
            except Exception as e:
                print(f"[warn] prompt 序列化失败，改为加载时重算：{e}", flush=True)
                meta.prompt_file = ""
                meta.mode = "recompute"

        self._voice_meta_path(name).write_text(
            json.dumps(meta.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
        return meta.to_json()

    def _load_prompt(self, voice_name: str):
        """取（并缓存）可复用的 voice_clone_prompt"""
        meta = self.get_voice(voice_name)
        if not meta:
            raise ValueError(f"音色不存在：{voice_name}")

        with self._prompt_lock:
            if voice_name in self._prompt_cache:
                return self._prompt_cache[voice_name]

        model = self.ensure_model()
        items = None
        pf = meta.get("prompt_file") or ""
        if pf and Path(pf).exists():
            try:
                import torch
                loc = self.device if torch.cuda.is_available() else "cpu"
                try:
                    items = torch.load(pf, weights_only=False, map_location=loc)
                except TypeError:      # 老版本 torch 没有 weights_only
                    items = torch.load(pf, map_location=loc)
            except Exception as e:
                print(f"[warn] 载入已存声纹失败，重算：{e}", flush=True)
                items = None

        if items is None:
            if not meta.get("ref_audio") or not Path(meta["ref_audio"]).exists():
                raise ValueError("音色参考音频丢失，请重新创建该音色")
            items = model.create_voice_clone_prompt(
                ref_audio=meta["ref_audio"],
                ref_text=meta.get("ref_text") or None,
                x_vector_only_mode=bool(meta.get("x_vector_only")),
            )

        with self._prompt_lock:
            self._prompt_cache[voice_name] = items
        return items

    # ---------------- 合成 ----------------
    def split_lines(self, text: str, dedupe: bool = False) -> list[str]:
        lines = [l.strip() for l in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        lines = [l for l in lines if l]
        if dedupe:
            seen, out = set(), []
            for l in lines:
                if l not in seen:
                    seen.add(l)
                    out.append(l)
            lines = out
        return lines

    def _unique_path(self, folder: Path, stem: str, used: set) -> Path:
        cand, n = stem, 1
        while (folder / f"{cand}.mp3").exists() or cand in used:
            n += 1
            cand = f"{stem}_{n}"
        used.add(cand)
        return folder / f"{cand}.mp3"

    def synthesize(self, job: Job, text: str, opts: Optional[dict] = None,
                   progress: Optional[Callable[[Job], None]] = None) -> Job:
        opts = opts or {}
        post_cfg = dict(self.cfg["post"])
        if "use_post" in opts:
            post_cfg["enabled"] = bool(opts["use_post"])
        if "semitone" in opts and opts["semitone"] is not None:
            post_cfg["semitone"] = float(opts["semitone"])
        if "tempo" in opts and opts["tempo"] is not None:
            post_cfg["tempo"] = float(opts["tempo"])

        maxlen = int(opts.get("max_chars") or self.cfg["max_chars_per_file"])
        prefix = (opts.get("prefix") or "").strip()
        batch = max(1, int(self.cfg.get("batch_size") or 1))

        lines = self.split_lines(text, dedupe=bool(opts.get("dedupe")))
        if not lines:
            job.status = "failed"
            job.error = "没有可朗读的内容"
            return job

        stamp = time.strftime("%Y%m%d-%H%M%S")
        folder = self.output_dir / f"{stamp}_{safe_filename(job.voice, 24)}"
        folder.mkdir(parents=True, exist_ok=True)
        job.out_dir = str(folder)

        job.lines = [LineState(index=i + 1, text=t) for i, t in enumerate(lines)]
        job.status = "running"
        job.started_at = time.time()

        manifest: list[dict] = []
        used: set[str] = set()

        try:
            items = None if self.mock else self._load_prompt(job.voice)
            lang = self.cfg["language"]
            ff = ffmpeg_exe()
            do_post = post_cfg.get("enabled") and ff
            chain = build_post_chain(
                float(post_cfg.get("semitone", 0)),
                float(post_cfg.get("tempo", 1.0)),
                bool(post_cfg.get("hall", True)),
            )

            for start in range(0, len(lines), batch):
                if job.cancel.is_set():
                    job.status = "cancelled"
                    break

                chunk = list(range(start, min(start + batch, len(lines))))
                chunk_texts = [lines[i] for i in chunk]
                for i in chunk:
                    job.lines[i].status = "running"
                if progress:
                    progress(job)

                t0 = time.time()
                try:
                    if self.mock:
                        wavs, sr = [None] * len(chunk_texts), 24000
                    else:
                        model = self.ensure_model()
                        wavs, sr = model.generate_voice_clone(
                            text=chunk_texts,
                            language=[lang] * len(chunk_texts),
                            voice_clone_prompt=items,
                        )
                except Exception as e:
                    for i in chunk:
                        job.lines[i].status = "failed"
                        job.lines[i].error = str(e)[:300]
                    if progress:
                        progress(job)
                    continue

                for pos, i in enumerate(chunk):
                    ls = job.lines[i]
                    try:
                        raw = folder / f"_raw_{i + 1:03d}.wav"
                        if self.mock:
                            _mock_wav(raw, lines[i])
                        else:
                            import soundfile as sf
                            sf.write(raw, wavs[pos], sr)

                        stem_num = f"{i + 1:03d}"
                        stem = f"{stem_num}_{prefix}{safe_filename(lines[i], maxlen)}"
                        dst = self._unique_path(folder, stem, used)

                        if do_post:
                            subprocess.run(
                                [ff, "-hide_banner", "-loglevel", "error", "-y",
                                 "-i", str(raw), "-af", chain, "-ar", "44100", "-ac", "1",
                                 "-codec:a", "libmp3lame", "-b:a", self.cfg["mp3_bitrate"],
                                 str(dst)],
                                check=True, capture_output=True,
                            )
                        else:
                            subprocess.run(
                                [ff, "-hide_banner", "-loglevel", "error", "-y",
                                 "-i", str(raw), "-codec:a", "libmp3lame",
                                 "-b:a", self.cfg["mp3_bitrate"], str(dst)],
                                check=True, capture_output=True,
                            )
                        raw.unlink(missing_ok=True)

                        ls.status = "done"
                        ls.file = dst.name
                        ls.seconds = time.time() - t0
                        manifest.append({
                            "index": i + 1, "text": lines[i], "file": dst.name,
                            "voice": job.voice,
                        })
                    except Exception as e:
                        ls.status = "failed"
                        ls.error = str(e)[:300]
                    if progress:
                        progress(job)

                del wavs

            if job.status != "cancelled":
                job.status = "done"
        except Exception as e:
            job.status = "failed"
            job.error = str(e)[:500]
        finally:
            # 清掉可能残留的 _raw_/_mock_ 临时文件
            for f in folder.glob("_raw_*.wav"):
                f.unlink(missing_ok=True)
            for f in folder.glob("_mock_*.wav"):
                f.unlink(missing_ok=True)
            (folder / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            job.finished_at = time.time()
        return job


def _audio_duration(path: Path) -> float:
    """取音频时长（wave 优先，其余交给 ffprobe/ffmpeg）"""
    try:
        with wave.open(str(path), "rb") as w:
            return round(w.getnframes() / float(w.getframerate() or 1), 2)
    except Exception:
        pass
    ff = ffmpeg_exe()
    if not ff:
        return 0.0
    try:
        out = subprocess.run([ff, "-hide_banner", "-i", str(path)],
                             capture_output=True, text=True, errors="ignore").stderr
        m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", out)
        if m:
            h, mi, s = m.groups()
            return round(int(h) * 3600 + int(mi) * 60 + float(s), 2)
    except Exception:
        pass
    return 0.0


if __name__ == "__main__":
    # 自检：python engine.py "音色名" 参考音频路径
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args()
    if a.mock:
        os.environ["TTS_MOCK"] = "1"
    e = Engine()
    if a.list:
        print(json.dumps(e.list_voices(), ensure_ascii=False, indent=2))
    print("config:", json.dumps(e.cfg, ensure_ascii=False, indent=2))
