#!/usr/bin/env python3
"""
抖音视频帖子提取工具

流程：解析链接 → 检查 API Key → 下载视频 → 检测内嵌字幕 → 无字幕则语音识别 → 保存文案
全流程在单个脚本内完成，不依赖 ocr_subtitles.py。
"""

from __future__ import annotations

import os
import sys
import re
import json
import time
import shutil
import subprocess
import tempfile
import argparse
from pathlib import Path
from datetime import datetime
from typing import Any

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# ─── 依赖检查 ───────────────────────────────────────────────

try:
    import ffmpeg
except ImportError:
    print("缺少 ffmpeg-python，请运行: pip install ffmpeg-python")
    sys.exit(1)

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

from douyin_downloader import (
    DouyinProcessor,
    load_persisted_api_key,
    save_api_key_to_config,
    HEADERS,
    get_video_info,
    stage,
)

# ─── 常量 ───────────────────────────────────────────────────

SILICONFLOW_API_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
SILICONFLOW_MODEL = "FunAudioLLM/SenseVoiceSmall"

# ── 内嵌字幕检测相关常量 ──
TEXT_SUBTITLE_CODECS = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}

# ── 网络超时（秒）：(连接超时, 读取超时) ──
# 修复：此前三处 requests 调用均未设 timeout，网络异常时会永久挂起
TIMEOUT_DOWNLOAD = (10, 60)      # 视频下载：连接 10s，读取 60s
TIMEOUT_TRANSCRIBE = (10, 180)   # 语音识别：长音频转写慢，放宽
RETRY_TIMES = 3                  # 下载失败重试次数（指数退避）
MAX_DOWNLOAD_ATTEMPTS = 4        # 视频下载遇到 403 限流时的最大尝试次数（含重新解析链接）

# ── 音频处理常量 ──
# 语音识别无需高保真：16kHz 单声道 32kbps，体积约为原 q=0(≈320kbps) 的 1/10
AUDIO_SAMPLE_RATE = 16000
AUDIO_CHANNELS = 1
AUDIO_BITRATE = "32k"

# ── 长音频分片阈值 ──
# 硅基流动限制：单文件 ≤ 50MB、时长 ≤ 1 小时。
# 这里取 8 分钟 / 20MB 作为触发阈值，留 2.5 倍以上安全边际。
MAX_CHUNK_SECONDS = 480
MAX_CHUNK_BYTES = 20 * 1024 * 1024

# ─── API Key 管理 ───────────────────────────────────────────

def _get_api_key(api_key: str = "") -> str:
    """获取 API Key（优先级：传入参数 → 环境变量 → 本地配置）"""
    key = api_key or os.getenv('API_KEY') or os.getenv('DOUYIN_API_KEY') or load_persisted_api_key()
    if not key:
        raise ValueError(
            "未设置 API 密钥。请通过以下方式之一配置：\n"
            "  1. 环境变量：setx API_KEY \"你的密钥\"（Windows）\n"
            "  2. 对话中发送 API Key，Claude 会帮你持久化到 ~/.douyin-video/config.json\n"
            "获取密钥：https://cloud.siliconflow.cn/"
        )
    return key

# ─── 内嵌字幕检测（原 ocr_subtitles.py，内联至此） ───────────

