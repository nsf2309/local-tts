#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
app.py —— 本地网页界面（FastAPI）

启动后浏览器打开 http://127.0.0.1:7860
接口：
  GET    /                      页面
  GET    /api/status            模型/环境状态
  GET    /api/voices            音色列表
  POST   /api/voices            新建音色（multipart: name, ref_text, x_vector_only, audio）
  DELETE /api/voices/{name}     删除音色
  POST   /api/synthesize        提交合成任务
  GET    /api/jobs/{id}         任务进度
  POST   /api/jobs/{id}/cancel  取消
  GET    /api/outputs           历史输出目录
  GET    /outputs/...           音频静态文件
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from engine import Engine, Job, load_config, save_config, safe_filename  # noqa: E402

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

app = FastAPI(title="Qwen3-TTS 克隆配音台")
engine = Engine()
if os.environ.get("TTS_DEVICE"):
    engine.cfg["device"] = os.environ["TTS_DEVICE"]
JOBS: dict[str, Job] = {}
UPLOAD_DIR = ROOT / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
(ROOT / "output").mkdir(exist_ok=True)
(ROOT / "voices").mkdir(exist_ok=True)

app.mount("/outputs", StaticFiles(directory=str(ROOT / "output")), name="outputs")
app.mount("/ui", StaticFiles(directory=str(ROOT / "ui")), name="ui")


# --------------------------------------------------------------------------- #
@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "ui" / "index.html").read_text(encoding="utf-8")


@app.get("/api/status")
def status():
    info = engine.platform_info()
    return {
        "model_loaded": engine.model_loaded,
        "mock": engine.mock,
        "device": info["device"],
        "dtype": info["dtype"],
        "attn": info["attn"],
        "fallback": info["fallback"],
        "platform": info["platform"],
        "model_id": engine.cfg["model_id"],
        "model_dir": engine.cfg["model_dir"],
        "output_dir": str(engine.output_dir),
        "voices": len(engine.list_voices()),
    }


@app.get("/api/config")
def get_config():
    return engine.cfg


class ConfigPatch(BaseModel):
    model_id: str | None = None
    model_dir: str | None = None
    device: str | None = None
    dtype: str | None = None
    attn: str | None = None
    language: str | None = None
    batch_size: int | None = None
    max_chars_per_file: int | None = None
    mp3_bitrate: str | None = None


@app.post("/api/config")
def patch_config(p: ConfigPatch):
    cfg = engine.cfg
    for k, v in p.model_dump(exclude_none=True).items():
        cfg[k] = v
    save_config(cfg)
    engine.cfg = cfg
    return cfg


# --------------------------------------------------------------------------- #
@app.get("/api/voices")
def list_voices():
    return engine.list_voices()


@app.post("/api/voices")
async def create_voice(
    name: str = Form(...),
    ref_text: str = Form(""),
    x_vector_only: bool = Form(False),
    audio: UploadFile = File(...),
):
    if not audio.filename:
        raise HTTPException(400, "没有上传参考音频")
    suffix = Path(audio.filename).suffix.lower()
    if suffix not in (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"):
        raise HTTPException(400, f"不支持的音频格式：{suffix}")
    dst = UPLOAD_DIR / f"ref_{uuid.uuid4().hex[:8]}{suffix}"
    with open(dst, "wb") as f:
        shutil.copyfileobj(audio.file, f)

    try:
        meta = await _run_blocking(
            engine.create_voice, name.strip(), str(dst), ref_text, bool(x_vector_only)
        )
    except Exception as e:
        raise HTTPException(500, f"创建音色失败：{e}")
    finally:
        dst.unlink(missing_ok=True)
    return meta


@app.delete("/api/voices/{name}")
def delete_voice(name: str):
    if not engine.delete_voice(name):
        raise HTTPException(404, "音色不存在")
    return {"ok": True}


@app.get("/api/voices/{name}/ref")
def voice_ref(name: str):
    meta = engine.get_voice(name)
    if not meta or not meta.get("ref_audio"):
        raise HTTPException(404, "没有参考音频")
    p = Path(meta["ref_audio"])
    if not p.exists():
        raise HTTPException(404, "参考音频文件丢失")
    return FileResponse(str(p))


@app.get("/api/jobs/{job_id}/zip")
def job_zip(job_id: str):
    job = JOBS.get(job_id)
    if not job or not job.out_dir:
        raise HTTPException(404, "任务不存在")
    folder = Path(job.out_dir)
    if not folder.exists():
        raise HTTPException(404, "输出目录不存在")
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.glob("*.mp3")):
            z.write(f, f.name)
        mf = folder / "manifest.json"
        if mf.exists():
            z.write(mf, "manifest.json")
    buf.seek(0)
    from urllib.parse import quote
    fname = f"{folder.name}.zip"
    disp = ("attachment; filename=\"qwen3tts_output.zip\"; "
            f"filename*=UTF-8''{quote(fname)}")
    return Response(content=buf.read(), media_type="application/zip",
                    headers={"Content-Disposition": disp})


# --------------------------------------------------------------------------- #
class SynthRequest(BaseModel):
    voice: str
    text: str
    use_post: bool | None = None
    semitone: float | None = None
    tempo: float | None = None
    max_chars: int | None = None
    prefix: str = ""
    dedupe: bool = False


@app.post("/api/synthesize")
async def synthesize(req: SynthRequest):
    if not req.text.strip():
        raise HTTPException(400, "文本为空")
    if not engine.get_voice(req.voice):
        raise HTTPException(400, f"音色不存在：{req.voice}")

    job = Job(id=uuid.uuid4().hex[:12], voice=req.voice)
    JOBS[job.id] = job

    opts = req.model_dump()
    t = threading.Thread(
        target=engine.synthesize, args=(job, req.text, opts), daemon=True)
    t.start()
    return {"job_id": job.id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    snap = job.snapshot()
    snap["files"] = [
        {"name": l.file, "url": f"/outputs/{Path(job.out_dir).name}/{l.file}"}
        for l in job.lines if l.status == "done" and l.file
    ]
    return snap


@app.post("/api/jobs/{job_id}/cancel")
def job_cancel(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    job.cancel.set()
    return {"ok": True}


@app.get("/api/outputs")
def list_outputs():
    out = []
    base = ROOT / "output"
    if base.exists():
        for d in sorted(base.iterdir(), reverse=True):
            if d.is_dir():
                mp3s = sorted(d.glob("*.mp3"))
                out.append({
                    "name": d.name,
                    "count": len(mp3s),
                    "files": [{"name": f.name, "url": f"/outputs/{d.name}/{f.name}"}
                              for f in mp3s],
                })
    return out


@app.post("/api/open-output")
def open_output():
    """在系统文件管理器里打开输出目录（三平台）"""
    path = ROOT / "output"
    path.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            try:
                os.startfile(str(path))  # noqa: S606
            except Exception:
                subprocess.Popen(["explorer", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return {"ok": True, "path": str(path)}
    except Exception:
        return {"ok": False, "path": str(path)}


# --------------------------------------------------------------------------- #
async def _run_blocking(fn, *args):
    """把阻塞调用丢到线程池，避免卡住事件循环"""
    import asyncio
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, fn, *args)


def main():
    import uvicorn
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    host = os.environ.get("TTS_HOST", "127.0.0.1")
    port = int(os.environ.get("TTS_PORT", "7860"))
    print(f"\n  Qwen3-TTS 克隆配音台  ->  http://{host}:{port}\n", flush=True)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
