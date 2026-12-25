# douyin-obsidian

[douyin-obsidian](https://github.com/zzybrim/douyin-obsidian) 是一个 Claude Code Skill（基于 [yzfly/douyin-mcp-server](https://github.com/yzfly/douyin-mcp-server) 二次开发），支持抖音视频文案提取与图文笔记内容提取。

- **图文帖子提取**：支持抖音图文笔记的正文提取与图片批量下载
- **结构化归档到 Obsidian**：一键提取视频文案和图文内容，根据内容文字总量自动生成轻量/标准/深度三档结构化 Markdown 文档，直接保存至 Obsidian 知识库

从抖音分享链接自动识别内容类型：视频帖子走「Playwright 拦截 API → 无水印下载 → 检测内嵌字幕 → 无字幕时语音识别 → 文案提取」管线，图文帖子走「正文提取 → 图片批量下载」管线，结构化 Markdown 归档，一键完成。

![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![Obsidian](https://img.shields.io/badge/obsidian-skill-green)

📋 版本变更记录见 [CHANGELOG.md](CHANGELOG.md)

## 功能特性

- 🎬 **视频帖子**：Playwright 拦截桌面端 API → 无水印下载 + 内嵌字幕检测 / 无字幕时语音识别 + 保存视频文件
- 🖼️ **图文帖子**：提取正文文字 + 批量下载图片
- 📝 **结构化归档**：自动生成符合 Obsidian 知识库规范的 Markdown 笔记
- 🔐 **安全存储**：API Key 仅保存在本地，不上传
- ⚡ **一键安装**：提供自动安装脚本，自动配置 FFmpeg

## 环境要求

- Python 3.8+
- FFmpeg（视频帖子语音识别必需，一键安装脚本会自动配置）
- Playwright + Chromium（视频帖子 API 拦截必需，一键安装脚本会自动配置）
- 硅基流动 API Key（仅视频帖子需要，[免费获取](https://cloud.siliconflow.cn/)）

## 快速开始

### 方式一：一句话让 AI Agent 自动安装（推荐）

把下面这句话直接发给你的 AI Agent（Claude Code / Codex / 豆包 / Antigravity 等）：

> 帮我安装 https://github.com/zzybrim/douyin-obsidian 这个 skill：先检测我当前电脑的 Python / 依赖 / FFmpeg / Playwright 环境，缺什么补什么，安装后做一下可用性检查。

**给 AI Agent 的标准安装流程：**

1. 克隆仓库到当前 Agent 的 skills 目录（例如 Claude Code 为 `~/.claude/skills/douyin-obsidian`）。
2. 选用电脑上可用的 Python 3.8+ 环境（优先避开 Windows 应用商店空壳 `python`）。
3. 运行 `python scripts/setup.py`（面向 Windows、仅依赖标准库；会**先体检，缺啥补啥**，已装项自动跳过；国内源优先——清华 PyPI 镜像 + 阿里 npmmirror Playwright 镜像首选；FFmpeg 优先通过 `winget` 自动配齐 `ffmpeg + ffprobe`，90 秒超时或失败自动回退清华源 `imageio-ffmpeg`）。
4. 运行 `python scripts/douyin_downloader.py --help` 验收；图文帖子立即可用，视频帖子首次使用时再引导用户配置免费硅基流动 API Key。

### 方式二：手动安装

#### 1. 克隆到 Agent Skills 目录

```bash
# Claude Code
git clone https://github.com/zzybrim/douyin-obsidian.git ~/.claude/skills/douyin-obsidian

# Codex CLI（项目级）
git clone https://github.com/zzybrim/douyin-obsidian.git .codex/skills/douyin-obsidian
```

#### 2. 先体检，再按需补装依赖

```bash
# 仅体检当前环境（不安装）
python scripts/setup.py --check

# 自动体检，缺什么补什么（已装项自动跳过）
python scripts/setup.py
```

#### 3. 配置 API Key（仅视频帖子需要）

向 Agent 发送抖音视频链接时，如果检测到未配置 API Key，会引导你完成首次配置：

1. 打开 https://cloud.siliconflow.cn/ 注册账号
2. 创建 API 密钥（以 `sk-` 开头）
3. 把密钥粘贴给 Agent，自动保存到 `~/.douyin-video/config.json`

## 使用方式

配置完成后，向 AI Agent 发送抖音链接即可自动调用：

```
把这个视频转成文字：https://v.douyin.com/xxxxx/
```

Agent 会自动完成：解析链接 → 识别帖子类型 → 提取内容 → 整理成知识库笔记。

### 触发条件（Trigger）

当用户表达以下任一意图时，自动触发本 skill：

**视频内容提取类**
- "把这个视频转成文字""提取文案""发我文案""口播是什么"
- "提取这个抖音视频的文案""扒一下口播""转录一下"
- "总结一下这个视频""讲了什么""核心观点是什么"

**图文内容提取类**
- "图片里说了什么""图里讲了什么""文字内容是什么"
- "提取图片文字""把图里的内容打出来"
- "这个图文帖子的正文"

**下载/保存类**
- "下载这个抖音视频""无水印下载""保存视频到本地"
- "下载这些图片""把图片保存下来""批量下载图片"
- "保存到 Obsidian""存到笔记""存到 raw-data"
- "整理到知识库""归档一下""保存到我的 vault"

**批量/整理类**
- "整理一下我的抖音收藏""批量整理抖音内容"
- "把喜欢的内容都存下来""扒一下我收藏的"

**同义/口语变体**
- "巴拉巴拉巴拉（这个链接）""帮我看看这个抖音"
- "转成笔记格式""整理成 Obsidian 格式"
- "提取+归档""转存到笔记"

## 工作原理

### 前置检查

每次对话先解析链接，识别帖子类型：

```bash
# 统一入口，自动识别类型
python scripts/douyin_downloader.py --link "抖音分享链接" --action info
```

返回帖子类型（视频/图文）、ID、标题。无需 API Key。

### 视频帖子处理流程

```
分享链接 → Playwright 拦截 aweme/detail API → 提取无水印视频地址 → 下载视频 → 提取音频 → 语音识别 → 文案提取 → 结构化 Markdown 笔记
```

四层数据源回退策略：

**图文帖子**先尝试从页面 SSR 注入数据 `self.__pace_f` 提取正文和图片（首选），再走以下 API 回退：
1. 桌面端 `aweme/v1/web/aweme/detail/` API（首选）
2. 移动端 `aweme/v2/aweme/post/` API（回退）
3. 页面 `_ROUTER_DATA` 解析（最终回退）

**视频帖子**使用以下三层回退：
1. 桌面端 `aweme/v1/web/aweme/detail/` API（首选）
2. 移动端 `aweme/v2/aweme/post/` API（回退）
3. 页面 `_ROUTER_DATA` 解析（最终回退）

需要 API Key，输出：
- `transcript.md`（包含逐字稿）
- `<视频ID>.mp4`（使用 `--save-video` 时保存）

### 图文帖子处理流程

```
分享链接 → 提取页面正文 → 批量下载图片 → 结构化 Markdown 笔记
```

无需 API Key，输出：
- `transcript.md`（包含正文和图片引用）
- `<帖子ID>_image_001.jpg` 等图片文件

## 输出结构

```
output/
├── <视频ID或笔记ID>/
│   ├── transcript.md      # 文案内容
│   ├── <帖子ID>_image_001.jpg  # 下载的图片（图文帖子）
│   └── <视频ID>.mp4       # 视频文件（可选）
└── ...
```

## Obsidian 用户

在 Obsidian 中使用此 skill，推荐通过 **Obsidian 的 AI 插件**（如 claudian、Copilot、Smart Connections 等支持 skill 规范的插件）来调用，将本 skill 安装到对应插件的 skill 目录即可。

## 命令行使用

> ⚠️ **v2.1 变更提醒**：统一入口 `douyin_downloader.py` 已移除 `--action download` 和 `--setup-key`，这两个参数已移至 `douyin_video.py`。

- `--quiet`：安静模式，跳过下载进度条等详细输出，仅保留关键结果。

```bash
# === 推荐：统一入口（自动识别类型）===

# 仅查看帖子信息
python scripts/douyin_downloader.py --link "抖音分享链接" --action info

# 提取内容（自动判断类型，视频需 API Key）
python scripts/douyin_downloader.py --link "抖音分享链接" --action extract --output ./output

# 安静模式
python scripts/douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --quiet

# 视频帖子提取文案并同时保存视频
python scripts/douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --save-video

# === 单独脚本（也可直接使用）===

# 视频帖子
python scripts/douyin_video.py --link "抖音分享链接" --action download --output ./videos
python scripts/douyin_video.py --link "抖音分享链接" --action extract --output ./output
python scripts/douyin_video.py --setup-key "你的硅基流动密钥"

# 图文帖子
python scripts/douyin_note.py --link "抖音分享链接" --action extract --output ./output --quiet
```

## Python API

```python
# 方式一：使用统一入口脚本（推荐）
import subprocess
result = subprocess.run(
    ["python", "scripts/douyin_downloader.py", "--link", "抖音分享链接", "--action", "extract", "--output", "./output"],
    capture_output=True, text=True
)

# 方式二：直接调用（内部自动判断类型）
from douyin_downloader import get_video_info

info = get_video_info("抖音分享链接")

if info.get("type") == "video":
    from douyin_video import process_video
    result = process_video("抖音分享链接", output_dir="./output")
elif info.get("type") == "note":
    from douyin_note import process_note
    result = process_note("抖音分享链接", output_dir="./output")
else:
    raise ValueError(f"未知的帖子类型: {info.get('type')}")
```

## 常见问题

### 无法解析链接

- 确保链接是有效的抖音分享链接
- 链接格式通常为 `https://v.douyin.com/xxxxx/` 或完整的抖音视频 URL

### 提取文案失败

- 确认 API Key 已配置（仅视频帖子需要）
- 运行 `python douyin_video.py --setup-key "你的密钥"`
- 确保 API 密钥有效且有足够的配额
- 确保 FFmpeg 已正确安装（运行 `python scripts/setup.py` 验证）

### 图文帖子提取失败

- 确认链接指向的是图文帖子（多图帖子）
- 图文帖子依赖抖音页面数据，如果页面结构变更可能失效
- 检查输出目录是否有写入权限

### FFmpeg 相关错误

- Windows：确认 `ffmpeg.exe` 已存在于 Python Scripts 目录
- macOS：`brew install ffmpeg`
- Linux：`apt install ffmpeg`

### Playwright 相关错误

- 确保已安装 Chromium：`playwright install chromium`
- 如果安装失败，尝试：`playwright install --force chromium`
- 网络受限时可尝试镜像源
- 首次安装需要下载约 300MB 的浏览器文件

## 安全说明

- **API Key 存储**：仅保存在用户本地 `~/.douyin-video/config.json`，不会被上传或同步
- **密钥传输**：仅通过 HTTPS `Authorization: Bearer` 头发送给硅基流动 API，不写入任何日志
- **外发域名**：仅 `api.siliconflow.cn`（语音识别）和抖音 CDN 域名（视频下载）
- **subprocess 用途说明**：`subprocess` 仅用于调用 ffmpeg 视频处理和 pip / Playwright 依赖安装，参数均为硬编码，不存在命令注入风险。脚本不包含 `socket` / `pickle` / `eval` / `exec` 等调用
- **图文帖子**：不涉及任何 API 调用，仅从抖音页面提取公开数据
- **Playwright 数据**：仅用于拦截抖音公开 API 响应，不上传任何数据

## 免责声明

- **本项目仅供学习和研究使用**，不构成任何商业用途
- **使用者需遵守相关法律法规**，包括但不限于著作权法、网络安全法等相关规定
- **禁止用于侵犯知识产权的行为**，包括但不限于未经授权下载、传播受版权保护的内容
- **作者不对使用本项目产生的损失承担责任**，使用者应自行承担使用风险
- 使用时请尊重原创作者的合法权益，仅将提取的内容用于个人学习、研究等合法用途

## License

MIT
