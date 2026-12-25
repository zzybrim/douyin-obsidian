#!/usr/bin/env python3
"""
douyin-obsidian skill 环境自动安装脚本

一键完成：
  1. 检查 Python 版本
  2. 安装 pip 依赖（requests, ffmpeg-python, playwright）
  3. 安装 FFmpeg 二进制
  4. 安装 Playwright Chromium 浏览器
  5. 验证安装结果
  6. 提示配置 API Key

使用方法：
  python setup.py
"""

import sys
import subprocess
import os
from pathlib import Path

MIN_PYTHON = (3, 8)
PIP_PACKAGES = ["requests", "ffmpeg-python", "playwright"]
PIP_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"
PYTHON_DIR = Path(sys.executable).parent
# 一键安装脚本仅支持 Windows，使用 sys.prefix 兼容全局 Python、venv 与 uv 虚拟环境
FFMPEG_TARGET = Path(sys.prefix) / "Scripts" / "ffmpeg.exe"


def _site_packages_dir() -> Path:
    """获取 site-packages 路径，兼容 venv 和全局安装"""
    import sysconfig
    return Path(sysconfig.get_path("purelib"))


def _pip_install(package: str) -> bool:
    """安装单个 pip 包，先尝试清华镜像，失败回退官方源"""
    # 先试清华镜像
    cmd_mirror = f'"{sys.executable}" -m pip install {package} -i {PIP_INDEX_URL} --quiet'
    print(f"\n[RUN] 安装 {package}（清华镜像）")
    result = subprocess.run(cmd_mirror, shell=True, capture_output=True, text=True)
    if result.returncode == 0:
        print(f"[OK] {package}")
        return True

    # 回退官方源
    print(f"[WARN] 清华镜像安装失败，回退官方源: {result.stderr.strip()[:200]}")
    cmd_official = f'"{sys.executable}" -m pip install {package} --quiet'
    print(f"[RUN] 安装 {package}（官方源）")
    result = subprocess.run(cmd_official, shell=True, capture_output=True, text=True)
    if result.returncode == 0:
        print(f"[OK] {package}")
        return True

    print(f"[FAIL] {package} 安装失败: {result.stderr.strip()[:300]}")
    return False


def _critical_check(passed: bool, message: str):
    """关键步骤检查，失败则中断"""
    if not passed:
        print(f"\n[ERROR] {message}")
        sys.exit(1)


def check_python_version():
    """检查 Python 版本"""
    version = sys.version_info[:2]
    if version < MIN_PYTHON:
        print(f"[ERROR] 需要 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+，当前版本: {sys.version}")
        sys.exit(1)
    print(f"[OK] Python {sys.version.split()[0]}")


def run_command(cmd, description=""):
    """执行命令并返回是否成功"""
    print(f"\n[RUN] {description or cmd}")
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[WARN] 命令返回非零状态: {result.stderr.strip()[:200]}")
        return False
    print("[OK]")
    return True


def install_pip_packages():
    """安装 pip 依赖，全部成功才继续"""
    print("\n=== 安装 Python 依赖 ===")
    for pkg in PIP_PACKAGES:
        ok = _pip_install(pkg)
        _critical_check(ok, f"依赖 {pkg} 安装失败，请手动运行: pip install {pkg}")


