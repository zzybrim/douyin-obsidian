#!/usr/bin/env python3
"""
抖音内容解析基础库

提供：
- 配置管理（API Key 读写）
- DouyinProcessor：解析抖音分享链接，返回标准化信息
- get_video_info()：便利函数，快速获取帖子信息

视频帖子和图文帖子的业务逻辑分别由 douyin_video.py 和 douyin_note.py 实现。
"""

from __future__ import annotations

import os
import re
import sys
import json
from pathlib import Path
from typing import Optional
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# ─── 依赖检查 ───────────────────────────────────────────────

try:
    import requests
except ImportError:
    print("缺少 requests，请运行: pip install requests")
    sys.exit(1)

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("缺少 playwright，请运行: pip install playwright")
    sys.exit(1)

# ─── 常量 ───────────────────────────────────────────────────

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Referer': 'https://www.douyin.com/',
}

MOBILE_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
}

CONFIG_DIR_NAME = ".douyin-video"
CONFIG_FILE_NAME = "config.json"
DOUYIN_DETAIL_API_PATTERN = "aweme/v1/web/aweme/detail"

# ─── 阶段里程碑输出 ─────────────────────────────────────────

def stage(step: str, message: str):
    """阶段里程碑输出，不受 --quiet 抑制。

    与逐帧进度条（下载百分比、图片计数）不同，里程碑用于让用户看清
    当前处于哪一步。此前 SKILL.md 要求「--quiet 必加」，导致所有进度
    输出被一律吞掉、用户黑屏干等 30-60 秒。现在二者分离：
      - 逐帧进度条 → 受 --quiet 控制（避免刷屏浪费 token）
      - 阶段里程碑 → 始终输出（保证可观测）
    """
    print(f"[{step}] {message}", flush=True)

# ─── 配置管理 ───────────────────────────────────────────────

def _get_config_dir() -> Path:
    home = Path.home()
    return home / CONFIG_DIR_NAME

def _get_config_path() -> Path:
    return _get_config_dir() / CONFIG_FILE_NAME

def _load_config() -> dict:
    """读取本地配置文件，不存在或解析失败时返回空字典"""
    config_path = _get_config_path()
    if not config_path.is_file():
        return {}
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}

def _save_config(config: dict) -> Path:
    """将配置字典写入本地配置文件"""
    config_dir = _get_config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    config_path = config_dir / CONFIG_FILE_NAME
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    return config_path

def load_persisted_api_key() -> Optional[str]:
    """从本地配置文件读取持久化的 API Key"""
    return _load_config().get('api_key')

