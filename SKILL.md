---
name: douyin-obsidian
description: "抖音内容提取与归档工具（视频 + 图文）。从抖音分享链接解析内容：视频帖子支持无水印下载、语音识别提取口播文案；图文帖子提取正文文字、批量下载图片。结构化归档到 Obsidian vault。触发场景：用户说'把这个视频转成文字''扒一下这个帖子''图片里说了什么''帮我保存到笔记''下载这个抖音视频''提取口播''转文字版''整理到知识库''存到 Obsidian''保存到 raw-data''发我文案''整理一下'；用户要求下载抖音无水印视频、保存图文图片、批量整理抖音收藏/喜欢的内容。当用户需要处理抖音链接、提取文案、转录语音、下载视频、下载图片、或批量整理抖音内容到 Obsidian 时使用此 skill。"
compatibility: 需要 Python 3.8+，需联网访问抖音。视频文案提取需要硅基流动 API
---

# 抖音内容提取与归档（视频 + 图文）

从抖音分享链接 → 自动识别内容类型 → 视频帖子走「Playwright 拦截 API → 无水印下载 → 语音识别 → 文案提取」管线，图文帖子走「正文提取 → 图片批量下载」管线 → 结构化 Markdown 归档，一键完成。



### 视频字幕处理规则

视频帖子只检测视频中的内嵌文本字幕轨道，不执行画面 OCR，也不会抽帧识别硬字幕。

有内嵌字幕时使用 FFmpeg 提取字幕；没有字幕时直接使用 FFmpeg 提取音频，然后调用硅基流动 SenseVoiceSmall 语音识别。

因此，本 skill 不再调用 PaddleOCR 或 EasyOCR，视频无字幕时仍需要硅基流动 API Key。

## 前置检查（每次对话必做）

### 步骤 1：统一入口解析链接，自动识别类型

```bash
cd scripts

# 自动识别帖子类型，一条命令搞定
python douyin_downloader.py --link "抖音分享链接" --action info
```

返回帖子类型（视频/图文）、ID、标题、作者、时长/图片数。**无需 API Key，先解析再决定后续步骤。**

> `douyin_downloader.py` 是统一入口，内部调用 `get_video_info()` 自动判断类型：
> - `type: video` → 视频帖子，需要硅基流动 API Key
> - `type: note` → 图文帖子，不需要 API Key

### 步骤 2：根据类型准备 API Key（仅视频帖子需要）

| 帖子类型 | 是否需要 API Key | 说明 |
|---------|----------------|------|
| 视频 | 需要 | 语音识别必需，见下方配置流程 |
| 图文 | 不需要 | 直接提取正文和图片 |

**视频帖子首次配置流程（对话交互）**：

```
环境变量 API_KEY / DOUYIN_API_KEY  →  有就用（最高优先级）
            ↓ 没有
~/.douyin-video/config.json        →  读持久化配置
            ↓ 也没有
→ 触发首次配置流程
```

**首次配置流程（对话交互）**：

```
🎬 检测到你还没有配置硅基流动 API Key。

这是视频文案提取必需的凭证，图文帖子不需要。免费获取，2 分钟搞定：

1. 打开 https://cloud.siliconflow.cn/
2. 注册账号（支持手机号 / 微信）
3. 登录后进入「API 密钥」页面
4. 点击「新建密钥」，复制以 sk- 开头的字符串
5. 把密钥粘贴给我，我帮你存好，以后不用再填

⚠️ 密钥只存在你本机，不会上传到任何地方。
```

用户发送 Key 后，执行：

```
python douyin_video.py --setup-key "<用户提供的密钥>"
```

返回成功消息：

```
✅ API Key 已保存，以后转录视频时不会再提醒你。
```

此后所有使用，Claude 先读取 `~/.douyin-video/config.json`，有 Key 直接走流程，全程静默。

### 步骤 3：首次使用配置中间产物保存偏好

首次执行提取前，先检查本地是否已保存中间产物偏好（不会输出 API Key）：

```bash
python douyin_downloader.py --show-intermediate
```

如果输出为 `NOT_CONFIGURED`，用大白话一次性向用户确认以下两项：

1. **中间产物要不要保留？**（可多选，或全部不保留）
   - 原视频（`.mp4`，自带声音）
   - 图文原图（`image_*` 图片文件）
   - 原始文字稿 / 语音转录原稿（`transcript.md`）
   - 说明：语音识别时临时提取的 `.mp3` 音频固定自动删除（原视频已包含音频）
