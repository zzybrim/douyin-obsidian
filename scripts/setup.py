#!/usr/bin/env python3
"""
douyin-obsidian skill 环境检测与按需安装脚本

设计目标：
  1. 先全面检测当前电脑环境，已安装项直接跳过，缺什么补什么
  2. 仅依赖 Python 标准库，全新电脑无第三方包也能直接运行
  3. 跨平台支持 Windows / macOS / Linux，兼容全局 Python、venv 与 uv 环境
  4. 国内镜像失败自动回退，Playwright 浏览器下载实时显示进度

使用方法：
  python scripts/setup.py --check   # 仅检测环境并打印缺项报告，不安装
  python scripts/setup.py           # 先体检，缺什么补什么，完成后复检
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

MIN_PYTHON = (3, 8)
# (pip 包名, import 模块名)
REQUIRED_PACKAGES = [
    ("requests", "requests"),
    ("ffmpeg-python", "ffmpeg"),
    ("playwright", "playwright"),
]
PIP_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"
PLAYWRIGHT_MIRROR_HOST = "https://npmmirror.com/mirrors/playwright"


def _bin_dir() -> Path:
    """当前 Python 环境的可执行文件目录（兼容 venv / uv / 全局 Python）"""
    return Path(sys.prefix) / ("Scripts" if os.name == "nt" else "bin")


def _bin_suffixes() -> tuple:
    return (".exe", "") if os.name == "nt" else ("",)


def _find_bin(name: str) -> Optional[str]:
    """跨平台查找外部命令路径（PATH → Python 同目录 → sys.prefix/Scripts 或 bin）"""
    found = shutil.which(name)
    if found:
        return found

    search_dirs = [Path(sys.executable).parent, _bin_dir()]
    for directory in search_dirs:
        for suffix in _bin_suffixes():
            candidate = directory / f"{name}{suffix}"
            if candidate.is_file():
                return str(candidate)
    return None


def _detect_installer() -> Optional[str]:
    """检测可用的包管理器：优先 pip，其次 uv"""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return "pip"
    except Exception:
        pass

    if shutil.which("uv"):
        return "uv"
    return None


def _has_package(import_name: str) -> bool:
    """检测依赖模块是否已安装（不实际导入重模块，速度更快）"""
    return importlib.util.find_spec(import_name) is not None


def _find_chromium() -> Optional[str]:
    """毫秒级检查 Playwright Chromium 可执行文件是否已存在（不启动浏览器进程）"""
    if not _has_package("playwright"):
        return None
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = Path(p.chromium.executable_path)
            if exe.is_file():
                return str(exe)
    except Exception:
        pass
    return None


def _has_api_key() -> bool:
    """只读检查是否已配置硅基流动 API Key（绝不输出密钥原文）"""
    if os.getenv("API_KEY") or os.getenv("DOUYIN_API_KEY"):
        return True

    config_path = Path.home() / ".douyin-video" / "config.json"
    if not config_path.is_file():
        return False
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        return isinstance(data.get("api_key"), str) and bool(data["api_key"].strip())
    except (OSError, json.JSONDecodeError, AttributeError):
        return False


def inspect_environment() -> dict:
    """执行一次完整的本地环境体检"""
    py_ver = sys.version_info[:3]
    py_ok = py_ver[:2] >= MIN_PYTHON

    installed_pkgs = []
    missing_pkgs = []
    for pip_name, import_name in REQUIRED_PACKAGES:
        if _has_package(import_name):
            installed_pkgs.append(pip_name)
        else:
            missing_pkgs.append(pip_name)

    ffmpeg_path = _find_bin("ffmpeg")
    ffprobe_path = _find_bin("ffprobe")
    chromium_path = _find_chromium()
    installer = _detect_installer()
    has_key = _has_api_key()

    missing_required = []
    if not py_ok:
        missing_required.append(f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+")
    missing_required.extend(missing_pkgs)
    if not ffmpeg_path:
        missing_required.append("FFmpeg")
    if not chromium_path:
        missing_required.append("Playwright Chromium")

    return {
        "python_version": ".".join(map(str, py_ver)),
        "python_exe": sys.executable,
        "python_ok": py_ok,
        "installer": installer,
        "installed_pkgs": installed_pkgs,
        "missing_pkgs": missing_pkgs,
        "ffmpeg_path": ffmpeg_path,
        "ffprobe_path": ffprobe_path,
        "chromium_path": chromium_path,
        "has_api_key": has_key,
        "missing_required": missing_required,
    }


def print_audit_report(env: dict, title: str = "环境体检报告") -> None:
    """打印清晰易读的体检报表"""
    print(f"\n=== {title} ===")
    if env["python_ok"]:
        print(f"[OK] Python {env['python_version']} ({env['python_exe']})")
    else:
        print(
            f"[MISSING] Python 版本过低: {env['python_version']} "
            f"(需要 {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+)"
        )

    if env["installer"]:
        print(f"[OK] 包管理器: {env['installer']}")
    else:
        print("[MISSING] 包管理器: 未找到 pip 或 uv")

    for pip_name, _ in REQUIRED_PACKAGES:
        if pip_name in env["installed_pkgs"]:
            print(f"[OK] Python 依赖: {pip_name}")
        else:
            print(f"[MISSING] Python 依赖: {pip_name}")

    if env["ffmpeg_path"]:
        print(f"[OK] FFmpeg: {env['ffmpeg_path']}")
    else:
        print("[MISSING] FFmpeg: 未检测到")

    if env["ffprobe_path"]:
        print(f"[OK] FFprobe（可选，用于内嵌字幕检测）: {env['ffprobe_path']}")
    else:
        print("[INFO] FFprobe（可选）: 未检测到，视频将直接走语音识别，不影响正常使用")

    if env["chromium_path"]:
        print(f"[OK] Playwright Chromium: {env['chromium_path']}")
    else:
        print("[MISSING] Playwright Chromium: 未安装")

    if env["has_api_key"]:
        print("[OK] 硅基流动 API Key（仅视频语音识别需要）: 已配置")
    else:
        print("[INFO] 硅基流动 API Key（可选）: 暂未配置（图文立即可用，视频首次使用时再配置）")

    count = len(env["missing_required"])
    if count == 0:
        print("\n体检结论：必备项已全部就绪，无需安装。")
    else:
        print(f"\n体检结论：缺失 {count} 个必备项 -> {', '.join(env['missing_required'])}")


def _run_pkg_install(packages: list, installer: str) -> bool:
    """批量安装缺失的 Python 包，先尝试清华镜像，失败回退官方源"""
    if not packages:
        return True

    if installer == "pip":
        base_cmd = [sys.executable, "-m", "pip", "install", *packages]
    elif installer == "uv":
        uv_bin = shutil.which("uv")
        if not uv_bin:
            print("[FAIL] 未找到 uv 可执行文件")
            return False
        base_cmd = [uv_bin, "pip", "install", "--python", sys.executable, *packages]
    else:
        print(f"[FAIL] 不支持的包管理器: {installer}")
        return False

    print(f"\n[RUN] 安装依赖 {', '.join(packages)}（{installer} + 清华镜像）")
    res_mirror = subprocess.run([*base_cmd, "-i", PIP_INDEX_URL])
    if res_mirror.returncode == 0:
        print(f"[OK] 已安装: {', '.join(packages)}")
        return True

    print("[WARN] 清华镜像安装失败，回退官方源重试...")
    res_official = subprocess.run(base_cmd)
    if res_official.returncode == 0:
        print(f"[OK] 已安装: {', '.join(packages)}")
        return True

    print(f"[FAIL] 依赖安装失败: {', '.join(packages)}")
    return False


def _run_pkg_uninstall(package: str, installer: str) -> None:
    """卸载临时搬运包（失败仅提示，不中断主流程）"""
    if installer == "pip":
        cmd = [sys.executable, "-m", "pip", "uninstall", "-y", package]
    elif installer == "uv":
        uv_bin = shutil.which("uv")
        if not uv_bin:
            return
        cmd = [uv_bin, "pip", "uninstall", "--python", sys.executable, package]
    else:
        return

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0:
        print(f"[OK] 已清理临时包: {package}")
    else:
        print(f"[INFO] 清理临时包 {package} 跳过或失败，不影响使用")


def install_ffmpeg_if_needed(env: dict) -> bool:
    """缺失 FFmpeg 时通过 imageio-ffmpeg 跨平台补装（已有则直接跳过）"""
    print("\n=== FFmpeg ===")
    if env["ffmpeg_path"]:
        print(f"[SKIP] 已存在: {env['ffmpeg_path']}")
        return True

    installer = env["installer"]
    if not installer:
        print("[FAIL] 缺少 pip 或 uv，无法自动安装 FFmpeg")
        return False

    if not _run_pkg_install(["imageio-ffmpeg"], installer):
        return False

    try:
        import imageio_ffmpeg

        src_ffmpeg = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as exc:
        print(f"[FAIL] 无法定位 imageio-ffmpeg 自带的二进制文件: {exc}")
        return False

    if not src_ffmpeg.is_file():
        print(f"[FAIL] 未找到 FFmpeg 二进制文件: {src_ffmpeg}")
        return False

    target_dir = _bin_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    target_ffmpeg = target_dir / ffmpeg_name
    shutil.copy2(src_ffmpeg, target_ffmpeg)
    if os.name != "nt":
        target_ffmpeg.chmod(target_ffmpeg.stat().st_mode | 0o755)
    print(f"[OK] FFmpeg 已安装到: {target_ffmpeg}")

    # 顺手检查同目录下是否自带 ffprobe（通常 imageio-ffmpeg 不含 ffprobe，缺失仅提示不报错）
    ffprobe_candidates = sorted(src_ffmpeg.parent.glob("ffprobe*"))
    if ffprobe_candidates:
        ffprobe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        target_ffprobe = target_dir / ffprobe_name
        shutil.copy2(ffprobe_candidates[0], target_ffprobe)
        if os.name != "nt":
            target_ffprobe.chmod(target_ffprobe.stat().st_mode | 0o755)
        print(f"[OK] FFprobe 已安装到: {target_ffprobe}")
    else:
        print("[INFO] imageio-ffmpeg 不含 ffprobe，已跳过（不影响使用，仅跳过内嵌字幕检测）")

    _run_pkg_uninstall("imageio-ffmpeg", installer)
    return True


def install_chromium_if_needed(env: dict) -> bool:
    """缺失 Playwright Chromium 时实时输出进度下载（失败自动切国内镜像重试）"""
    print("\n=== Playwright Chromium ===")
    if env["chromium_path"]:
        print(f"[SKIP] 已存在: {env['chromium_path']}")
        return True

    cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
    print("[RUN] 正在下载 Chromium 浏览器（约 300MB，以下实时显示进度）...")
    res = subprocess.run(cmd)
    if res.returncode == 0:
        print("[OK] Playwright Chromium 安装完成")
        return True

    if os.getenv("PLAYWRIGHT_DOWNLOAD_HOST"):
        print("[FAIL] Playwright Chromium 安装失败")
        return False

    print(f"\n[WARN] 默认源下载失败，切换国内镜像重试 ({PLAYWRIGHT_MIRROR_HOST})...")
    mirror_env = os.environ.copy()
    mirror_env["PLAYWRIGHT_DOWNLOAD_HOST"] = PLAYWRIGHT_MIRROR_HOST
    res_mirror = subprocess.run(cmd, env=mirror_env)
    if res_mirror.returncode == 0:
        print("[OK] Playwright Chromium 安装完成（国内镜像）")
        return True

    print("[FAIL] Playwright Chromium 安装失败，请检查网络或手动执行: playwright install chromium")
    return False


def prompt_api_key_setup() -> None:
    """提示用户按需配置硅基流动 API Key"""
    print("\n=== API Key 配置（仅视频帖子需要）===")
    print("图文帖子现在即可直接使用；如需提取视频语音文案：")
    print("  1. 打开 https://cloud.siliconflow.cn/ 免费注册账号")
    print("  2. 进入「API 密钥」页面，创建以 sk- 开头的密钥")
    print('  3. 将密钥发给 AI Agent，或运行: python scripts/douyin_video.py --setup-key "你的密钥"')


def main() -> None:
    parser = argparse.ArgumentParser(
        description="douyin-obsidian 环境体检与按需自动安装脚本（先检测，缺啥补啥）",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="仅检测当前电脑环境并打印缺项报告，不执行安装",
    )
    args = parser.parse_args()

    print("=" * 56)
    print("douyin-obsidian skill 环境检测与按需安装")
    print("=" * 56)

    env = inspect_environment()
    print_audit_report(env, title="当前环境体检")

    if args.check:
        sys.exit(0 if not env["missing_required"] else 1)

    if not env["python_ok"]:
        print(
            f"\n[ERROR] 需要 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+，"
            f"当前为 {env['python_version']}，请先升级 Python 后重试。"
        )
        sys.exit(1)

    if not env["missing_required"]:
        print("\n" + "=" * 56)
        print("[SUCCESS] 所有必备环境已就绪，无需重复安装！")
        print("=" * 56)
        if not env["has_api_key"]:
            prompt_api_key_setup()
        return

    if (env["missing_pkgs"] or not env["ffmpeg_path"]) and not env["installer"]:
        print("\n[ERROR] 未检测到 pip 或 uv，无法自动安装依赖，请先安装 pip 或 uv 后重试。")
        sys.exit(1)

    # 1. 批量补装缺失的 Python 包
    if env["missing_pkgs"]:
        print("\n=== Python 依赖（按需补装）===")
        if not _run_pkg_install(env["missing_pkgs"], env["installer"]):
            sys.exit(1)
    else:
        print("\n=== Python 依赖 ===")
        print("[SKIP] 3 个必备依赖均已安装")

    # 2. 按需补装 FFmpeg
    if not install_ffmpeg_if_needed(env):
        sys.exit(1)

    # 3. 按需补装 Playwright Chromium
    if not install_chromium_if_needed(env):
        sys.exit(1)

    # 4. 安装后复检
    final_env = inspect_environment()
    print_audit_report(final_env, title="安装后复检")

    if final_env["missing_required"]:
        print("\n[WARN] 仍有必备项未就绪，请根据上方提示排查。")
        sys.exit(1)

    print("\n" + "=" * 56)
    print("[SUCCESS] 环境已全部补齐并验收通过！")
    print("=" * 56)
    if not final_env["has_api_key"]:
        prompt_api_key_setup()


if __name__ == "__main__":
    main()
