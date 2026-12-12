#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
bootstrap.py —— 启动引导器

职责：
  1. 把控制台切成 UTF-8，中文不乱码
  2. 没有 .venv 就建（优先 uv，其次系统 Python），并保证 venv 里有可用的 pip
  3. 检查/安装依赖：无 pip 用 uv pip，有 pip 用 python -m pip
  4. 启动 app.py，并延时打开浏览器
  5. 全程实时透传安装进度 + 写日志 logs/start.log，出错不关窗口

用法：
  bootstrap.py            常规启动（CUDA 12.1）
  bootstrap.py cpu        用 CPU 版 PyTorch
  bootstrap.py mock       演示模式（不加载模型，只验证界面与落盘）
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = Path(os.environ.get("TTS_VENV") or (ROOT / ".venv"))
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "start.log"

HOST = os.environ.get("TTS_HOST", "127.0.0.1")
PORT = os.environ.get("TTS_PORT", "7860")

PY_OK = (3, 10)
PY_MAX = (3, 12)

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
OS_NAME = "Windows" if IS_WIN else ("macOS" if IS_MAC else "Linux")


def torch_index(use_cpu: bool) -> str | None:
    """PyTorch 安装源：Windows 走 CUDA 专用索引，macOS/Linux 直接用 PyPI（自带 MPS/CUDA 支持）"""
    if not IS_WIN:
        return None
    return ("https://download.pytorch.org/whl/cpu" if use_cpu
            else "https://download.pytorch.org/whl/cu121")


# --------------------------------------------------------------------------- #
def console_utf8() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


class Tee:
    """同时写控制台和日志；日志里去掉 \\r，避免进度条把文件撑成一行"""

    def __init__(self, stream, path: Path):
        self.stream = stream
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(path, "a", encoding="utf-8", errors="replace")

    def write(self, s):
        try:
            self.stream.write(s)
            self.stream.flush()
        except Exception:
            pass
        self.fh.write(s.replace("\r", ""))
        self.fh.flush()

    def flush(self):
        try:
            self.stream.flush()
        except Exception:
            pass
        self.fh.flush()


def say(msg: str = "") -> None:
    print(msg, flush=True)


def run(cmd: list[str], title: str) -> int:
    """跑外部命令：按字节块实时透传（进度条的 \\r 也能立刻看到）"""
    say(f"  > {title}")
    say("    " + " ".join(str(c) for c in cmd))
    try:
        p = subprocess.Popen(
            [str(c) for c in cmd],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
        )
    except FileNotFoundError:
        say(f"  [X] 找不到命令：{cmd[0]}")
        return 127
    assert p.stdout is not None
    while True:
        chunk = p.stdout.read(4096)
        if not chunk:
            break
        try:
            sys.stdout.write(chunk.decode("utf-8", "replace"))
            sys.stdout.flush()
        except Exception:
            pass
    rc = p.wait()
    if rc != 0:
        say("")
    return rc


def check(py: Path, code: str) -> bool:
    try:
        r = subprocess.run([str(py), "-c", code], capture_output=True, timeout=300)
        return r.returncode == 0
    except Exception:
        return False


def py_version(py: Path) -> tuple[int, int] | None:
    try:
        out = subprocess.run(
            [str(py), "-c", "import sys;print('%d.%d' % sys.version_info[:2])"],
            capture_output=True, text=True, timeout=60).stdout.strip()
        a, b = out.split(".")
        return int(a), int(b)
    except Exception:
        return None


# --------------------------------------------------------------------------- #
def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def uv_exe() -> str | None:
    return shutil.which("uv")


def create_venv() -> Path | None:
    target = venv_python()
    if target.exists():
        return target

    say("[1/3] 第一次运行，准备 Python 环境…")
    uv = uv_exe()
    if uv:
        say(f"  发现 uv：{uv}")
        rc = run([uv, "venv", str(VENV), "--python", "3.12"], "用 uv 创建 .venv (Python 3.12)")
        if rc == 0 and target.exists():
            return target
        say("  uv 建环境没成功，改用系统 Python…")

    py_exe = sys.executable
    if not py_exe:
        say("  [X] 找不到可用的 Python")
        return None
    say(f"  当前解释器：{py_exe}（{sys.version.split()[0]}）")
    rc = run([py_exe, "-m", "venv", str(VENV)], "创建 .venv")
    if rc != 0 or not target.exists():
        say("  [X] 创建虚拟环境失败")
        return None
    return target


def ensure_pip(py: Path) -> bool:
    """uv 建的 venv 默认没有 pip，这里补齐"""
    if check(py, "import pip"):
        return True
    uv = uv_exe()
    say("  补装 pip…")
    if uv:
        rc = run([uv, "pip", "install", "--python", str(py), "pip", "setuptools", "wheel"],
                 "uv pip install pip setuptools wheel")
        if rc == 0 and check(py, "import pip"):
            return True
    rc = run([py, "-m", "ensurepip", "--upgrade"], "python -m ensurepip")
    return rc == 0 and check(py, "import pip")


def pip_install(py: Path, args: list[str], title: str) -> int:
    """优先 uv pip（快、无 pip 也能装），回退 python -m pip"""
    uv = uv_exe()
    if uv:
        rc = run([uv, "pip", "install", "--python", str(py)] + args, title + "（uv）")
        if rc == 0:
            return 0
        say("  uv 安装失败，回退 pip…")
    if not ensure_pip(py):
        say("  [X] 无法启用 pip")
        return 1
    return run([py, "-m", "pip", "install"] + args, title + "（pip）")


