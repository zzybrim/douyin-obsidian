# douyin-obsidian

[![Python](https://img.shields.io/badge/python-3.8%2B-blue)](https://www.python.org/)
[![Agent Skill](https://img.shields.io/badge/Agent-Skill-green)](SKILL.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

通用的 **AI Agent Skill**——发一条抖音分享链接，自动提取无水印视频口播文案或图文正文与图片，整理为可直接复用的结构化 Markdown 笔记（在 Obsidian 知识库目录下使用即可直接归档，也适用于任意本地目录）。

> 基于 [yzfly/douyin-mcp-server](https://github.com/yzfly/douyin-mcp-server) 二次开发 · 版本变更见 [CHANGELOG.md](CHANGELOG.md)

## 核心能力

- **视频帖子**：免 Cookie 解析无水印视频，优先提取内嵌字幕；无字幕时降采样提取音频，调用免费云端语音识别（长音频自动分段），顺手修正同音错字。
- **图文帖子**：无需 API Key，自动提取正文并批量下载原图，配合 Agent 视觉能力提炼图片中的文字与表格。
- **结构化归档**：按内容体量自动采用轻量 / 标准 / 深度三档模板，保留原文 `<details>` 折叠块。
- **中间产物可控**：首次使用一次性询问是否保留原视频（`.mp4`，自带声音）、图文原图、原始文字稿（`transcript.md`）及保存目录；临时 `.mp3` 音频固定自动删除。

```text
抖音分享链接
  ├─ 视频帖子 ─► 无水印下载 ─► 检测内嵌字幕 ─(无字幕)─► 提取音频 ─► 语音识别 ─► 结构化 Markdown
  └─ 图文帖子 ─► 提取正文 + 批量下载原图 ────────────────────────► 视觉读图 ──► 结构化 Markdown
```

## 环境要求

- **Python 3.8+**（依赖包、FFmpeg、Playwright Chromium 均可由 `scripts/setup.py` 一键检测并补装）
- **硅基流动 API Key**（仅视频语音识别需要，[免费申请](https://cloud.siliconflow.cn/)；图文帖子和仅下载视频不需要）

## 快速开始

### 方式一：让 AI Agent 自动安装（推荐）

把下面这句话直接发给你的 AI Agent：

> 帮我安装 https://github.com/zzybrim/douyin-obsidian 这个 skill：放到我的 skills 目录，运行 `python scripts/setup.py` 检测并补齐缺失的 Python 依赖、FFmpeg 和 Playwright 环境，完成后检查可用性。

### 方式二：CLI / 手动安装

```bash
# 通过通用 skills CLI 安装
npx skills add zzybrim/douyin-obsidian

# 或直接克隆到你的 Agent skills 目录
git clone https://github.com/zzybrim/douyin-obsidian.git
```

安装后在 skill 目录内执行环境初始化（先体检、缺什么补什么，已装项自动跳过，国内镜像优先）：

```bash
python scripts/setup.py --check   # 仅查看环境缺项（可选）
python scripts/setup.py           # 自动补装缺失依赖
```

### 首次使用引导

无需手动改配置文件，首次触发时 Agent 会自动引导并持久化到本地 `~/.douyin-video/config.json`：

1. **硅基流动 API Key**（首次处理视频帖子时询问，图文帖子跳过）
2. **中间产物保存偏好**（首次提取时询问：原视频 / 图文原图 / 原始文字稿三项是否保留及保存目录）

之后每次使用均自动沿用，不再重复询问。

## 使用示例

安装完成后，直接向 AI Agent 发送抖音分享链接即可：

```text
把这个视频转成文字并整理成笔记：https://v.douyin.com/xxxxx/
提取这个图文帖子的正文和图片里的表格：https://v.douyin.com/xxxxx/
帮我无水印下载这个抖音视频保存到 D:\Videos：https://v.douyin.com/xxxxx/
```

脚本临时输出结构：

```text
output/
└── <视频ID或笔记ID>/
    ├── transcript.md            # 原始正文或语音逐字稿
    ├── <视频ID>.mp4             # 视频帖子开启保留时保存
    └── <帖子ID>_image_001.jpg   # 图文帖子下载的原图
```

<details>
<summary>命令行直接调用（进阶）</summary>

> 注：统一入口 `douyin_downloader.py` 仅包含 `info` / `extract` 与偏好管理；仅下载视频和配置 API Key 使用 `douyin_video.py`。

```bash
# 统一入口（自动识别视频 / 图文）
python scripts/douyin_downloader.py --link "抖音分享链接" --action info
python scripts/douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --quiet
python scripts/douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --save-video

# 查看 / 配置中间产物保存偏好（不包含 API Key）
python scripts/douyin_downloader.py --show-intermediate
python scripts/douyin_downloader.py --setup-intermediate --keep-video --keep-images --keep-transcript --save-dir "D:\DouyinArchive"

# 单独脚本
python scripts/douyin_video.py --link "抖音分享链接" --action download --output ./videos
python scripts/douyin_video.py --setup-key "你的硅基流动密钥"
python scripts/douyin_note.py --link "抖音分享链接" --action extract --output ./output --quiet
```

</details>

<details>
<summary>解析策略与常见问题</summary>

**四层解析回退（速度优先，失败自动降级）：**
1. 移动端分享页 `www.iesdouyin.com`（手机端 UA 解析 `_ROUTER_DATA`，免启动浏览器，约 0.5 秒）
2. Playwright 读取页面 SSR 数据 `self.__pace_f`（图文优先）
3. Playwright 拦截桌面端 `aweme/v1/web/aweme/detail/` API
4. Playwright 拦截移动端 `aweme/v2/aweme/post/` API

**常见排查：**
- **无法解析链接**：确认链接为有效抖音分享链接（`v.douyin.com/...` 或完整 URL），并检查网络连接。
- **视频提取失败**：确认已配置有效硅基流动 API Key，并运行 `python scripts/setup.py --check` 检查 FFmpeg 与 Chromium 状态。
- **Playwright 浏览器问题**：可尝试 `playwright install --force chromium`。

</details>

## 安全与免责声明

- **本地隐私**：API Key 与中间产物保存偏好仅保存在本机 `~/.douyin-video/config.json`，不上传、不同步；无需抖音 Cookie；外发请求仅涉及抖音公开页面/CDN 与硅基流动语音识别 API。
- **合规使用**：本项目仅供个人学习与研究使用，请遵守相关法律法规与原创作者版权，禁止用于侵权或非法用途。

## License

[MIT](LICENSE)
