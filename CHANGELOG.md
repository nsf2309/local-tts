# Changelog

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [0.1.0] - 2026-12-12

首个可用版本。

### 新增

- **音色克隆**：`create_voice_clone_prompt()` 的结果序列化为 `voices/<名字>.qwen3tts`，
  合成时直接加载，不再重复分析参考音频。
  序列化不可用时自动降级为「存参考音 + 原文，加载时重算并缓存」。
- **按行批量合成**：一行一句、一行一个 MP3，一次请求可喂多行（`batch_size`）。
- **按内容命名**：`NNN_<文本>.mp3`，清洗非法字符、超长截断、重名加后缀，附 `manifest.json`。
- **网页界面**：单文件 HTML + 原生 JS，无构建；克隆 / 合成两个页签，逐行实时状态、内嵌播放器、zip 打包。
- **三平台自适应**：CUDA / Apple MPS / CPU 自动探测；精度与注意力实现随设备切换，
  Apple Silicon 加载异常时自动回落 `float32 + sdpa`。
- **帝王后期链**：降调 + 胸腔共鸣 + 去浑浊 + 压缩 + 大殿混响 + 限幅，参数可在界面调、可整体关闭。
- **一键启动**：`start.bat` / `start.command` + `bootstrap.py`，
  自动建虚拟环境、装依赖、起服务、开浏览器；失败不闪退，全程写 `logs/start.log`。
- **MOCK 模式**：不加载模型即可跑通界面、切行、命名、落盘、打包全流程，便于改 UI 与 CI 冒烟。
- **HTTP API**：`/api/status`、`/api/voices`、`/api/synthesize`、`/api/jobs/{id}`、`/api/jobs/{id}/zip` 等。

### 已知限制

- 只支持 Python 3.10 ~ 3.12（暂无 3.13/3.14 的 PyTorch 轮子）。
- 一个音色对应一个参考音频；多角色对白需分次合成。
- 界面暂无英文版。

### 修复（开发过程中）

- `start.bat` 若被存成 LF 换行，cmd 会把整份文件解析成乱码行、表现为「双击没反应」。
  现在 `start.bat` 保持纯 ASCII + CRLF，并用 `.gitattributes` 锁死换行。
- `uv venv` 创建的虚拟环境默认不含 pip，引导器改为优先 `uv pip install`，回退 `ensurepip`。