def _run(command: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    """执行外部命令并返回结果"""
    return subprocess.run(command, text=True, encoding="utf-8", errors="replace", capture_output=True, check=check)


def _resolve_bin(name: str) -> str:
    """解析 ffmpeg / ffprobe 二进制路径。

    五级查找：
      1. PATH（shutil.which）
      2. 当前 Python 环境目录（sys.executable 同目录及 sys.prefix/Scripts 或 bin）
      3. Windows WinGet 安装目录（安装 Gyan.FFmpeg 后无需重启终端）
      4. ffmpeg-python 记录的默认路径
      5. 与另一个二进制同级的目录（二者通常一起安装）
    """
    suffixes = (".exe", "") if os.name == "nt" else ("",)

    # 1. PATH
    found = shutil.which(name)
    if found:
        return found

    # 2. 当前 Python 环境目录（兼容未加入系统 PATH 的 venv / uv / 全局环境）
    env_bin_dir = Path(sys.prefix) / ("Scripts" if os.name == "nt" else "bin")
    for directory in (Path(sys.executable).parent, env_bin_dir):
        for suffix in suffixes:
            candidate = directory / f"{name}{suffix}"
            if candidate.is_file():
                return str(candidate)

    # 3. Windows WinGet 安装目录
    if os.name == "nt":
        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            winget_root = Path(local_app_data) / "Microsoft" / "WinGet"
            link_candidate = winget_root / "Links" / f"{name}.exe"
            if link_candidate.is_file():
                return str(link_candidate)
            packages_dir = winget_root / "Packages"
            if packages_dir.is_dir():
                for pattern in (f"Gyan.FFmpeg*/*/bin/{name}.exe", f"Gyan.FFmpeg*/**/bin/{name}.exe"):
                    for match in sorted(packages_dir.glob(pattern)):
                        if match.is_file():
                            return str(match)

    # 4. ffmpeg-python 记录的默认路径
    try:
        from ffmpeg._run import DEFAULT_FFMPEG_PATH, DEFAULT_FFPROBE_PATH
        candidate = DEFAULT_FFPROBE_PATH if name == "ffprobe" else DEFAULT_FFMPEG_PATH
        if candidate and Path(candidate).is_file():
            return str(candidate)
    except Exception:
        pass

    # 5. 与另一个二进制同级目录
    sibling = "ffmpeg" if name == "ffprobe" else "ffprobe"
    sibling_path = shutil.which(sibling)
    if sibling_path:
        for suffix in suffixes:
            candidate = Path(sibling_path).parent / f"{name}{suffix}"
            if candidate.is_file():
                return str(candidate)

    # 兜底：返回裸名，交由调用方报错
    return name


def _parse_srt_time(value: str) -> float:
    """解析 SRT 时间戳为秒数"""
    match = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", value.strip())
    if not match:
        raise ValueError(f"Invalid SRT timestamp: {value}")
    hours, minutes, seconds, fraction = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(fraction) / (10 ** len(fraction))


def _clean_subtitle_text(text: str) -> str:
    """清理字幕文本中的 HTML 标签和格式标记"""
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\{\\[^}]+}", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_srt(path: Path) -> list[dict[str, Any]]:
    """解析 SRT 字幕文件，返回分段列表"""
    content = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    segments: list[dict[str, Any]] = []
    timestamp = re.compile(r"(\d{1,3}:\d{2}:\d{2}[,.]\d+)\s*-->\s*(\d{1,3}:\d{2}:\d{2}[,.]\d+)")
    for block in re.split(r"\n\s*\n", content):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        time_index = next((i for i, line in enumerate(lines) if timestamp.search(line)), None)
        if time_index is None:
            continue
        match = timestamp.search(lines[time_index])
        if not match:
            continue
        text = _clean_subtitle_text(" ".join(lines[time_index + 1:]))
        if text:
            segments.append({
                "start": _parse_srt_time(match.group(1)),
                "end": _parse_srt_time(match.group(2)),
                "text": text,
            })
    return segments


