# 截图

把界面截图放进这个目录，然后在根目录 `README.md` 顶部取消那段注释即可显示。

建议两张：

| 文件名 | 内容 | 建议尺寸 |
|---|---|---|
| `ui-clone.png` | 「① 音色克隆」页签，带 2~3 个已建音色 | 1600×1000 左右 |
| `ui-synth.png` | 「② 批量合成」页签，跑到一半或已完成 | 1600×1000 左右 |

拍摄建议：

- 用系统截图（Win: `Win+Shift+S`；mac: `Cmd+Shift+4`）
- 深色背景，浏览器窗口最大化，隐藏书签栏
- 台词用示例文本，别放真实客户内容
- 音色名用 `旁白`、`角色A` 这类中性示例，**不要用真人姓名**
- 图片压一下（pngquant / squoosh），单张控制在 300 KB 内

README 里对应的那段（把外层注释删掉）：

```html
<p align="center">
  <img src="docs/screenshots/ui-clone.png" width="48%" alt="音色克隆页">
  <img src="docs/screenshots/ui-synth.png" width="48%" alt="批量合成页">
</p>
```