def ensure_deps(py: Path, use_cpu: bool) -> bool:
    say("")
    say("[2/3] 检查依赖…")

    if os.environ.get("TTS_SKIP_DEP_CHECK") == "1":
        say("  [skip] TTS_SKIP_DEP_CHECK=1，跳过依赖检查")
        return True

    if check(py, "import torch, torchaudio"):
        say("  [ok] PyTorch 已安装")
    else:
        idx = torch_index(use_cpu)
        extra = ["--index-url", idx] if idx else []
        if idx:
            note = "CPU 版" if use_cpu else "CUDA 12.1 版"
        elif IS_MAC:
            note = "macOS 版（Apple Silicon 自动启用 MPS）"
        else:
            note = "Linux 版"
        say(f"  正在安装 PyTorch · {note}（约 1.5~2.5 GB，进度实时显示）…")
        if pip_install(py, ["torch", "torchaudio"] + extra, "安装 PyTorch") != 0:
            say("  [X] PyTorch 安装失败")
            return False

    if check(py, "import fastapi, uvicorn, multipart, soundfile"):
        say("  [ok] 界面依赖已安装")
    else:
        say("  正在安装界面依赖（约 1 GB）…")
        req = ROOT / "requirements.txt"
        if pip_install(py, ["-r", str(req)], "安装依赖") != 0:
            say("  [X] 依赖安装失败")
            return False

    if not check(py, "import qwen_tts"):
        say("  qwen-tts 还没就绪，单独再装一次…")
        if pip_install(py, ["qwen-tts"], "安装 qwen-tts") != 0:
            say("  [X] qwen-tts 安装失败")
            return False

    say("  [ok] 全部依赖就绪")
    return True


def open_browser_later(delay: float = 2.5) -> None:
    def _go():
        time.sleep(delay)
        try:
            webbrowser.open(f"http://{HOST}:{PORT}/")
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


# --------------------------------------------------------------------------- #
def main() -> int:
    console_utf8()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    sys.stdout = Tee(sys.__stdout__ or sys.stdout, LOG_FILE)  # type: ignore[assignment]
    sys.stderr = sys.stdout                                   # type: ignore[assignment]

    args = [a.lower() for a in sys.argv[1:]]
    use_cpu = "cpu" in args
    mock = "mock" in args or os.environ.get("TTS_MOCK") == "1"

    say("=" * 60)
    say("  Qwen3-TTS 克隆配音台")
    say(f"  目录: {ROOT}")
    say(f"  系统: {OS_NAME}  ·  启动器 Python {sys.version.split()[0]}")
    say(f"  模式: {'CPU' if use_cpu else ('CUDA' if IS_WIN else '自动(MPS/CPU)')}"
        f" / {'MOCK 演示' if mock else '正常'}")
    say("=" * 60)

    py = create_venv()
    if not py:
        say("")
        if IS_MAC:
            say("[X] 环境准备失败。请先装 Python 3.12 或 uv：")
            say("    brew install python@3.12   或   brew install uv")
        else:
            say("[X] 环境准备失败。请安装 Python 3.10-3.12：https://www.python.org/downloads/")
            say("    安装时勾选 Add python.exe to PATH；或先装 uv：winget install astral-sh.uv")
        return 3

    ver = py_version(py)
    say(f"  Python: {py}")
    if ver:
        say(f"  版本: {ver[0]}.{ver[1]}")
        if not (PY_OK <= ver <= PY_MAX):
            say("")
            say(f"[X] Python {ver[0]}.{ver[1]} 不在支持范围（需要 3.10 ~ 3.12）。")
            say("    PyTorch 和 qwen-tts 目前没有 3.13/3.14 的轮子。")
            say("    解决办法二选一：")
            if IS_MAC:
                say("      a) brew install python@3.12")
                say("      b) brew install uv")
            else:
                say("      a) 装 Python 3.12：https://www.python.org/downloads/release/python-3129/")
                say("         （勾选 Add python.exe to PATH）")
                say("      b) 装 uv：winget install astral-sh.uv")
            say("    然后删掉 .venv，重新运行启动脚本（uv 会自动拉一个 3.12）")
            return 5

    if not ensure_deps(py, use_cpu):
        say("")
        say("常见原因：")
        if IS_MAC:
            say("  1) 网络问题 —— 换源：pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple")
            say("  2) 没装 Xcode 命令行工具 —— xcode-select --install")
            say("  3) 磁盘空间不足 —— PyTorch + 模型要 10 GB 以上")
        else:
            say("  1) 网络问题 —— pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple")
            say("  2) 缺 VC++ 运行库 —— https://aka.ms/vs/17/release/vc_redist.x64.exe")
            say("  3) 显卡驱动太老 —— 更新 NVIDIA 驱动后重试")
            say("  4) 磁盘空间不足 —— PyTorch + 模型要 10 GB 以上")
        return 4

    say("")
    say("[3/3] 启动服务…")
    say("")
    say(f"  界面地址: http://{HOST}:{PORT}")
    say("  关闭本窗口即停止服务")
    say("")

    env = dict(os.environ)
    env["TTS_HOST"] = HOST
    env["TTS_PORT"] = str(PORT)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if mock:
        env["TTS_MOCK"] = "1"
    if use_cpu:
        env["TTS_DEVICE"] = "cpu"

    if os.environ.get("TTS_NO_BROWSER") != "1":
        open_browser_later()

    try:
        return subprocess.call([str(py), str(ROOT / "app.py")], cwd=str(ROOT), env=env)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        traceback.print_exc()
        rc = 1
    if rc != 0:
        say("")
        say(f"[X] 退出码 {rc}，完整日志：{LOG_FILE}")
        try:
            input("按回车关闭窗口…")
        except Exception:
            pass
    sys.exit(rc)
