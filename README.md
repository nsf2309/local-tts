# Qwen3-TTS 克隆配音台

> 本地跑的「一次克隆、永久复用、按行出 MP3」配音工具。
> 上传一段参考音频克隆音色，粘贴一叠台词，点一下，一行一个 MP3 自动落盘。

<p>
  <img alt="python" src="https://img.shields.io/badge/Python-3.10--3.12-3776AB?logo=python&logoColor=white">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563">
  <img alt="gpu" src="https://img.shields.io/badge/CUDA%20%C2%B7%20Apple%20MPS%20%C2%B7%20CPU-supported-3ecf8e">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-c8a35a">
  <img alt="model" src="https://img.shields.io/badge/model-Qwen3--TTS%2012Hz-8b5cf6">
  <!-- CI 徽章：发布时把 USER 换成你的 GitHub 用户名，再取消下面这行注释
  <img alt="ci" src="https://github.com/USER/qwen3-tts-studio/actions/workflows/smoke.yml/badge.svg">
  -->
</p>

> 下载即用：不需要账号、不需要 API key、不联网也能跑（模型首次需下载一次）。
> 所有配置都是相对路径，克隆到任何目录都能直接启动。

---

<!-- 截图：把图片放进 docs/screenshots/ 后，删掉下面这段注释的 <!-- 和 --> 即可
<p align="center">
  <img src="docs/screenshots/ui-clone.png" width="48%" alt="音色克隆页">
  <img src="docs/screenshots/ui-synth.png" width="48%" alt="批量合成页">
</p>
-->

## 目录

