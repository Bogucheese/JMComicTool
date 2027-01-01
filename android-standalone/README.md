# JMComicTool 安卓独立版

用 Chaquopy 16.1.0 把整个爬取工具（含下载、PDF 合并、漫画库、在线阅读、记录）打包成独立 APK，
不需要电脑在旁边运行。

## 手机端改动（相对电脑版）
- HTTP 客户端从 curl_cffi 切换到 requests（option.yml 自动生成 `postman.type: requests`），
  因为 curl_cffi 没有 Android 版。
- PDF 合并用纯 Python 的 fpdf2 替代 img2pdf/pikepdf（同样没有 Android 版），图片先经 Pillow 转 JPEG。
- 下载进程改为线程 + 协作式停止（安卓无法 fork 出独立 Python 进程）。
- 数据目录为 `/storage/emulated/0/Android/data/com.jmcomic.tool/files/data`，无需存储权限。

## 重建步骤
1. 安装 JDK 17+、Android SDK（build-tools 34.0.0 + platforms/android-34 + licenses），
   和 Python 3.13（uv python install 3.13 即可）。
2. 在 app/build.gradle 的 chaquopy.defaultConfig.buildPython 里填本机 Python 3.13 路径。
3. 运行 `./build_apk.sh`（会先同步 gui.py/jmcomic/common 再执行 gradle assembleDebug）。
4. 产物在 app/build/outputs/apk/debug/app-debug.apk（debug 签名，直接安装）。

## 注意
- 首次启动要十几秒（解压 Python 引擎并启动 Flask）。
- 禁漫如果对手机网络环境有额外风控，可能需要在设置里换 IP/代理，请自行测试。