2. **如果要保留，保存在哪个本地目录？**（例如 `D:\DouyinArchive`）

用户确认后，执行：

```bash
python douyin_downloader.py --setup-intermediate \
  [--keep-video] [--keep-images] [--keep-transcript] \
  [--save-dir "<用户指定的保存目录>"]
```

后续再使用时，直接读取 `~/.douyin-video/config.json` 中的 `intermediate` 偏好静默执行，不再反复询问；除非用户明确说要修改设置，或仅对当次任务临时覆盖。

## 环境安装

### 一键安装（推荐）

```bash
# 可选：仅检测环境并查看缺项报告（不执行安装）
python scripts/setup.py --check

# 自动先体检，缺什么补什么（已装项直接跳过）
python scripts/setup.py
```

该脚本面向 Windows 且仅依赖 Python 标准库，会自动完成：环境体检（Python 版本 / pip 或 uv / 依赖包 / FFmpeg / FFprobe / Chromium / API Key 状态）→ 仅批量补装缺失项（国内源优先：清华 PyPI 镜像 + 阿里 npmmirror Playwright 镜像首选；FFmpeg 优先通过 `winget` 自动配齐 `ffmpeg + ffprobe`，90 秒超时或失败自动回退清华源 `imageio-ffmpeg`）→ 安装后复检。Playwright Chromium 下载期间会实时输出进度。

### 手动安装

如果一键脚本失败，手动执行以下步骤：

**1. 安装 Python 依赖**

```bash
pip install requests ffmpeg-python playwright -i https://pypi.tuna.tsinghua.edu.cn/simple
```

**2. 安装 FFmpeg 二进制**

Windows 上 `ffmpeg-python` 包不包含 FFmpeg 可执行文件，需要单独安装：

```bash
pip install imageio-ffmpeg -i https://pypi.tuna.tsinghua.edu.cn/simple

# 找到 imageio-ffmpeg 自带的 FFmpeg 二进制并拷贝到 Python Scripts 目录
$sitePkgs = python -c "import site; print(site.getsitepackages()[0])"
$ffmpeg = Get-ChildItem -Path $sitePkgs -Recurse -Filter "ffmpeg*.exe" | Select-Object -First 1
Copy-Item $ffmpeg.FullName "$(Join-Path $(Get-Command python).Source '..\Scripts\ffmpeg.exe')"

# 卸载搬运工包
pip uninstall -y imageio-ffmpeg
```

**3. 安装 Playwright 浏览器**

```bash
playwright install chromium
```

**4. 配置 API Key**

首次使用时，按「前置检查」中的对话流程配置。

## 使用方法

### 命令行方式

```bash
cd scripts

# === 推荐：统一入口（自动识别类型，一条命令搞定）===

# 仅查看帖子信息（自动识别类型，无需 API Key）
python douyin_downloader.py --link "抖音分享链接" --action info

# 提取内容（自动判断类型，视频需 API Key）
python douyin_downloader.py --link "抖音分享链接" --action extract --output ./output

# 安静模式（减少输出）
python douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --quiet

# 视频帖子提取文案并同时保存视频
python douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --save-video

# 查看当前中间产物保存偏好（不包含 API Key）
python douyin_downloader.py --show-intermediate

# 配置中间产物保存偏好（视频/图片/原始文字稿可选，临时音频固定删除）
python douyin_downloader.py --setup-intermediate --keep-video --keep-images --keep-transcript --save-dir "D:\DouyinArchive"

# === 单独脚本（也可直接使用）===

# 视频帖子
python douyin_video.py --link "抖音分享链接" --action download --output ./videos
python douyin_video.py --link "抖音分享链接" --action extract --output ./output
python douyin_video.py --setup-key "你的硅基流动密钥"

# 图文帖子
python douyin_note.py --link "抖音分享链接" --action extract --output ./output --quiet
```

### Python 代码调用

```python
from douyin_downloader import get_video_info

# 1. 先解析链接，自动识别类型
info = get_video_info("抖音分享链接")

# 2. 根据类型选择对应处理函数
if info.get("type") == "video":
    from douyin_video import process_video
    result = process_video("抖音分享链接", output_dir="./output")
elif info.get("type") == "note":
    from douyin_note import process_note
    result = process_note("抖音分享链接", output_dir="./output")
else:
    raise ValueError(f"未知的帖子类型: {info.get('type')}")
```