def install_ffmpeg():
    """安装 FFmpeg/FFprobe 二进制"""
    print("\n=== 安装 FFmpeg ===")

    if FFMPEG_TARGET.exists():
        print(f"[SKIP] FFmpeg 已存在: {FFMPEG_TARGET}")
        return True

    # 通过 imageio-ffmpeg 获取 Gyan build 的 FFmpeg 二进制
    ok = _pip_install("imageio-ffmpeg")
    _critical_check(ok, "imageio-ffmpeg 安装失败，无法获取 FFmpeg 二进制")

    # 查找 site-packages 中的 ffmpeg/ffprobe 二进制
    site_packages = _site_packages_dir()
    ffmpeg_binaries = sorted(site_packages.glob("imageio_ffmpeg/binaries/ffmpeg*.exe"))
    ffprobe_binaries = sorted(site_packages.glob("imageio_ffmpeg/binaries/ffprobe*.exe"))

    _critical_check(bool(ffmpeg_binaries), "未找到 FFmpeg 二进制文件")

    # 拷贝 ffmpeg.exe
    source = ffmpeg_binaries[0]
    print(f"[INFO] 找到 FFmpeg: {source.name} ({source.stat().st_size / 1024 / 1024:.1f} MB)")
    FFMPEG_TARGET.parent.mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copy2(source, FFMPEG_TARGET)
    print(f"[OK] FFmpeg 已安装到: {FFMPEG_TARGET}")

    # 拷贝 ffprobe.exe（字幕检测依赖）
    if ffprobe_binaries:
        ffprobe_target = FFMPEG_TARGET.parent / "ffprobe.exe"
        shutil.copy2(ffprobe_binaries[0], ffprobe_target)
        print(f"[OK] FFprobe 已安装到: {ffprobe_target}")
    else:
        print("[WARN] 未找到 ffprobe 二进制，字幕检测将不可用")

    # 卸载搬运工包
    run_command(
        f'"{sys.executable}" -m pip uninstall -y imageio-ffmpeg --quiet',
        "卸载 imageio-ffmpeg（二进制已独立）"
    )

    return True


def install_playwright_browsers():
    """安装 Playwright 浏览器"""
    print("\n=== 安装 Playwright 浏览器 ===")

    # 检查是否已安装
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            # 尝试启动浏览器检查是否已安装
            try:
                browser = p.chromium.launch(headless=True)
                browser.close()
                print("[SKIP] Chromium 已安装")
                return True
            except Exception:
                pass
    except ImportError:
        print("[FAIL] playwright 未安装")
        return False

    # 安装 Chromium
    result = run_command(
        f'"{sys.executable}" -m playwright install chromium',
        "安装 Playwright Chromium 浏览器"
    )
    return result


def verify_installation():
    """验证所有依赖已正确安装"""
    print("\n=== 验证安装 ===")

    all_ok = True

    # 检查 pip 包
    for pkg in PIP_PACKAGES:
        try:
            if pkg == "ffmpeg-python":
                __import__("ffmpeg")
            elif pkg == "playwright":
                from playwright.sync_api import sync_playwright
            else:
                __import__(pkg)
            print(f"[OK] {pkg}")
        except ImportError:
            print(f"[FAIL] {pkg} 未安装")
            all_ok = False

    # 检查 FFmpeg/FFprobe 二进制
    ffprobe_target = FFMPEG_TARGET.parent / "ffprobe.exe"
    if FFMPEG_TARGET.exists():
        print(f"[OK] FFmpeg 二进制: {FFMPEG_TARGET.name}")
    else:
        print(f"[FAIL] FFmpeg 二进制不存在: {FFMPEG_TARGET}")
        all_ok = False
    if ffprobe_target.exists():
        print(f"[OK] FFprobe 二进制: {ffprobe_target.name}")
    else:
        print(f"[FAIL] FFprobe 二进制不存在: {ffprobe_target}")
        all_ok = False

    # 检查 Playwright 浏览器
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            browser.close()
        print("[OK] Playwright Chromium 可用")
    except Exception as e:
        print(f"[FAIL] Playwright Chromium 不可用: {e}")
        all_ok = False

    return all_ok


def prompt_api_key_setup():
    """提示用户配置 API Key"""
    print("\n=== API Key 配置 ===")
    print("语音识别需要硅基流动 API Key（免费）：")
    print("  1. 打开 https://cloud.siliconflow.cn/")
    print("  2. 注册账号（支持手机号/微信）")
    print("  3. 进入「API 密钥」页面，创建新密钥")
    print("  4. 将密钥粘贴给 Claude，或手动运行：")
    print(f'     python douyin_video.py --setup-key "你的密钥"')
    print()


def main():
    print("=" * 50)
    print("douyin-obsidian skill 环境安装")
    print("=" * 50)

    check_python_version()
    install_pip_packages()
    install_ffmpeg()
    install_playwright_browsers()

    if verify_installation():
        print("\n" + "=" * 50)
        print("[SUCCESS] 环境安装完成！")
        print("=" * 50)
        prompt_api_key_setup()
    else:
        print("\n[WARN] 部分组件安装失败，请检查上方错误信息")
        sys.exit(1)


if __name__ == "__main__":
    main()