def _probe_media(video: Path, ffprobe: str, show_progress: bool = True) -> dict[str, Any]:
    """用 ffprobe 扫描视频流，返回时长和字幕轨道信息"""
    if shutil.which(ffprobe) or Path(ffprobe).is_file():
        result = _run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)])
        data = json.loads(result.stdout)
        duration = float(data.get("format", {}).get("duration") or 0)
        video_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        subtitle_streams = [s for s in data.get("streams", []) if s.get("codec_type") == "subtitle"]
        if show_progress:
            print(f"  扫描完成：视频时长 {duration:.1f}s，发现 {len(subtitle_streams)} 个字幕流")
            for i, s in enumerate(subtitle_streams):
                codec = s.get("codec_name", "unknown")
                lang = s.get("tags", {}).get("language", "und")
                print(f"    字幕流 #{i}: codec={codec}, language={lang}")
        return {
            "duration": duration,
            "width": int(video_stream.get("width") or 0),
            "height": int(video_stream.get("height") or 0),
            "subtitle_streams": subtitle_streams,
        }
    # ffprobe 不可用时尝试 OpenCV 回退；未装 cv2 则优雅跳过内嵌字幕检测
    try:
        import cv2  # type: ignore
    except ImportError:
        if show_progress:
            print("  未检测到 ffprobe，跳过内嵌字幕检测，将直接走语音识别")
        return {
            "duration": 0.0,
            "width": 0,
            "height": 0,
            "subtitle_streams": [],
        }
    cap = cv2.VideoCapture(str(video))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    fps = cap.get(cv2.CAP_PROP_FPS) or 0
    duration = frame_count / fps if fps > 0 else 0.0
    cap.release()
    return {
        "duration": duration,
        "width": width,
        "height": height,
        "subtitle_streams": [],
    }


def _choose_subtitle_stream(streams: list[dict[str, Any]], preferred: list[str]) -> list[dict[str, Any]]:
    """按语言偏好和编解码器类型对字幕流排序"""
    def rank(stream: dict[str, Any]) -> tuple[int, int]:
        language = str(stream.get("tags", {}).get("language", "")).casefold()
        codec = str(stream.get("codec_name", "")).casefold()
        language_rank = next((i for i, item in enumerate(preferred) if item == language), len(preferred))
        codec_rank = 0 if codec in TEXT_SUBTITLE_CODECS else 1
        return language_rank, codec_rank
    return sorted(streams, key=rank)


def _extract_embedded_subtitles(
    video: Path,
    streams: list[dict[str, Any]],
    preferred: list[str],
    ffmpeg_bin: str,
    temp_dir: Path,
    show_progress: bool = True,
) -> tuple[list[dict[str, Any]], str] | None:
    """遍历字幕流，提取第一个可用的内嵌文本字幕"""
    ranked = _choose_subtitle_stream(streams, preferred)
    if show_progress:
        print(f"  尝试从 {len(ranked)} 个字幕流中提取文本字幕...")
    for stream in ranked:
        codec = str(stream.get("codec_name", "unknown"))
        if codec.casefold() not in TEXT_SUBTITLE_CODECS:
            if show_progress:
                print(f"    跳过 stream #{stream['index']}: codec={codec}（非文本字幕）")
            continue
        index = int(stream["index"])
        language = str(stream.get("tags", {}).get("language", "und"))
        extracted = temp_dir / f"embedded-{index}.srt"
        command = [ffmpeg_bin, "-y", "-v", "error", "-i", str(video), "-map", f"0:{index}", "-c:s", "srt", str(extracted)]
        result = _run(command, check=False)
        if result.returncode == 0 and extracted.exists():
            segments = _parse_srt(extracted)
            if segments:
                if show_progress:
                    print(f"  ✅ 成功提取内嵌字幕：stream #{index}, language={language}, codec={codec}, 共 {len(segments)} 段")
                return segments, f"embedded:{language}:{codec}:stream-{index}"
            else:
                if show_progress:
                    print(f"    字幕流 #{index} 提取成功但无有效文本内容，跳过")
        else:
            if show_progress:
                print(f"    字幕流 #{index} 提取失败（ffmpeg 返回错误）")
    return None