- [它解决什么问题](#它解决什么问题)
- [特性](#特性)
- [快速开始](#快速开始)
- [两步上手](#两步上手)
- [输出规则](#输出规则)
- [工作原理：为什么第二次就快了](#工作原理为什么第二次就快了)
- [配置](#配置)
- [HTTP API](#http-api)
- [帝王腔配方](#帝王腔配方)
- [平台支持](#平台支持)
- [项目结构](#项目结构)
- [常见问题](#常见问题)
- [路线图](#路线图)
- [免责声明](#免责声明)
- [致谢](#致谢)
- [License](#license)
- [更新记录](CHANGELOG.md)

---

## 它解决什么问题

拿 TTS 做视频配音的人都会卡在同一件事上：**同一句话反复合成，每次都要重新上传参考音频、重新等一遍**；
而且合成出来的音频是一整条，后面要手动切开、手动命名、手动对稿。

这个工具把这件事收敛成两步：

1. **克隆一次** —— 参考音频 → 声纹 + 声学 token，序列化存盘，以后直接加载。
2. **贴文本、点按钮** —— 一行一句，一行一个 MP3，文件名就是朗读内容。

没有云端，没有账号，没有额度。声音和文本都在你自己机器上。

---

## 特性

- **一次克隆，永久复用**：`create_voice_clone_prompt()` 的结果存成 `voices/<名字>.qwen3tts`，
  之后合成完全不碰参考音频。torch 版本不支持序列化时自动降级为「存参考音 + 原文，加载时重算一次」。
- **按行批量合成**：一次请求喂多行（`batch_size` 可调），比逐行请求快数倍。
- **按内容命名**：`序号_朗读内容.mp3`，清洗非法字符、超长截断、重名加后缀，另写 `manifest.json` 留档。
- **网页界面**：单文件 HTML，无构建、无 npm；两页签搞定克隆与合成，每行实时状态 + 播放器 + 打包下载。
- **三平台自适应**：CUDA / Apple MPS / CPU 自动探测；精度与注意力实现跟着设备走。
- **内置帝王后期**：降调 + 胸腔共鸣 + 去浑浊 + 压缩 + 大殿短混响 + 限幅，一条 ffmpeg 链，滑杆可调可关。
- **一键启动**：自建虚拟环境、装依赖、开服务、开浏览器；失败不闪退，全程写 `logs/start.log`。
- **MOCK 演示模式**：不加载模型也能跑通界面与落盘，方便改 UI 或跑 CI。
- **零配置、零凭据**：没有 API key、没有账号、没有云端调用；路径全部相对化，解压到任何目录都能跑。
- **依赖已锁版本**：`requirements.txt` 是实测跑通的一套组合，避免上游破坏性更新（如 transformers 5.x）导致装完起不来。

---

## 快速开始

需要 **Python 3.10 ~ 3.12**（3.13/3.14 暂时没有 PyTorch 轮子）。
装了 [uv](https://github.com/astral-sh/uv) 的话更快——启动脚本会自动用它拉一个 3.12 环境。

### Windows

```bat
:: 双击，或在命令行里：
start.bat
:: 其它模式
start.bat cpu      :: 没有 NVIDIA 显卡
start.bat mock     :: 不加载模型，只验证界面
```

### macOS / Linux

```bash
chmod +x start.command     # 只需一次
./start.command
# 或双击 start.command（macOS 会打开终端）
```

> macOS 首次打开若提示「无法验证开发者」：右键 → 打开，或
> `xattr -d com.apple.quarantine start.command`。

### 手动启动（三平台通用）

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install torch torchaudio         # Windows + NVIDIA：加 --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt
python app.py                        # 打开 http://127.0.0.1:7860
```

首次启动会下载 PyTorch（1.5~2.5 GB）和依赖（约 1 GB）；
首次点击「创建音色」会下载模型 `Qwen/Qwen3-TTS-12Hz-1.7B-Base`（约 4 GB，走 ModelScope）。
之后启动是秒开。

---

## 两步上手

### ① 音色克隆

| 字段 | 说明 |
|---|---|
| 音色名 | 随意，例如 `旁白`、`角色A` |
| 参考音频 | 3 秒以上；**干声**最佳（无 BGM、无混响、单人）；wav / mp3 / m4a / flac 均可 |
| 参考音频原文 | 把参考音里那句话原样打出来，相似度最高 |
| 纯声纹模式 | 不知道原文时勾选，只用声纹，相似度略降 |

### ② 批量合成

1. 选音色
2. 粘贴台词，**一行一句**
3. 按需调：帝王后期开关、变调（-4 ~ +2 半音）、语速（0.8 ~ 1.15）、
   文件名最大字数、文件名前缀、自动去重
4. 点「开始合成」

每行独立状态：等待 → 合成中 → 完成 / 失败；完成的直接带播放器和下载链接。
结束后可「打包下载 zip」或「打开输出文件夹」。

---

## 输出规则

```
output/
  20261212-162357_旁白/
    001_这是第一句台词。.mp3
    002_第二句，带标点也没问题。.mp3
    003_第三句。.mp3
    manifest.json          # 序号 / 原文 / 文件名 / 音色
```

- 文件名清洗：去掉 `\ / : * ? " < > |` 与控制字符；空白转 `_`；去掉首尾 `. _ -`
- 中文全角标点（，。：！「」）**保留**
- 超长按「文件名最多几个字」截断（默认 40）
- 同目录重名自动 `_2`、`_3`
- 音频规格：MP3 / 44.1 kHz / 单声道 / 192 kbps

---

## 工作原理：为什么第二次就快了

```
参考音频 ──create_voice_clone_prompt()──►  voice_clone_prompt
                                            │
                            torch.save ─────┴──► voices/名字.qwen3tts
                                                      │
                     新文本 ──generate_voice_clone()──┴──► 音频
```

`voice_clone_prompt` 里是声纹嵌入和参考音频的声学 token。
把它存下来，下次直接 `torch.load` 回来丢给 `generate_voice_clone()`，
**不需要重新读参考音频、不需要重新编码**，所以第二个音频几乎是"热启动"。

`voices/<名字>.json` 里记录 `mode` 字段：

| mode | 含义 |
|---|---|
| `prompt` | 已成序列化，加载即用（快） |
| `recompute` | 序列化不受支持，加载时重算一次并缓存在内存（行为一致，仅首次慢） |

---

## 配置

改 `config.json`，重启生效。界面上的滑杆是**每次任务传参**，优先于这里的 `post` 段。

| 键 | 默认 | 说明 |
|---|---|---|
| `model_id` | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | 克隆必须用 Base；也可换 `0.6B-Base` |
| `model_dir` | `""` | 填本地目录则优先使用，跳过下载 |
| `device` | `auto` | `auto` = CUDA > MPS > CPU；也可写死 `cuda:0` / `mps` / `cpu` |
| `dtype` | `auto` | `auto` = CUDA:bf16 / MPS:fp16 / CPU:fp32 |
| `attn` | `auto` | `auto` = sdpa（跨平台最稳）；`flash_attention_2` 仅 CUDA 生效 |
| `language` | `Chinese` | 也可 `English` / `Auto` |
| `use_modelscope` | `true` | 国内建议开；关掉则走 HuggingFace |
| `batch_size` | `4` | 一次喂几行；爆显存调到 1~2 |
| `max_chars_per_file` | `40` | 文件名长度上限 |
| `mp3_bitrate` | `192k` | |
| `post` | 见文件 | 帝王后期参数：`enabled` / `semitone` / `tempo` / `hall` |

环境变量（覆盖启动参数）：`TTS_HOST`、`TTS_PORT`、`TTS_DEVICE`、`TTS_MOCK`、`TTS_NO_BROWSER`、`TTS_SKIP_DEP_CHECK`。

---

## HTTP API

界面就是这套接口的消费者，也可以直接拿来接自己的流水线。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/status` | 模型/设备/音色数量 |
| GET | `/api/voices` | 音色列表 |
| POST | `/api/voices` | 新建音色（multipart：`name`、`ref_text`、`x_vector_only`、`audio`） |
| DELETE | `/api/voices/{name}` | 删除音色 |
| GET | `/api/voices/{name}/ref` | 试听参考音频 |
| POST | `/api/synthesize` | 提交合成任务，返回 `job_id` |
| GET | `/api/jobs/{id}` | 任务进度（逐行状态 + 文件 URL） |
| POST | `/api/jobs/{id}/cancel` | 取消 |
| GET | `/api/jobs/{id}/zip` | 打包下载 |
| GET | `/api/outputs` | 历史输出 |

```bash
curl -X POST http://127.0.0.1:7860/api/synthesize \
  -H "Content-Type: application/json" \
  -d '{"voice":"旁白","text":"第一句。\n第二句。","use_post":true}'
```

---

## 帝王腔配方

想让声音更威严低沉，三层一起用（详见 [docs/ROYAL-VOICE.md](docs/ROYAL-VOICE.md)）：

1. **文本层**：多用「朕」、四字短句、书面文言、句尾下沉，模型自己就读出气势。
2. **后期层**：`semitone=-1.5`（越负越沉）、`tempo=0.94`、开 `hall`。
   链条：`asetrate` 降调 → `atempo` 补速 → 110 Hz +4.5 dB（胸腔共鸣）→ 280 Hz -2.5 dB（削浑浊）
   → 3.2 kHz +1.5 dB（清晰度）→ 3:1 压缩 → `aecho` 70/130 ms（大殿）→ 限幅。
3. **参考音层**：克隆是**复刻**，不是改造。参考音本身偏低沉，出来才低沉。

---

## 平台支持

| 平台 | 加速 | 状态 | 说明 |
|---|---|---|---|
| Windows + NVIDIA | CUDA 12.1 | ✅ 主测 | `start.bat` 自动装 CUDA 版 PyTorch |
| macOS（Apple Silicon） | MPS | ✅ 支持 | 自动启用 MPS + fp16；异常时自动退回 float32 + sdpa |
| macOS（Intel） | CPU | ✅ 可用 | 慢，建议 `batch_size=1` |
| Linux + NVIDIA | CUDA | ✅ 支持 | `./start.command`，PyTorch 走 PyPI |
| 纯 CPU | CPU | ✅ 可用 | Windows 用 `start.bat cpu` |

> Apple Silicon 上若首次加载报错，程序会自动以 `float32 + sdpa` 重试一次；
> 仍失败请把 `config.json` 的 `dtype` 写成 `fp32`、`attn` 写成 `sdpa`。

---

## 项目结构

```
qwen3-tts-studio/
├── start.bat            Windows 启动器（纯 ASCII + CRLF）
├── start.command        macOS / Linux 启动器
├── bootstrap.py         引导器：建环境 / 装依赖 / 启服务 / 开浏览器 / 写日志
├── app.py               FastAPI 服务与全部接口
├── engine.py            引擎：模型加载、声纹持久化、按行合成落盘
├── ui/index.html        界面（单文件，原生 JS，无构建）
├── config.json          配置
├── requirements.txt     依赖（已锁版本）
├── CHANGELOG.md         版本记录
├── .github/workflows/   CI：mock 模式的三平台冒烟测试
├── docs/
│   ├── FAQ.md
│   ├── ROYAL-VOICE.md
│   └── screenshots/     截图（放这里，README 顶部取消注释即可显示）
├── logs/                启动日志（运行时生成）
├── voices/              音色库（运行时生成）
├── output/              音频输出（运行时生成）
└── models/              ModelScope 下载缓存（运行时生成）
```

> `logs/`、`voices/`、`output/`、`models/`、`.venv/` 都在 `.gitignore` 里，
> 首次运行会自动创建。音色文件（`*.qwen3tts`）含个人声纹，默认不入库。

---

## 常见问题

完整版见 [docs/FAQ.md](docs/FAQ.md)，这里列最常踩的：

**第一次点「创建音色」卡很久？** 在下载并加载 4 GB 模型，看控制台 `[model] loading ...`。

**显存不够 / OOM？** `batch_size` 改 1，`dtype` 改 `fp16`；或 `start.bat cpu`。

**macOS 双击没反应？** 先 `chmod +x start.command`；再看 `logs/start.log`。

**Windows 双击窗口一闪而过？** 看 `logs/start.log`。历史上出现过 bat 被存成 LF 换行导致
cmd 解析成全乱码的情况——本仓库的 `start.bat` 保证是 **纯 ASCII + CRLF**，改动它时请注意。

**pip 装到一半失败？**
`pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple` 后重试。

**参考音怎么选？** 3~10 秒、单人说、无 BGM、无混响、音量正常；有原文一定填原文。

---

## 路线图

- [ ] 音色库导出/导入（`.qwen3tts` 打包，方便团队共享）
- [ ] 按 txt 文件批量导入、按角色多音色拼一段对话
- [ ] SRT 时间轴对齐输出
- [ ] 试听对比（A/B 两个变调参数）
- [ ] Docker 镜像
- [ ] 英文界面

---

## 免责声明

**声音克隆涉及他人人格权与著作权，请只克隆你拥有合法使用权的声音，并取得被克隆人的明确同意。**
本项目只是把开源模型包了一层界面，不对使用者的行为负责；
不得用于伪造他人身份、诈骗、诽谤或任何违法用途。模型本身的许可请遵循
[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) 的条款。

---

## 致谢

- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) —— 语音合成模型与 `qwen-tts` 包
- [Qwen3-TTS-Tokenizer-12Hz](https://huggingface.co/collections/Qwen/qwen3-tts) —— 语音编解码器
- [FastAPI](https://fastapi.tiangolo.com/) / [Uvicorn](https://www.uvicorn.org/) —— 服务层
- [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) —— 自带 ffmpeg，免装
- [ModelScope](https://www.modelscope.cn/) —— 国内模型分发

---

## License

[MIT](LICENSE)
