#!/bin/bash
# ---------------------------------------------------------------------------
# Qwen3-TTS 克隆配音台 —— macOS / Linux 启动器
#
# 首次使用请先授权（只需一次）：
#     chmod +x start.command
# 之后双击即可（macOS 会打开终端窗口）。
# 如果提示「无法打开，因为来自身份不明的开发者」：
#     右键 → 打开，或执行  xattr -d com.apple.quarantine start.command
# ---------------------------------------------------------------------------
cd "$(dirname "$0")" || exit 1
mkdir -p logs

PYEXE=""
if [ -x ".venv/bin/python" ]; then
  PYEXE=".venv/bin/python"
fi

if [ -z "$PYEXE" ]; then
  for c in python3.12 python3.11 python3.10 python3; do
    if command -v "$c" >/dev/null 2>&1; then
      PYEXE="$c"
      break
    fi
  done
fi

if [ -z "$PYEXE" ]; then
  echo ""
  echo "  [X] 找不到 Python。任选一种方式安装后重试："
  echo "      brew install python@3.12"
  echo "      brew install uv        # 更快，会自动拉一个 3.12 环境"
  echo ""
  read -r -p "  按回车关闭…" _
  exit 1
fi

"$PYEXE" bootstrap.py "$@"
RC=$?

if [ "$RC" -ne 0 ]; then
  echo ""
  echo "  [X] 退出码 $RC，完整日志：logs/start.log"
  read -r -p "  按回车关闭…" _
fi
exit "$RC"
