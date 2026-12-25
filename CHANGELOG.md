# douyin-obsidian 更新日志

## 目录

- [v2.1.0 — 2026-08-31](#v210--2026-08-31) ⭐ 架构拆分与可观测性升级
- [v2.0.1 — 2026-08-14](#v201--2026-08-14) 图文帖子解析修复
- [v2.0.0 — 2026-08-14](#v200--2026-08-14) Playwright API 拦截方案
- [v1.0.0 — 原版](#v100--原版)

---

## v2.1.0 — 2026-08-31

### 核心改进

- **可观测性**：新增 `stage()` 阶段里程碑输出（视频 5 阶段 / 图文 3 阶段），不受 `--quiet` 抑制，避免长任务期间黑屏无反馈。
- **音频优化**：`extract_audio` 降采样为 16kHz / 单声道 / 32kbps（体积大幅下降）；超过 480s 或 20MB 时自动分段转写并合并结果。
- **网络健壮性**：所有 `requests` 调用均补齐超时参数；引入 `requests.Session` 指数退避重试 3 次（覆盖 429/500/502/503/504，并显式允许 `POST` 重试）。
- **FFmpeg / FFprobe 路径定位**：新增 `_resolve_bin()` 五级查找（PATH → 当前 Python 环境目录 → Windows WinGet 安装目录 → `ffmpeg-python` 默认路径 → 同级目录），并在 `extract_audio` / `split_audio` 中显式传入解析后的 `ffmpeg` 路径，安装后无需重启终端或手动配置 `PATH` 即可调用；未安装 `ffprobe` 时优雅跳过内嵌字幕检测并直接走语音识别，不再因缺少 OpenCV 崩溃。
- **按需自动安装器**：重写 `scripts/setup.py`（面向 Windows、仅依赖标准库），支持 `--check` 仅体检与默认「先检测、缺啥补啥」增量安装；国内网络优先（清华 PyPI 镜像 + 阿里 npmmirror Playwright 镜像首选，失败自动回退官方源）；FFmpeg 优先通过 `winget` 安装完整版 `Gyan.FFmpeg`（含 `ffmpeg + ffprobe`，90 秒超时防卡死），失败自动回退清华源 `imageio-ffmpeg`；Chromium 下载实时输出进度。
- **解析提速与兼容性修复**：优先使用手机端 UA 解析 `www.iesdouyin.com` 分享页（免开浏览器，失败自动回退 Playwright）；补全移动端回退中的作者 / 时长 / 互动数据字段；统一入口与子脚本复用 `info` 解析结果避免重复解析；补齐 `from __future__ import annotations` 确保 Python 3.8+ 注解兼容。
- **文档与提示词**：`SKILL.md` 新增 ASR 同音错字纠错规则（仅修错字不改写，存疑标 `〔?〕`）与阶段里程碑转述要求；保留并整合「回答质量标准」；修正 `README.md` 与 `SKILL.md` 中关于 `subprocess` 的安全说明。

### 破坏性变更（Breaking Changes）

- 脚本拆分为 `douyin_downloader.py`（统一入口，自动识别视频/图文）+ `douyin_video.py`（视频管线）+ `douyin_note.py`（图文管线）。
- 移除了旧版 `douyin_browser_extract.py` 与 `douyin_pipeline.py`。
- 统一入口 `douyin_downloader.py` 移除 `--action download`、`--api-key`、`--setup-key`；这些参数均保留在 `douyin_video.py` 中。

---

## v2.0.1 — 2026-08-14

### 修复内容

**修复图文帖子解析失败问题。图文帖子不触发 `aweme/detail` API，且 `_ROUTER_DATA` 已失效，现改为从 `self.__pace_f` 提取 SSR 数据。**

### 问题描述

图文帖子访问 `/note/{id}` 路由，前端不走 `aweme/detail` API，而是通过 SSR 渲染。同时抖音新版页面已不再在 HTML 中嵌入 `_ROUTER_DATA` 变量，导致旧版解析路径全部失效。

| 解析路径 | 视频帖子 | 图文帖子 | 状态 |
|---------|---------|---------|------|
| Playwright 拦截 `aweme/detail` API | ✅ 可用 | ❌ 不触发此 API | 图文需另寻路径 |
| 旧版 `_ROUTER_DATA` 页面解析 | ❌ 失效 | ❌ 失效 | HTML 中不再嵌入此变量 |

### 解决方案

通过 Playwright 的 `page.evaluate` 在浏览器环境中检查，发现数据实际存储在 `self.__pace_f`（React 内部渲染队列）中，且**未被转义**：

```javascript
self.__pace_f.push([1, "7:[\"$\",\"$L9\",null,{\"awemeId\":\"7672687883091211718\",\"aweme\":{...}}]"])
```

提取流程：遍历 `self.__pace_f` → 找到包含 `awemeId` 的条目 → 提取 JSON 字符串 → `JSON.parse()` 解析 → 从 `aweme.detail` 中提取 `images` / `desc` / `authorInfo`。

### 修改文件

`scripts/douyin_downloader.py`

| 修改点 | 内容 |
|--------|------|
| `_parse_with_playwright` | 新增 SSR 数据提取逻辑，优先从 `self.__pace_f` 提取图文帖子数据 |
| `_extract_note_info` | 新增方法，处理图文帖子的数据标准化，兼容 `pacef_note_info` 和原始 `detail` dict 两种格式 |
| `extract_text` | 补充图文作者信息，控制台输出检测到图文帖子的提示 + 作者/标题信息 |

### 解析优先级（修复后）

```
1. self.__pace_f SSR 数据（图文 + 视频，新版）
   └── 返回 type: 'note' 或 type: 'video'
2. aweme/detail API 响应（视频，旧版回退）
3. aweme/post API 响应（视频，移动端回退）
4. _ROUTER_DATA 解析（旧版回退，可能已失效）
```

### 解决的 Issue

- ~~图文帖子 `--action info` 报错「无法从抖音页面解析视频信息」~~
- ~~`_ROUTER_DATA` 解析在图文帖子上失效~~

### 待观察

- `self.__pace_f` 是 React 内部实现，未来抖音改版可能再次失效

---

## v2.0.0 — 2026-08-14

### 重大变更

**适配抖音页面结构变更，原 `_ROUTER_DATA` 解析已失效，全面升级为 Playwright API 拦截方案。**

### 核心改进

| 模块 | 变更内容 |
|------|----------|
| `scripts/douyin_downloader.py` | 新增 `DouyinProcessor` 类，使用 Playwright 无头浏览器拦截 `aweme/v1/web/aweme/detail/` API |
| 视频帖子管线 | 桌面端 Chrome UA → 拦截 API → 提取无水印视频地址 → 下载 → 语音识别 → 文案提取 |
| 三层回退策略 | 桌面端 API → 移动端 API → legacy `_ROUTER_DATA`，确保最大兼容性 |
| `scripts/setup.py` | 新增 `playwright` 依赖安装 + Chromium 浏览器自动安装 |
| `SKILL.md` | 更新技术原理章节、三层回退策略说明、安全说明 |
| `README.md` | 更新环境要求、管线描述、故障排查 |

### 新增依赖

- `playwright` — 无头浏览器自动化
- `playwright install chromium` — 自动安装 Chromium

### 解决的问题

- ~~`KeyError: 'videoInfoRes'`~~ — 原 `_ROUTER_DATA` 解析因抖音页面结构变更失效
- ~~`a_bogus` 签名错误~~ — 直接 Python requests 调用被抖音反爬拦截，Playwright 在浏览器上下文中生成有效签名
- ~~Playwright 非无头超时~~ — 使用 headless 模式 + `domcontentloaded` + 8s 等待解决

### 兼容性

- Python 3.8+
- FFmpeg（视频语音识别必需）
- Playwright + Chromium（视频 API 拦截必需）
- 硅基流动 API Key（仅视频帖子需要）

---

## v1.0.0 — 原版

### 功能

- 视频帖子：`_ROUTER_DATA` → `videoInfoRes` 解析（**已失效**）
- 图文帖子：页面正文提取 + 图片批量下载
- 结构化归档到 Obsidian vault

### 状态

> ⚠️ 因抖音页面结构变更，原版解析管线已失效，请使用 v2.0.0 及以上版本。