def extract_subtitle_from_video(video_path: str | Path, show_progress: bool = True) -> tuple[str, str]:
    """检测视频内嵌字幕轨道。

    返回 (text, source)：
      - text: 提取到的内嵌字幕纯文本
      - source: "embedded" 或 "none"

    不做 OCR，不做硬字幕识别。无内嵌字幕时由调用方走语音识别。
    """
    video = Path(video_path)
    if not video.exists():
        raise FileNotFoundError(f"视频文件不存在: {video}")

    # 统一路径解析（此前 ffprobe 自动定位、ffmpeg 硬编码裸名，两处行为不一致）
    resolved_ffprobe = _resolve_bin("ffprobe")
    resolved_ffmpeg = _resolve_bin("ffmpeg")

    media = _probe_media(video, resolved_ffprobe, show_progress=show_progress)
    preferred = ["zh", "zho", "chi", "chs", "und"]

    with tempfile.TemporaryDirectory(prefix="video-subtitle-") as temp:
        temp_dir = Path(temp)
        embedded = _extract_embedded_subtitles(
            video, media["subtitle_streams"], preferred, resolved_ffmpeg, temp_dir, show_progress=show_progress
        )
        if embedded:
            segments, _method = embedded
            text = "\n".join(segment["text"] for segment in segments).strip()
            return text, "embedded"

    # 没有内嵌字幕
    if show_progress:
        print("  ❌ 未检测到可用内嵌字幕，将走语音识别流程")
    return "", "none"

# ─── 视频处理 ───────────────────────────────────────────────