## 执行流程

### 步骤 1：解析链接，识别类型

```bash
# 统一入口，自动识别类型
python douyin_downloader.py --link "<分享链接>" --action info
```

返回帖子类型（视频/图文）、ID、标题。解析失败就不用往下走了。如果识别为**图文帖子**，直接使用 `--action extract` 继续；如果为**视频帖子**，进入步骤 2。

### 步骤 2：视频帖子 - 提取文案

```bash
python douyin_downloader.py \
  --link "<分享链接>" --action extract \
  --output "<临时目录>" --quiet
```

- **安静模式 `--quiet` 必加**：用于抑制逐帧进度条（下载百分比、图片计数）刷屏
- **阶段里程碑不受 `--quiet` 影响**，会照常输出，形如：

  ```
  [1/5] 正在解析抖音分享链接
  [1/5] 视频帖子 | 时长 42 秒 | 作者 xxx
  [2/5] 正在下载视频
  [3/5] 检测内嵌字幕
  [4/5] 未检测到内嵌字幕，开始提取音频
  [5/5] 正在保存文案
  ```

  **必须把这些里程碑转述给用户**（如「正在下载视频…」「正在识别语音，约需 20 秒」），
  否则用户会在几十秒里看不到任何反馈，误以为卡死。调用前先交代总步骤数。
- 先输出到临时目录，不要直接写进 vault——要经过整理再入库
- 如果 `intermediate.keep_video` 为 `true`（或用户本次明确要求保留视频），命令中必须加上 `--save-video`；保留的 `.mp4` 会保存在 `<临时目录>/<视频ID>/<视频ID>.mp4`，与 `transcript.md` 同级
- 语音识别时临时提取的 `.mp3` 音频无论如何都会固定自动删除
- 视频帖子需要硅基流动 API Key，首次使用会引导配置

流程：下载视频 → 检测内嵌字幕 → 无字幕则提取音频 → 语音识别 → 保存文案

产物：`<临时目录>/<视频ID>/transcript.md`

### 步骤 3：图文帖子 - 提取正文和图片

```bash
python douyin_downloader.py \
  --link "<分享链接>" --action extract \
  --output "<临时目录>" --quiet
```

- **无需 API Key**，图文帖子直接提取页面正文并批量下载图片

产物：`<临时目录>/<笔记ID>/transcript.md` + `<帖子ID>_image_001.jpg` 等图片文件

> ⚠️ 以下为脚本的**临时输出文件结构**，**不是最终归档格式**。提取后需经过步骤 4 的结构化整理才能入库。

## 输出格式

提取内容后，每个帖子保存到独立文件夹：

```
output/
├── 7600361826030865707/           # 视频/笔记ID为文件夹名
│   └── transcript.md              # Markdown 格式文案文件
├── 7581044356631612699/           # 图文帖子示例
│   ├── transcript.md              # 正文内容
│   ├── 7581044356631612699_image_001.jpg  # 下载的图片
│   ├── 7581044356631612699_image_002.jpg
│   └── 7581044356631612699_image_003.jpg
└── ...
```

### 视频帖子输出结构

```
<视频ID>/
├── transcript.md                   # 包含逐字稿
└── <视频ID>.mp4                    # 使用 --save-video 时保存
```

### 图文帖子输出结构

```
<笔记ID>/
├── transcript.md                   # 包含正文和图片引用
├── <帖子ID>_image_001.jpg          # 下载的图片（格式可能为 jpg/webp/png）
├── <帖子ID>_image_002.jpg
└── ...
```

transcript.md 格式：

```markdown
# <标题>

| 属性 | 值 |
|------|----|
| 类型 | 图文 |
| ID | `xxx` |
| 提取时间 | 2026-08-06 xx:xx:xx |

---

## 正文内容

<desc 字段内容>

## 原始图片

![图片1](<帖子ID>_image_001.webp)
```

### 步骤 4：结构化整理

读取 transcript.md，加工成知识库笔记。**不要直接搬运原始转录**，要做两层：

1. **提炼层**：核心观点、结构化表格、方法论要点
2. **原文层**：完整原始文案放进 `<details>` 折叠块保留

**回答质量标准（硬性要求，每条笔记必过）**：

