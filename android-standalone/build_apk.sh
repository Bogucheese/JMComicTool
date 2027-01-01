#!/bin/bash
# 构建 JMComicTool 安卓独立版 APK（Chaquopy）
# 前置: JAVA_HOME=JDK17+, ANDROID_HOME=SDK(build-tools 34.0.0 + platforms/android-34 + licenses)
#       buildPython 3.13（Chaquopy 16.1.0 只带 Python 3.13）
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
# buildPython 兜底：PATH 上没有 python3.13 时，找 uv 安装的 Python 3.13（$HOME 通配，不写死用户名）
if ! command -v python3.13 >/dev/null 2>&1; then
  for p in "$HOME"/.local/share/uv/python/cpython-3.13*/bin; do
    [ -d "$p" ] && export PATH="$p:$PATH" && break
  done
fi
# 1. 同步 Python 源码
cp "$HERE/../gui.py" "$HERE/app/src/main/python/jmtool.py"
PROJ="$(dirname "$HERE")"
rm -rf "$HERE/app/src/main/python/jmcomic"
cp -r "$PROJ/src/jmcomic" "$HERE/app/src/main/python/jmcomic"
# 2. 构建
cd "$HERE"
${GRADLE:-gradle} assembleDebug --no-daemon
echo "APK: $HERE/app/build/outputs/apk/debug/app-debug.apk"