def _build_session(retries: int = RETRY_TIMES) -> requests.Session:
    """构造带重试策略的会话。

    针对连接失败与 5xx / 429 做指数退避重试（1s → 2s → 4s），
    抖音 CDN 偶发断流、硅基流动偶发 503 时无需人工重跑。

    注意：allowed_methods 必须显式包含 POST。urllib3 默认将 POST 视为
    非幂等而排除在重试之外，此前只写 GET 导致语音识别（POST）遇到 503
    时一次都不重试、直接抛异常。ASR 转录是幂等操作，503/502/504 表示
    服务端未处理，重试安全。
    """
    session = requests.Session()
    retry = Retry(
        total=retries,
        connect=retries,
        read=retries,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "POST"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def download_video(video_info: dict, output_dir: Path, show_progress: bool = True) -> Path:
    """下载视频到指定目录（带超时与重试）。

    修复：此前 requests.get 既无 timeout 也无重试，网络异常时永久挂起，
    表现为 skill 卡住不返回，用户只能杀进程。
    同时移除未使用的 processor 参数（原 --action download 分支会因此
    多创建一个 DouyinProcessor，等于同一链接启两次无头浏览器）。
    """
    if not video_info.get('url'):
        raise ValueError("没有可用的视频下载地址")

    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{video_info['video_id']}.mp4"
    filepath = output_dir / filename

    if show_progress:
        print(f"正在下载视频: {video_info['title']}")

    session = _build_session()
    try:
        response = session.get(
            video_info['url'], headers=HEADERS, stream=True, timeout=TIMEOUT_DOWNLOAD
        )
        response.raise_for_status()

        total_size = int(response.headers.get('content-length', 0))
        downloaded = 0
        with open(filepath, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
                    if show_progress and total_size > 0:
                        progress = downloaded / total_size * 100
                        print(f"\r下载进度: {progress:.1f}%", end="", flush=True)
    finally:
        session.close()

    if show_progress:
        print(f"\n视频下载完成: {filepath}")
    return filepath


def extract_audio(video_path: Path, show_progress: bool = True) -> Path:
    """从视频中提取音频，降采样到语音识别适用的规格。

    语音识别不需要高保真：16kHz 单声道 32kbps 已足够，
    体积约为原先 q=0（≈320kbps VBR）的 1/10，大幅缩短上传耗时，
    同时也让 20 分钟以内的视频无需切分即可满足 50MB 限制。
    """
    audio_path = video_path.with_suffix('.mp3')
    try:
        (
            ffmpeg
            .input(str(video_path))
            .output(
                str(audio_path),
                acodec='libmp3lame',
                ar=AUDIO_SAMPLE_RATE,
                ac=AUDIO_CHANNELS,
                **{'b:a': AUDIO_BITRATE},
            )
            .run(cmd=_resolve_bin("ffmpeg"), capture_stdout=True, capture_stderr=True, overwrite_output=True)
        )
        if show_progress:
            size_mb = audio_path.stat().st_size / 1024 / 1024
            print(f"音频提取完成: {audio_path.name}（{size_mb:.1f} MB）")
        return audio_path
    except Exception as e:
        raise Exception(f"提取音频时出错: {str(e)}")


def probe_audio_duration(audio_path: Path) -> float:
    """探测音频时长（秒）。失败时返回 0，交由调用方按「不超限」处理。"""
    ffprobe_bin = _resolve_bin("ffprobe")
    try:
        result = _run([
            ffprobe_bin, "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ], check=False)
        return float((result.stdout or "").strip() or 0)
    except Exception:
        return 0.0


def split_audio(audio_path: Path, chunk_seconds: int = MAX_CHUNK_SECONDS,
                show_progress: bool = True) -> list[Path]:
    """将长音频切分为多个片段（ffmpeg segment，直接拷贝不重编码）。"""
    chunk_dir = audio_path.parent / f"{audio_path.stem}_chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(chunk_dir / "chunk_%03d.mp3")

    (
        ffmpeg
        .input(str(audio_path))
        .output(
            pattern,
            f='segment',
            segment_time=chunk_seconds,
            acodec='copy',
            reset_timestamps=1,
        )
        .run(cmd=_resolve_bin("ffmpeg"), capture_stdout=True, capture_stderr=True, overwrite_output=True)
    )

    chunks = sorted(chunk_dir.glob("chunk_*.mp3"))
    if show_progress:
        print(f"音频已切分为 {len(chunks)} 个片段（每段 ≤ {chunk_seconds} 秒）")
    return chunks


def transcribe_long_audio(audio_path: Path, api_key: str, show_progress: bool = True) -> str:
    """转写音频；超过单次限制时自动切分、逐段转写、按序合并。

    硅基流动限制：单文件 ≤ 50MB、时长 ≤ 1 小时。原实现既无大小检查
    也无分片逻辑，20 分钟以上的视频必然触发 413 失败。
    """
    duration = probe_audio_duration(audio_path)
    size = audio_path.stat().st_size

    if duration <= MAX_CHUNK_SECONDS and size <= MAX_CHUNK_BYTES:
        return transcribe_audio(audio_path, api_key, show_progress=show_progress)

    if show_progress:
        print(
            f"音频 {duration / 60:.1f} 分钟 / {size / 1024 / 1024:.1f} MB，"
            f"超出单次限制，切分后逐段转写"
        )

    chunks = split_audio(audio_path, show_progress=show_progress)
    if not chunks:
        raise Exception("音频切分失败，未生成任何片段")

    texts = []
    chunk_dir = chunks[0].parent
    try:
        for i, chunk in enumerate(chunks, 1):
            if show_progress:
                print(f"  转写片段 {i}/{len(chunks)}（{chunk.stat().st_size / 1024 / 1024:.1f} MB）")
            texts.append(transcribe_audio(chunk, api_key, show_progress=show_progress))
    finally:
        # 片段是中间产物，转写完成后清理
        if chunk_dir.exists():
            shutil.rmtree(chunk_dir, ignore_errors=True)

    merged = "\n".join(t for t in texts if t).strip()
    if show_progress:
        print(f"分片转写完成，合并后共 {len(merged)} 字符")
    return merged


def transcribe_audio(audio_path: Path, api_key: str, show_progress: bool = True) -> str:
    """从音频文件中提取文字（硅基流动 SenseVoiceSmall）"""
    audio_size = audio_path.stat().st_size
    if show_progress:
        print(f"正在识别语音（音频大小: {audio_size / 1024 / 1024:.1f} MB）...")

    files = {
        'file': (audio_path.name, open(audio_path, 'rb'), 'audio/mpeg'),
        'model': (None, SILICONFLOW_MODEL)
    }
    headers = {"Authorization": f"Bearer {api_key}"}

    try:
        # 必须走 _build_session()：裸 requests.post 不带重试，
        # 硅基流动偶发 503 时会一次失败就中断。
        session = _build_session()
        response = session.post(
            SILICONFLOW_API_URL, files=files, headers=headers, timeout=TIMEOUT_TRANSCRIBE
        )
        response.raise_for_status()
        result = response.json()
        text = result.get('text', '')
        if show_progress:
            print(f"语音识别完成，共 {len(text)} 字符")
        return text
    except Exception as e:
        raise Exception(f"语音识别出错: {str(e)}")
    finally:
        files['file'][1].close()


def cleanup_files(*file_paths: Path):
    """清理指定的临时文件"""
    for fp in file_paths:
        if fp.exists():
            fp.unlink()

# ─── 主流程 ─────────────────────────────────────────────────

def process_video(share_link: str, api_key: str = "", output_dir: str = "./output",
                  save_video: bool = False, show_progress: bool = True, info: dict | None = None) -> dict:
    """视频帖子完整处理流程"""
    processor = DouyinProcessor()

    # 1. 解析链接（统一入口已解析时直接复用，避免重复启动浏览器）
    if info is None:
        stage("1/5", "正在解析抖音分享链接")
        info = processor.parse_share_url(share_link)

    if info.get('type') != 'video':
        raise ValueError(f"链接指向的不是视频帖子（识别为: {info.get('type')}）")

    stage("1/5", f"视频帖子 | 时长 {info.get('duration', 0)} 秒 | 作者 {info.get('author', '未知')}")
    stage("1/5", f"标题: {info.get('title', '')[:80]}")

    # 2. 准备 API Key
    key = _get_api_key(api_key)

    # 3. 下载视频（遇到 CDN 403 限流时冷却后重新解析签名链接重试）
    stage("2/5", "正在下载视频")
    video_path = None
    for attempt in range(1, MAX_DOWNLOAD_ATTEMPTS + 1):
        try:
            video_path = download_video(info, Path(output_dir), show_progress=show_progress)
            break
        except requests.HTTPError as e:
            status_code = e.response.status_code if e.response is not None else None
            if status_code != 403 or attempt >= MAX_DOWNLOAD_ATTEMPTS:
                raise
            wait_sec = 20 * attempt
            stage("2/5", f"视频下载遇到 403 限流，{wait_sec} 秒后重新解析链接重试（{attempt}/{MAX_DOWNLOAD_ATTEMPTS - 1}）")
            time.sleep(wait_sec)
            info = processor.parse_share_url(share_link)

    # 4. 检测内嵌字幕（显式步骤，不可跳过）
    stage("3/5", "检测内嵌字幕")
    subtitle_text, subtitle_source = extract_subtitle_from_video(video_path, show_progress=show_progress)

    audio_path = None
    if subtitle_source == "embedded":
        text_content = subtitle_text
        stage("4/5", "命中内嵌字幕，跳过语音识别")
    else:
        # 5. 无字幕 → 提取音频 → 语音识别
        stage("4/5", "未检测到内嵌字幕，开始提取音频")
        audio_path = extract_audio(video_path, show_progress=show_progress)
        text_content = transcribe_long_audio(audio_path, key, show_progress=show_progress)
        subtitle_source = "api"

    # 6. 保存 transcript.md
    stage("5/5", "正在保存文案")
    post_folder = Path(output_dir) / info['video_id']
    post_folder.mkdir(parents=True, exist_ok=True)
    transcript_path = post_folder / "transcript.md"

    with open(transcript_path, 'w', encoding='utf-8') as f:
        f.write(f"# {info['title']}\n\n")
        f.write(f"| 属性 | 值 |\n")
        f.write(f"|------|----|\n")
        f.write(f"| 类型 | 视频 |\n")
        f.write(f"| ID | `{info['video_id']}` |\n")
        f.write(f"| 提取时间 | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} |\n")
        f.write(f"| 作者 | {info.get('author', '未知')} |\n")
        f.write(f"| 时长 | {info.get('duration', 0)} 秒 |\n")
        source_label = {"embedded": "内嵌字幕", "api": "硅基流动API"}.get(subtitle_source, subtitle_source)
        f.write(f"| 字幕来源 | {source_label} |\n")
        if info.get('url'):
            f.write(f"| 下载链接 | [点击下载]({info['url']}) |\n")
        f.write(f"\n---\n\n")
        f.write(f"## 文案内容\n\n")
        f.write(text_content or "（无文案）")

    result = {
        "info": info,
        "text": text_content,
        "subtitle_source": subtitle_source,
        "output_path": str(post_folder),
    }

    stage("5/5", f"内容已保存到: {transcript_path}")

    # 7. 清理临时文件
    stage("5/5", "清理临时文件")
    if not save_video:
        cleanup_files(video_path)
    if audio_path:
        cleanup_files(audio_path)

    return result

# ─── CLI ─────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="抖音视频帖子提取工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 获取视频信息
  python douyin_video.py --link "抖音分享链接" --action info

  # 下载视频
  python douyin_video.py --link "抖音分享链接" --action download --output ./videos

  # 提取文案
  python douyin_video.py --link "抖音分享链接" --action extract --output ./output

  # 提取文案并保存视频
  python douyin_video.py --link "抖音分享链接" --action extract --output ./output --save-video

  # 持久化 API Key
  python douyin_video.py --setup-key "你的硅基流动密钥"
        """
    )
    parser.add_argument("--link", "-l", help="抖音分享链接或包含链接的文本")
    parser.add_argument("--action", "-a", choices=["info", "download", "extract"], default=None)
    parser.add_argument("--output", "-o", default="./output", help="输出目录")
    parser.add_argument("--api-key", "-k", help="硅基流动 API 密钥")
    parser.add_argument("--setup-key", "-K", help="将 API 密钥持久化到本地配置")
    parser.add_argument("--save-video", "-v", action="store_true", help="提取文案时同时保存视频")
    parser.add_argument("--quiet", "-q", action="store_true", help="安静模式")

    args = parser.parse_args()

    if not args.setup_key and not args.link:
        parser.error("--link 是必需的（除非使用 --setup-key）")

    try:
        if args.setup_key:
            config_path = save_api_key_to_config(args.setup_key)
            print(f"API Key 已持久化到: {config_path}")
            sys.exit(0)

        show_progress = not args.quiet

        if args.action == "info":
            info = get_video_info(args.link)
            print("\n" + "=" * 50)
            print("帖子信息:")
            print("=" * 50)
            if info.get("type") == "note":
                print(f"⚠️  识别结果：这是图文帖子（type: note）")
                print(f"    请使用 douyin_note.py 处理图文内容")
                print(f"    或重新运行: python douyin_note.py --link \"{args.link}\" --action info")
            else:
                print(f"类型: 视频")
                print(f"ID: {info['video_id']}")
                print(f"标题: {info['title']}")
                print(f"作者: {info.get('author', '未知')}")
                print(f"时长: {info.get('duration', 0)} 秒")
                print(f"下载链接: {info['url']}")
            print("=" * 50)

        elif args.action == "download":
            # 复用同一个 processor：原实现在此 new 了两个 DouyinProcessor，
            # 导致同一链接启动两次无头浏览器（每次 3-5 秒）
            processor = DouyinProcessor()
            info = processor.parse_share_url(args.link)
            video_path = download_video(info, Path(args.output), show_progress=show_progress)
            if not args.quiet:
                print(f"\n视频已保存到: {video_path}")

        elif args.action == "extract":
            result = process_video(
                args.link,
                api_key=args.api_key,
                output_dir=args.output,
                save_video=args.save_video,
                show_progress=show_progress,
            )
            if not args.quiet:
                info = result["info"]
                print("\n" + "=" * 50)
                print("提取完成!")
                print("=" * 50)
                print(f"类型: 视频")
                print(f"ID: {info['video_id']}")
                print(f"文案: {result['text'][:200]}...")
                subtitle_label = {"embedded": "内嵌字幕", "api": "硅基流动API语音识别"}.get(result['subtitle_source'], result['subtitle_source'])
                print(f"字幕来源: {subtitle_label}")
                print(f"保存位置: {result['output_path']}")
                print("=" * 50)

    except Exception as e:
        print(f"\n错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