1. **满分回答**：交付直接可用的成品——有结论、有依据、有行动指引，像一篇能直接拿去用/转发/复习的笔记，而不是流水账或草稿
2. **实战经历感**：提炼时注入真实场景细节与判断——具体数字、踩坑点、对比结论、经验谈，避免教科书式空泛叙述（"要重视""要严谨"这类口号没有价值）
3. **完整不遗漏**：原文所有关键信息必须保留——核心观点、数据、步骤、金句一个都不能丢；提炼层拿不准是否重要的，保留到原文折叠块，宁可多留不可少收

收尾自检：写完笔记后对照原文检查一遍——有没有漏掉的关键点？有没有空话？用户读完是否可以直接照做？

**视频帖子**：读取字幕或者语音逐字稿，提炼内容。

- **ASR 错字必须顺手修正**：语音识别（SenseVoiceSmall）会产生同音错字、断句缺失。
  整理时顺带修正明显错字、补上标点与断句。
  **仅修正识别错误，禁止改写、扩写、总结原文含义**；存疑处保留原文并标注 `〔?〕`。
  这一步无需额外调用 API——你在整理时通读原文，天然就是纠错环节。

**图文帖子**：读取 desc 文案 + 读取原始图片（用视觉能力），提炼图片中的表格和数据。

frontmatter 必填字段：

```yaml
---
title: <内容主题，不要用原标签串>
date: <转录日期>
source: 抖音
author: <创作者>
video_id: "<视频ID>"
url: <分享链接>
duration: <秒数，图文帖子可不填>
type: raw-data
category: <relationships / knowledge / misc>
tags: [...]
---
```

**结构化笔记规范：**

按内容长度和复杂度分三档，避免对简单内容过度结构化：

### 轻量档（< 500字，简单图文/口语闲聊）

```
1. frontmatter
2. 核心观点 / 一句话摘要
3. 主体内容（简洁叙述或列表）
4. 总结 / 要点提炼
5. 原始图片 / 附件
6. 原文 <details> 折叠块
```

- 不需要目录

### 标准档（500-2000字，有明确主题/步骤/对比）

```
1. frontmatter
2. 目录（不超过5项）
3. 核心观点
4. 主体内容（表格/列表/分层段落）
5. 要点提炼（简短表格或列表）
6. 原始图片 / 附件
7. 原文 <details> 折叠块（可选，视原文价值决定）
```

### 深度档（> 2000字，多章节/多主题/复杂数据/视频逐字稿）

```
1. frontmatter
2. 目录
3. 核心观点
4. 主体内容（按原始结构或多层H2/H3）
5. 总结 / 方法论
6. 原始图片 / 附件
7. 原文 <details> 折叠块
```

### 结构优先级（重要）

1. **原内容自带明确结构**（如分章节图文、系列视频、分步骤教程）→ **优先保留原始结构**，按原章节顺序编排
2. **原内容无明显结构**（如口语闲聊、随机分享）→ 按逻辑重新组织：先总后分

内容组织原则：

- **结构优先**：原内容自带章节/分段/步骤结构时，直接沿用原始结构，不要强行重组
- **先总后分**：总览表格 → 逐层展开细节（仅在无原生结构时作为默认组织方式）
- **按主题分组**：相关内容放一起，不要按来源分散
- **用表格代替段落**：数据、对比、清单优先用表格
- **重点数据加粗**：关键数字、百分比用 `**加粗**` 突出
- **保持叙事线**：观点 → 证据 → 结论 → 行动建议
- **轻量/标准档图片放末尾**：正文中不插入图片，所有图片统一放在文末「原始图片」区块
- **深度档图文就近**：当文本内容较多、需要对照理解时，图片可插入在对应位置
- **STAR 法则（项目经历/案例复盘类）**：项目经历、案例拆解或问题复盘类内容，优先按 **STAR 法则**整理：S（Situation 情境）→ T（Task 任务）→ A（Action 行动）→ R（Result 结果）；原内容自带 STAR 结构时保留并强化，叙述散乱时按 STAR 重组补全

### 步骤 5：归档与索引

> 所有归档操作均在 Obsidian vault 根目录下执行，使用相对路径。

#### 文件命名与放置

- **结构化笔记（.md）**：直接放在对应分类目录下，三位数字前缀命名，如 `001-self-integrity-scale.md`
- **图文帖子图片**：统一放入该分类目录下的 `media/` 文件夹，以笔记名建立同名子目录存放，如：
  ```
  0-raw-data/01-knowledge/
  ├── 026-douyin-anime-style-prompts-8styles.md          # 笔记文件
  └── media/
      └── 026-douyin-anime-style-prompts-8styles/       # 图片子目录
          ├── <帖子ID>_image_001.webp
          ├── <帖子ID>_image_002.webp
          └── ...
  ```
