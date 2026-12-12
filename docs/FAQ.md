# 常见问题

## 安装与环境

### 提示 Python 版本不支持

`PyTorch` 和 `qwen-tts` 目前没有 3.13 / 3.14 的轮子。需要 **3.10 ~ 3.12**。

```bash
# macOS
brew install python@3.12
brew install uv          # 或者这个，它会自动拉 3.12

# Windows
winget install astral-sh.uv
```

然后**删掉 `.venv` 目录**，重新运行启动脚本（引导器会重建环境）。

### `.venv` 建好了但没有 pip

`uv venv` 默认不装 pip。本项目的 `bootstrap.py` 会自动处理：优先用 `uv pip install`
装一切，回退时才走 `python -m ensurepip` 补 pip。如果你手动装了环境，可以：

```bash
uv pip install --python .venv python pip setuptools wheel
```

### 依赖装到一半失败

1. 换镜像（国内）：
   ```bash
   pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
   ```
2. Windows 缺 VC++ 运行库：<https://aka.ms/vs/17/release/vc_redist.x64.exe>
3. macOS 缺编译工具：`xcode-select --install`
4. 磁盘空间：PyTorch + 模型至少 10 GB

### 双击启动脚本没反应

**先看 `logs/start.log`**，引导器的每一步都在里面。

- **窗口一闪就没**：本项目的所有失败分支都会 `pause` / `read` 等回车，正常不会闪。
  如果仍然闪，说明文件被编辑器改过编码——重新解压一份。
- **Windows 上整个窗口全是报错**：`start.bat` 必须是 **纯 ASCII + CRLF 换行**。
  用 VS Code 改它时注意右下角换行符要显示 `CRLF`，并且不要把中文写进 bat（中文提示都在 `bootstrap.py` 里）。
- **macOS 上提示「无法验证开发者」**：右键 → 打开；或 `xattr -d com.apple.quarantine start.command`。

### 端口被占用

```bash
# Windows
set TTS_PORT=7861 && start.bat
# macOS / Linux
TTS_PORT=7861 ./start.command
```

---

## 模型

### 模型下载卡住 / 太慢

`config.json` 保持 `"use_modelscope": true`（国内）。或手动下好再指过去：

```bash
pip install -U modelscope
modelscope download --model Qwen/Qwen3-TTS-12Hz-1.7B-Base \
  --local_dir models/Qwen3-TTS-12Hz-1.7B-Base
```

然后 `config.json` 里填 `"model_dir": "models/Qwen3-TTS-12Hz-1.7B-Base"`。

### 加载时报 bf16 / attention 相关错误

程序会自动以 `float32 + sdpa` 重试一次。仍失败就显式指定：

```json
{ "dtype": "fp32", "attn": "sdpa" }
```

`flash_attention_2` 只在 CUDA 上有效；Apple Silicon 上会被自动降级为 `sdpa`。

### 显存不够（OOM）

```json
{ "batch_size": 1, "dtype": "fp16" }
```

1.7B 模型 bf16 约 4~5 GB。仍不够就走 CPU：`start.bat cpu`。

---

## 克隆效果

### 出来的不像参考音

克隆是**复刻**，不是改造。三个因素按影响排序：

1. **参考音频质量**：3~10 秒、单人、无 BGM、无混响、音量正常。带背景音乐的参考音基本废掉。
2. **参考原文**：填了原文（和音频逐字一致）相似度明显更高；不填会走 `x_vector_only`，只用声纹。
3. **模型规格**：`1.7B-Base` > `0.6B-Base`。

### 想更低沉、更有威严

见 [ROYAL-VOICE.md](ROYAL-VOICE.md)。要点：后期降 1~2 半音、提 110 Hz、加短混响，
但**根本上取决于参考音本身的音色**。

### 生成的开头有杂音 / 爆音

一般模型输出是干净的。若出现，把后期打开（含 `alimiter`），或在剪辑软件里加 10~20 ms 淡入。

---

## 使用与输出

### 一行一个文件，但我想整段一条

把多行合成一条是另一种用法，目前没做界面开关。可以直接调 API 传单行，或把台词合并成一行再合成。

### 文件名太长 / 太怪

调 `max_chars_per_file`（或界面上的「文件名最多几个字」）；想固定开头就填「文件名前缀」。

### 想批量跑脚本、不开界面

`engine.py` 是普通 Python 模块：

```python
from engine import Engine, Job
e = Engine()
e.create_voice("旁白", "ref.wav", "参考音频里的原文")
job = Job(id="local", voice="旁白")
e.synthesize(job, "第一句。\n第二句。")
print(job.out_dir, [l.file for l in job.lines])
```

### 改界面后没生效

`ui/index.html` 是纯静态文件，浏览器强刷（Ctrl/Cmd + Shift + R）即可，不用重启服务。

### MOCK 模式是什么

`start.bat mock` / `TTS_MOCK=1`：不加载模型，用正弦音代替音频，
但克隆、切行、命名、落盘、打包全流程照跑。适合改 UI、跑 CI、验证环境。