def save_api_key_to_config(api_key: str) -> Path:
    """将 API Key 持久化到本地配置文件（合并写入，保留其他配置项）"""
    config = _load_config()
    config['api_key'] = api_key
    config['configured_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    config['note'] = '由 douyin-obsidian skill 配置生成'
    return _save_config(config)

def load_intermediate_config() -> Optional[dict]:
    """从本地配置文件读取中间产物保存偏好"""
    intermediate = _load_config().get('intermediate')
    return intermediate if isinstance(intermediate, dict) else None

def save_intermediate_config(
    keep_video: bool,
    keep_images: bool,
    keep_transcript: bool,
    save_dir: str = "",
) -> Path:
    """将中间产物保存偏好持久化到本地配置文件（合并写入，保留 API Key 等字段）"""
    normalized_dir = (save_dir or "").strip()
    if (keep_video or keep_images or keep_transcript) and not normalized_dir:
        raise ValueError("选择保留至少一项中间产物时，必须指定 --save-dir 保存目录")
    config = _load_config()
    config["intermediate"] = {
        "keep_video": bool(keep_video),
        "keep_images": bool(keep_images),
        "keep_transcript": bool(keep_transcript),
        "save_dir": normalized_dir,
        "configured_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
    return _save_config(config)

# ─── 抖音解析核心 ───────────────────────────────────────────

class DouyinProcessor:
    """抖音内容解析器

    负责从分享链接解析出标准化的视频/图文信息，不涉及下载和音视频处理。
    """

    def parse_share_url(self, share_text: str) -> dict:
        """从分享文本中提取内容信息并识别类型。

        解析策略：优先走轻量移动端分享页（手机端 UA，免开浏览器、约 0.5 秒）；
        失败或关键字段缺失时自动回退至 Playwright 拦截 + __pace_f SSR 解析。
        """
        urls = re.findall(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\(\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', share_text)
        if not urls:
            raise ValueError("未找到有效的分享链接")
        share_url = urls[0]

        # 优先：移动端分享页 _ROUTER_DATA 解析（最快，免启动浏览器）
        try:
            info = self._parse_legacy(share_url)
            if self._is_valid_info(info):
                return info
            print(f"[WARN] 移动端解析结果字段不完整: type={info.get('type')}, id={info.get('video_id')}", flush=True)
        except RuntimeError:
            # 命中 WAF/风控时直接抛出，避免继续连续请求触发更严拦截
            raise
        except Exception as e:
            print(f"[WARN] 移动端解析失败 ({type(e).__name__}: {e})，尝试 Playwright 回退", flush=True)

        # 回退：Playwright 无头浏览器拦截 + __pace_f SSR 解析
        return self._parse_with_playwright(share_url)

    @staticmethod
    def _is_valid_info(info: Optional[dict]) -> bool:
        """校验解析结果是否包含足够的核心字段"""
        if not isinstance(info, dict) or not info.get("video_id"):
            return False
        if info.get("type") == "video":
            return bool(info.get("url"))
        if info.get("type") == "note":
            return bool(info.get("images") or info.get("text_content"))
        return False

    def _parse_with_playwright(self, share_url: str) -> dict:
        """使用 Playwright 打开页面，拦截 API + 从 SSR 数据获取视频/图文信息"""
        detail_response = None
        other_api_responses = []
        pacef_note_info = None

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    '--disable-blink-features=AutomationControlled',
                    '--no-sandbox',
                    '--disable-dev-shm-usage',
                ],
            )
            context = browser.new_context(
                user_agent=HEADERS['User-Agent'],
                viewport={'width': 1280, 'height': 800},
                locale='zh-CN',
            )
            page = context.new_page()
            # 隐藏 webdriver 标志
            page.add_init_script('''
                Object.defineProperty(navigator, "webdriver", { get: () => undefined });
                window.chrome = { runtime: {} };
            ''')

            def on_response(response):
                nonlocal detail_response
                url = response.url
                ct = response.headers.get('content-type', '')
                if DOUYIN_DETAIL_API_PATTERN in url and 'json' in ct:
                    try:
                        detail_response = response.text()
                    except Exception:
                        pass
                elif 'aweme' in url and 'json' in ct:
                    try:
                        data = response.json()
                        other_api_responses.append({'url': url, 'data': data})
                    except Exception:
                        pass

            page.on('response', on_response)

            try:
                page.goto(share_url, wait_until='domcontentloaded', timeout=30000)
                try:
                    page.wait_for_load_state('networkidle', timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(3000)

                # 图文帖子可能不触发 detail API，尝试从 self.__pace_f 提取 SSR 数据
                try:
                    pacef_note_info = page.evaluate('''() => {
                        if (typeof self.__pace_f === 'undefined') return null;
                        for (const item of self.__pace_f) {
                            if (Array.isArray(item) && item[1] && item[1].includes('"awemeId"')) {
                                const str = item[1];
                                const jsonStart = str.indexOf('{"awemeId"');
                                if (jsonStart < 0) continue;
                                let depth = 0, inString = false, escape = false;
                                for (let i = jsonStart; i < str.length; i++) {
                                    const c = str[i];
                                    if (escape) { escape = false; continue; }
                                    if (c === '\\\\') { escape = true; continue; }
                                    if (c === '"') { inString = !inString; continue; }
                                    if (inString) continue;
                                    if (c === '{') depth++;
                                    if (c === '}') {
                                        depth--;
                                        if (depth === 0) {
                                            const data = JSON.parse(str.slice(jsonStart, i + 1));
                                            const detail = data.aweme && data.aweme.detail ? data.aweme.detail : null;
                                            if (!detail) continue;
                                            const images = (detail.images || []).map(img => {
                                                if (typeof img === 'string') return img;
                                                if (img.urlList && img.urlList[0]) return img.urlList[0];
                                                if (img.url) return img.url;
                                                return null;
                                            }).filter(Boolean);
                                            const authorInfo = detail.authorInfo || {};
                                            let statistics = {};
                                            const findStats = (obj) => {
                                                if (!obj || typeof obj !== 'object') return;
                                                if (obj.digg_count != null || obj.collect_count != null) {
                                                    statistics = obj; return;
                                                }
                                                if (Array.isArray(obj)) obj.forEach(findStats);
                                                else Object.values(obj).forEach(findStats);
                                            };
                                            findStats(data);
                                            return {
                                                type: 'note',
                                                video_id: detail.awemeId || data.awemeId || '',
                                                title: (detail.desc || '').replace(/[\\\\/:*?"<>|\\n\\r]+/g, ' ').trim().slice(0, 100),
                                                author: authorInfo.nickname || '未知作者',
                                                create_time: detail.createTime || 0,
                                                desc: detail.desc || '',
                                                images: images,
                                                statistics: statistics,
                                                text_content: detail.desc || '',
                                            };
                                        }
                                    }
                                }
                            }
                        }
                        return null;
                    }''')
                except Exception:
                    pass
            except Exception as e:
                raise ValueError(f"无法访问抖音分享链接: {e}")
            finally:
                browser.close()

        # 优先：从 self.__pace_f 提取的图文数据
        if pacef_note_info:
            return pacef_note_info

        # 第二优先：桌面端 aweme/detail API
        if detail_response:
            try:
                data = json.loads(detail_response)
                if data.get('status_code') == 0 and 'aweme_detail' in data:
                    return self._extract_video_info(data['aweme_detail'], share_url)
            except (json.JSONDecodeError, KeyError):
                pass

        # 回退：移动端 aweme/post API
        for resp in other_api_responses:
            data = resp['data']
            if isinstance(data, dict) and 'aweme_list' in data:
                inner = data.get('data', {})
                if isinstance(inner, dict) and 'aweme_list' in inner and inner['aweme_list']:
                    aweme = inner['aweme_list'][0]
                    return self._extract_video_info(aweme, share_url)

        raise ValueError("无法从抖音页面解析视频信息，可能页面结构已变更")

    def _extract_video_info(self, aweme: dict, share_url: str) -> dict:
        """从 aweme_detail / aweme_list item 中提取标准化视频信息"""
        aweme_id = aweme.get('aweme_id', '')
        desc = aweme.get('desc', '') or f"douyin_{aweme_id}"
        desc = re.sub(r'[\\/:*?"<>|\n\r]+', ' ', desc).strip()[:100]

        video_data = aweme.get('video', {})
        play_addr = video_data.get('play_addr', {})
        url_list = play_addr.get('url_list', [])
        video_url = url_list[0] if url_list else ''

        if not video_url:
            video_url = aweme.get('video', {}).get('download_addr', {}).get('url', '')

        duration = video_data.get('duration', 0)
        if duration > 10000:
            duration = int(duration / 1000)

        author = aweme.get('author', {})
        author_name = author.get('nickname', '未知作者')

        statistics = aweme.get('statistics', {})

        return {
            'url': video_url,
            'title': desc,
            'video_id': aweme_id,
            'type': 'video',
            'duration': duration,
            'author': author_name,
            'create_time': aweme.get('create_time', 0),
            'statistics': {
                'digg_count': statistics.get('digg_count', 0),
                'collect_count': statistics.get('collect_count', 0),
                'share_count': statistics.get('share_count', 0),
                'comment_count': statistics.get('comment_count', 0),
            },
        }

    def _extract_note_info(self, detail_or_pacef: dict, share_url: str) -> dict:
        """从图文帖子数据中提取标准化信息（兼容 detail dict 和 pacef 提取格式）"""
        is_pacef = detail_or_pacef.get('type') == 'note'

        if is_pacef:
            aweme_id = detail_or_pacef.get('video_id', '')
            desc = detail_or_pacef.get('text_content', '') or detail_or_pacef.get('desc', '')
            desc = re.sub(r'[\\/:*?"<>|\n\r]+', ' ', desc).strip()[:200]
            author_name = detail_or_pacef.get('author', '未知作者')
            create_time = detail_or_pacef.get('create_time', 0)
            images = detail_or_pacef.get('images', [])
            statistics = detail_or_pacef.get('statistics', {})
        else:
            aweme_id = detail_or_pacef.get('awemeId', '') or detail_or_pacef.get('aweme_id', '')
            desc = detail_or_pacef.get('desc', '') or f"douyin_note_{aweme_id}"
            desc = re.sub(r'[\\/:*?"<>|\n\r]+', ' ', desc).strip()[:200]

            images = detail_or_pacef.get('images', [])
            image_urls = []
            for img in images:
                if isinstance(img, dict):
                    url_list = img.get('urlList', [])
                    if url_list:
                        image_urls.append(url_list[0])
                    elif img.get('url'):
                        image_urls.append(img['url'])
                elif isinstance(img, str):
                    image_urls.append(img)
            images = image_urls

            author_info = detail_or_pacef.get('authorInfo', {})
            author_name = author_info.get('nickname', '未知作者')

            statistics = detail_or_pacef.get('statistics', {})
            if not isinstance(statistics, dict):
                statistics = {}

            create_time = detail_or_pacef.get('createTime', 0) or detail_or_pacef.get('create_time', 0)

        return {
            'url': None,
            'title': desc,
            'video_id': aweme_id,
            'type': 'note',
            'duration': 0,
            'author': author_name,
            'create_time': create_time,
            'statistics': {
                'digg_count': statistics.get('digg_count', 0),
                'collect_count': statistics.get('collect_count', 0),
                'share_count': statistics.get('share_count', 0),
                'comment_count': statistics.get('comment_count', 0),
            },
            'images': images,
            'text_content': desc,
        }

    def _parse_legacy(self, share_url: str) -> dict:
        """移动端分享页 _ROUTER_DATA 解析（优先复用重定向响应，减少请求次数）"""
        share_response = requests.get(share_url, headers=MOBILE_HEADERS, allow_redirects=True, timeout=15)
        share_response.raise_for_status()
        video_id = share_response.url.split("?")[0].strip("/").split("/")[-1]

        pattern = re.compile(
            r"window\._ROUTER_DATA\s*=\s*(.*?)</script>",
            flags=re.DOTALL,
        )
        html_text = share_response.text
        find_res = pattern.search(html_text)
        if not find_res or not find_res.group(1):
            if '_waf' in html_text and len(html_text) < 10000:
                raise RuntimeError("抖音触发了临时风控/WAF 校验，请稍后重试")

            final_url = share_response.url
            if '/share/note/' in final_url or '/note/' in final_url:
                page_url = f'https://www.iesdouyin.com/share/note/{video_id}/'
            else:
                page_url = f'https://www.iesdouyin.com/share/video/{video_id}/'

            response = requests.get(page_url, headers=MOBILE_HEADERS, timeout=15)
            response.raise_for_status()
            html_text = response.text
            find_res = pattern.search(html_text)
            if not find_res or not find_res.group(1):
                if '_waf' in html_text and len(html_text) < 10000:
                    raise RuntimeError("抖音触发了临时风控/WAF 校验，请稍后重试")
                raise ValueError("从HTML中解析视频信息失败")

        json_data = json.loads(find_res.group(1).strip())
        VIDEO_ID_PAGE_KEY = "video_(id)/page"
        NOTE_ID_PAGE_KEY = "note_(id)/page"

        if VIDEO_ID_PAGE_KEY in json_data.get("loaderData", {}):
            original_video_info = json_data["loaderData"][VIDEO_ID_PAGE_KEY]["videoInfoRes"]
        elif NOTE_ID_PAGE_KEY in json_data.get("loaderData", {}):
            original_video_info = json_data["loaderData"][NOTE_ID_PAGE_KEY]["videoInfoRes"]
        else:
            raise Exception("无法从JSON中解析视频或图集信息")

        data = original_video_info["item_list"][0]
        author_name = (data.get("author") or {}).get("nickname", "未知作者")
        create_time = data.get("create_time", 0)
        statistics = data.get("statistics") or {}
        stats = {
            'digg_count': statistics.get('digg_count', 0),
            'collect_count': statistics.get('collect_count', 0),
            'share_count': statistics.get('share_count', 0),
            'comment_count': statistics.get('comment_count', 0),
        }

        if "images" in data and data["images"]:
            images = data.get("images", [])
            image_urls = [img.get("url_list", [])[0] for img in images if img.get("url_list")]
            raw_desc = data.get("desc", "")
            desc = re.sub(r'[\\/:*?"<>|\n\r]+', ' ', raw_desc).strip()[:200] or f"douyin_note_{video_id}"
            return {
                "url": None,
                "title": desc,
                "video_id": video_id,
                "type": "note",
                "duration": 0,
                "author": author_name,
                "create_time": create_time,
                "statistics": stats,
                "images": image_urls,
                "text_content": raw_desc,
            }
        elif "video" in data and "play_addr" in data.get("video", {}):
            video_data = data["video"]
            video_url = video_data["play_addr"]["url_list"][0].replace("playwm", "play")
            duration = video_data.get("duration", 0)
            if duration > 10000:
                duration = int(duration / 1000)
            raw_desc = data.get("desc", "")
            desc = re.sub(r'[\\/:*?"<>|\n\r]+', ' ', raw_desc).strip()[:100] or f"douyin_{video_id}"
            return {
                "url": video_url,
                "title": desc,
                "video_id": video_id,
                "type": "video",
                "duration": duration,
                "author": author_name,
                "create_time": create_time,
                "statistics": stats,
            }
        else:
            raise Exception("无法识别的帖子类型：既不是视频也不是图文")

# ─── 公共 API ───────────────────────────────────────────────

def get_video_info(share_link: str) -> dict:
    """快速获取帖子信息（自动识别类型）"""
    processor = DouyinProcessor()
    return processor.parse_share_url(share_link)

# ─── 命令行入口 ───────────────────────────────────────────────

def _process_video_link(link: str, output_dir: str, save_video: bool, show_progress: bool, info: Optional[dict] = None) -> dict:
    """延迟导入，避免循环依赖"""
    from douyin_video import process_video
    return process_video(share_link=link, output_dir=output_dir, save_video=save_video, show_progress=show_progress, info=info)


def _process_note_link(link: str, output_dir: str, show_progress: bool, info: Optional[dict] = None) -> dict:
    """延迟导入，避免循环依赖"""
    from douyin_note import process_note
    return process_note(share_link=link, output_dir=output_dir, show_progress=show_progress, info=info)


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="抖音内容统一处理入口（自动识别视频/图文）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 仅查看帖子信息（自动识别类型，无需 API Key）
  python douyin_downloader.py --link "抖音分享链接" --action info

  # 提取内容（自动判断类型，视频需 API Key）
  python douyin_downloader.py --link "抖音分享链接" --action extract --output ./output

  # 安静模式
  python douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --quiet

  # 视频帖子提取文案并同时保存视频
  python douyin_downloader.py --link "抖音分享链接" --action extract --output ./output --save-video

  # 查看当前中间产物保存偏好（不包含 API Key）
  python douyin_downloader.py --show-intermediate

  # 配置中间产物保存偏好（视频/图片/原始文字稿可选，临时音频固定删除）
  python douyin_downloader.py --setup-intermediate --keep-video --keep-images --keep-transcript --save-dir "D:\\DouyinArchive"
        """,
    )
    parser.add_argument("--link", "-l", help="抖音分享链接或包含链接的文本")
    parser.add_argument("--action", "-a", choices=["info", "extract"], default="extract", help="操作类型：info 仅查看信息，extract 提取内容")
    parser.add_argument("--output", "-o", default="./output", help="输出目录")
    parser.add_argument("--save-video", "-v", action="store_true", help="视频帖子提取文案时同时保存视频文件")
    parser.add_argument("--quiet", "-q", action="store_true", help="安静模式，减少输出")
    parser.add_argument("--show-intermediate", action="store_true", help="查看当前中间产物保存偏好（不包含 API Key）")
    parser.add_argument("--setup-intermediate", action="store_true", help="持久化中间产物保存偏好到本地配置")
    parser.add_argument("--keep-video", action="store_true", help="保留原始视频 .mp4（搭配 --setup-intermediate 使用）")
    parser.add_argument("--keep-images", action="store_true", help="保留图文原图（搭配 --setup-intermediate 使用）")
    parser.add_argument("--keep-transcript", action="store_true", help="保留原始文字稿 transcript.md（搭配 --setup-intermediate 使用）")
    parser.add_argument("--save-dir", default="", help="中间产物保存根目录（搭配 --setup-intermediate 使用）")

    args = parser.parse_args()

    if args.show_intermediate:
        cfg = load_intermediate_config()
        if cfg is None:
            print("NOT_CONFIGURED")
        else:
            print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return

    if args.setup_intermediate:
        try:
            config_path = save_intermediate_config(
                keep_video=args.keep_video,
                keep_images=args.keep_images,
                keep_transcript=args.keep_transcript,
                save_dir=args.save_dir,
            )
        except ValueError as e:
            print(f"错误: {e}", file=sys.stderr)
            sys.exit(1)
        print(f"中间产物保存偏好已持久化到: {config_path}")
        print(json.dumps(load_intermediate_config(), ensure_ascii=False, indent=2))
        return

    if not args.link:
        parser.error("--link 是必需的（除非使用 --show-intermediate 或 --setup-intermediate）")

    show_progress = not args.quiet

    # 步骤 1：解析链接，自动识别类型
    stage("1/2", "正在解析抖音分享链接")
    info = get_video_info(args.link)

    content_type = info.get("type", "unknown")
    type_label = {"video": "视频", "note": "图文"}.get(content_type, content_type)

    if show_progress or args.action == "info":
        print(f"\n{'=' * 50}")
        print(f"帖子信息:")
        print(f"{'=' * 50}")
        print(f"类型: {type_label}（{content_type}）")
        print(f"ID: {info['video_id']}")
        print(f"标题: {info.get('title', '')}")

    if content_type == "video":
        if show_progress or args.action == "info":
            print(f"作者: {info.get('author', '未知')}")
            print(f"时长: {info.get('duration', 0)} 秒")
    elif content_type == "note":
        if show_progress or args.action == "info":
            print(f"作者: {info.get('author', '未知')}")
            print(f"图片数量: {len(info.get('images', []))}")
    else:
        print(f"\n❌ 无法识别帖子类型: {content_type}")
        sys.exit(1)

    print(f"{'=' * 50}")

    # info 模式到此结束
    if args.action == "info":
        return

    # 步骤 2：根据类型分发到对应处理管线
    if content_type == "video":
        stage("2/2", "检测到视频帖子，开始提取文案")
        result = _process_video_link(link=args.link, output_dir=args.output, save_video=args.save_video, show_progress=show_progress, info=info)
        if show_progress:
            print(f"\n{'=' * 50}")
            print(f"提取完成!")
            print(f"{'=' * 50}")
            print(f"类型: 视频")
            print(f"ID: {result['info']['video_id']}")
            print(f"文案: {result['text'][:200]}...")
            print(f"字幕来源: {result['subtitle_source']}")
            print(f"保存位置: {result['output_path']}")
            print(f"{'=' * 50}")

    elif content_type == "note":
        stage("2/2", "检测到图文帖子，开始提取正文和图片")
        result = _process_note_link(link=args.link, output_dir=args.output, show_progress=show_progress, info=info)
        if show_progress:
            print(f"\n{'=' * 50}")
            print(f"提取完成!")
            print(f"{'=' * 50}")
            print(f"类型: 图文")
            print(f"ID: {result['info']['video_id']}")
            print(f"图片: {len(result['image_paths'])} 张已下载")
            print(f"正文: {result['text'][:200]}...")
            print(f"保存位置: {result['output_path']}")
            print(f"{'=' * 50}")


if __name__ == "__main__":
    main()