- **视频帖子**：若 `intermediate.keep_video` 为 `true`（或用户本次要求保留），提取时使用 `--save-video` 参数；视频会生成在 `<临时目录>/<视频ID>/<视频ID>.mp4`，归档清理前按下方规则拷贝到 `intermediate.save_dir`（或用户本次指定目录）

#### 分类规则

根据内容主题选择 `category`：
- `relationships` — 感情相关
- `knowledge` — 知识/技能/AI 相关
- `misc` — 游戏、娱乐、其他未分类内容

#### 索引更新

- 更新对应分类目录下的索引文件（如 `00-knowledge-index.md`、`0-fun-index.md`），添加新条目链接
- 索引条目格式：`[[文件名]] — 内容简述`

#### 清理

- 删除 `<临时目录>` 前，先读取 `intermediate` 偏好（或当次用户临时覆盖）：
  - 若 `keep_video`、`keep_images`、`keep_transcript` 中至少有一项为 `true` 且 `save_dir` 非空，将对应文件从 `<临时目录>/<视频ID或笔记ID>/` 拷贝到 `<save_dir>/<视频ID或笔记ID>/`：
    - `keep_video` → `<视频ID>.mp4`
    - `keep_images` → `<帖子ID>_image_*.*`
    - `keep_transcript` → `transcript.md`
  - 语音识别生成的 `.mp3` 临时音频固定自动删除，不拷贝保留。
- 拷贝完成后（或无需保留任何中间产物时），删除 `<临时目录>`。

## 技术原理

### 策略总览：移动端优先 + Playwright 三层回退

1. **首选：移动端分享页（手机端 UA）**
   - 直接请求 `www.iesdouyin.com/share/{video|note}/{id}/` 并解析页面 `window._ROUTER_DATA`，无需启动无头浏览器，通常约 0.5 秒即可返回结果，同时提取作者、时长与互动数据。
2. **回退：Playwright 无头浏览器**（当移动端页面解析失败或字段缺失时自动启用）
   - **图文优先层**：从页面 SSR 注入数据 `self.__pace_f` 提取正文和图片
   - **桌面端 API**：拦截 `aweme/v1/web/aweme/detail/` API 的 JSON 响应
   - **移动端 API**：拦截 `aweme/aweme/post` 相关响应作为兜底

统一入口 `douyin_downloader.py` 在步骤 1 完成解析后，会将 `info` 直接传递给 `douyin_video.py` / `douyin_note.py` 复用，避免重复解析。

## 常见问题

### 无法解析链接

- 确保链接是有效的抖音分享链接
- 链接格式通常为 `https://v.douyin.com/xxxxx/` 或完整的抖音视频 URL
- 如果 Playwright 无法打开页面，检查网络连接

### 提取文案失败

- 确认 API Key 已配置（仅视频帖子需要）
- 运行 `python douyin_video.py --setup-key "你的密钥"`
- 确保 API 密钥有效且有足够的配额
- 确保 FFmpeg 和 Playwright 已正确安装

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

### 下载速度慢

- 这取决于网络条件和视频大小
- 脚本会显示下载进度

## 安全说明

- **本地配置存储**：API Key 与中间产物保存偏好仅保存在用户本地 `~/.douyin-video/config.json`，不会被上传或同步
- **密钥传输**：仅通过 HTTPS `Authorization: Bearer` 头发送给硅基流动 API，不写入任何日志
- **外发域名**：仅 `api.siliconflow.cn`（语音识别）、`www.iesdouyin.com`（移动端分享页解析）和抖音 CDN 域名（视频/图片下载）
- **subprocess 用途说明**：`subprocess` 仅用于调用 ffmpeg / ffprobe 处理音视频，参数均为硬编码，不存在命令注入风险。脚本不包含 `socket` / `pickle` / `eval` / `exec` 等调用
- **图文帖子**：不涉及任何 API 调用，仅从抖音页面提取公开数据
- **Playwright 数据**：仅用于拦截抖音公开 API 响应，不上传任何数据

## 注意事项

- 本工具仅供学习和研究使用
- 使用时需遵守相关法律法规
- 请勿用于任何侵犯版权或违法的目的
- Playwright 需要下载 Chromium 浏览器（约 300MB），首次安装可能需要一些时间
