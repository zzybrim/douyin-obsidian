#!/usr/bin/env python3
"""
抖音图文帖子提取工具

流程：解析链接 → 提取正文 → 下载图片 → 保存文案
"""

from __future__ import annotations

import os
import sys
import argparse
from pathlib import Path
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# ─── 依赖检查 ───────────────────────────────────────────────

try:
    import requests
    from requests.adapters import HTTPAdapter
    try:
        from urllib3.util.retry import Retry
    except ImportError:  # 旧版 requests 把 urllib3 打包在内部
        from requests.packages.urllib3.util.retry import Retry
except ImportError:
    print("缺少 requests，请运行: pip install requests")
    sys.exit(1)

# ─── 导入公共基础 ───────────────────────────────────────────

from douyin_downloader import DouyinProcessor, HEADERS, get_video_info, stage

# ─── 常量 ───────────────────────────────────────────────────

# 网络超时（秒）：(连接超时, 读取超时)
# 修复：此前图片下载未设 timeout，网络异常时会永久挂起
TIMEOUT_IMAGE = (10, 30)
RETRY_TIMES = 3

# ─── 图片下载 ───────────────────────────────────────────────

def _build_session(retries: int = RETRY_TIMES) -> requests.Session:
    """构造带重试策略的会话（与 douyin_video 保持一致）。"""
    session = requests.Session()
    retry = Retry(
        total=retries,
        connect=retries,
        read=retries,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def download_images(note_info: dict, output_dir: Path, show_progress: bool = True) -> list:
    """下载图文帖子的所有图片（带超时与重试）。

    修复：此前 requests.get 未设 timeout，单张图片卡住会拖死整个流程；
    且失败图片只在过程中逐条打印，结尾没有汇总。
    """
    image_urls = note_info.get("images", [])
    if not image_urls:
        return []

    image_paths = []
    failed = []
    session = _build_session()

    try:
        note_id = note_info.get("video_id", "")
        prefix = f"{note_id}_" if note_id else ""
        for i, img_url in enumerate(image_urls):
            if ".webp" in img_url:
                ext = "webp"
            elif ".png" in img_url:
                ext = "png"
            else:
                ext = "jpg"

            filename = f"{prefix}image_{i + 1:03d}.{ext}"
            filepath = output_dir / filename

            try:
                response = session.get(
                    img_url, headers=HEADERS, stream=True, timeout=TIMEOUT_IMAGE
                )
                response.raise_for_status()
                with open(filepath, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                image_paths.append(filepath)
                if show_progress:
                    print(f"\r图片下载进度: {i + 1}/{len(image_urls)}", end="", flush=True)
            except Exception as e:
                failed.append(i + 1)
                if show_progress:
                    print(f"\n下载图片 {i + 1} 失败: {e}")
    finally:
        session.close()

    if show_progress and image_paths:
        print(f"\n图片下载完成: {len(image_paths)}/{len(image_urls)} 张")
    if failed:
        print(f"⚠️ 失败 {len(failed)} 张（第 {', '.join(map(str, failed))} 张）")

    return image_paths

# ─── 主流程 ─────────────────────────────────────────────────

def process_note(share_link: str, output_dir: str = "./output", show_progress: bool = True,
                 info: dict | None = None) -> dict:
    """图文帖子完整处理流程"""
    processor = DouyinProcessor()

    # 1. 解析链接（统一入口已解析时直接复用，避免重复启动浏览器）
    if info is None:
        stage("1/3", "正在解析抖音分享链接")
        info = processor.parse_share_url(share_link)

    if info.get('type') != 'note':
        raise ValueError(f"链接指向的不是图文帖子（识别为: {info.get('type')}）")

    stage("1/3", f"图文帖子 | {len(info.get('images', []))} 张图片 | 作者 {info.get('author', '未知')}")
    stage("1/3", f"标题: {info.get('title', '')[:80]}")

    # 2. 下载图片
    post_folder = Path(output_dir) / info['video_id']
    post_folder.mkdir(parents=True, exist_ok=True)

    image_paths = []
    if info.get("images"):
        stage("2/3", f"正在下载 {len(info['images'])} 张图片")
        image_paths = download_images(info, output_dir=post_folder, show_progress=show_progress)
    else:
        stage("2/3", "该帖子无图片，跳过下载")

    # 3. 保存 transcript.md
    stage("3/3", "正在保存正文")
    text_content = info.get("text_content", "")
    transcript_path = post_folder / "transcript.md"

    with open(transcript_path, 'w', encoding='utf-8') as f:
        f.write(f"# {info['title']}\n\n")
        f.write(f"| 属性 | 值 |\n")
        f.write(f"|------|----|\n")
        f.write(f"| 类型 | 图文 |\n")
        f.write(f"| ID | `{info['video_id']}` |\n")
        f.write(f"| 提取时间 | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} |\n")
        f.write(f"| 作者 | {info.get('author', '未知')} |\n")
        f.write(f"\n---\n\n")
        f.write(f"## 正文内容\n\n")
        f.write(text_content or "（无正文）")
        f.write(f"\n\n")
        if image_paths:
            f.write(f"## 原始图片\n\n")
            for i, img_path in enumerate(image_paths, 1):
                rel_path = Path(img_path).name
                f.write(f"![图片{i}]({rel_path})\n\n")

    result = {
        "info": info,
        "text": text_content,
        "image_paths": image_paths,
        "output_path": str(post_folder),
    }

    stage("3/3", f"内容已保存到: {transcript_path}")

    return result

# ─── CLI ─────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="抖音图文帖子提取工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 获取图文帖子信息
  python douyin_note.py --link "抖音分享链接" --action info

  # 提取正文和图片
  python douyin_note.py --link "抖音分享链接" --action extract --output ./output

  # 安静模式
  python douyin_note.py --link "抖音分享链接" --action extract --output ./output --quiet
        """
    )
    parser.add_argument("--link", "-l", help="抖音分享链接或包含链接的文本")
    parser.add_argument("--action", "-a", choices=["info", "extract"], default=None)
    parser.add_argument("--output", "-o", default="./output", help="输出目录")
    parser.add_argument("--quiet", "-q", action="store_true", help="安静模式")

    args = parser.parse_args()

    if not args.link:
        parser.error("--link 是必需的")

    try:
        show_progress = not args.quiet

        if args.action == "info":
            info = get_video_info(args.link)
            print("\n" + "=" * 50)
            print("帖子信息:")
            print("=" * 50)
            if info.get("type") == "video":
                print(f"⚠️  识别结果：这是视频帖子（type: video）")
                print(f"    请使用 douyin_video.py 处理视频内容")
                print(f"    或重新运行: python douyin_video.py --link \"{args.link}\" --action info")
            else:
                print(f"类型: 图文")
                print(f"ID: {info['video_id']}")
                print(f"标题: {info['title']}")
                print(f"作者: {info.get('author', '未知')}")
                print(f"图片数量: {len(info.get('images', []))}")
            print("=" * 50)

        elif args.action == "extract":
            result = process_note(
                args.link,
                output_dir=args.output,
                show_progress=show_progress,
            )
            if not args.quiet:
                info = result["info"]
                print("\n" + "=" * 50)
                print("提取完成!")
                print("=" * 50)
                print(f"类型: 图文")
                print(f"ID: {info['video_id']}")
                print(f"图片: {len(result['image_paths'])} 张已下载")
                print(f"正文: {result['text'][:200]}...")
                print(f"保存位置: {result['output_path']}")
                print("=" * 50)

    except Exception as e:
        print(f"\n错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
