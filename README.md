<div align="center">

# 📱 JMComicTool · JMcomic 漫画爬取工具

**基于开源库 [JMComic-Crawler-Python (jmcomic)](https://github.com/hect0x7/JMComic-Crawler-Python) 打造的开箱即用图形软件端**

下载本子 · 自动合并 PDF · 漫画库管理 · 在线离线阅读 · Windows / Android

[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Platform](https://img.shields.io/badge/平台-Windows%20%7C%20Android-blue)](#安装教程)
[![Python](https://img.shields.io/badge/Python-3.10+-yellow)](#源码运行)
[![Price](https://img.shields.io/badge/价格-永久免费-brightgreen)](#声明)
[![Content](https://img.shields.io/badge/内容-不含任何漫画资源-red)](#声明)

<table>
  <tr>
    <td width="33%"><img src="assets/screenshots/download.png" alt="下载页"></td>
    <td width="33%"><img src="assets/screenshots/library.png" alt="漫画库"></td>
    <td width="33%"><img src="assets/screenshots/reader.png" alt="在线阅读"></td>
  </tr>
  <tr>
    <td align="center">一键下载 · 实时日志</td>
    <td align="center">漫画库 · 封面缩略图</td>
    <td align="center">全屏在线阅读</td>
  </tr>
</table>

**下载** · [安装教程](#-安装教程) · [使用教程](#-使用教程) · [常见问题](#-常见问题) · [与本家对比](#️-与本家-jmcomic-对比) · [声明](#-声明)

</div>

---

 jmcomic（"本家"）是一个优秀的 Python 爬虫库，但需要安装 Python、敲命令行才能用。**JMComicTool** 在它之上做了"软件端"：把下载、PDF 合并、漫画库、阅读器包进一个双击即用的图形界面，并移植到了 Android 手机上。底层爬取核心完全复用本家的 jmcomic 库（MIT 协议），本项目只负责把"好用"这件事做完。

三种发行形态：

| 形态 | 说明 | 适合谁 |
| --- | --- | --- |
| 🪟 **JMComicTool.exe** | PyInstaller 单文件 + Inno Setup 安装器（非提权安装，可装 D 盘） | Windows 用户，双击即用 |
| 📱 **安卓独立版 APK** | Chaquopy 内嵌 Python 引擎，手机单独运行，**不需要电脑** | 手机党，下载后可离线看 |
| 🎛 **安卓遥控版 APK** | 电脑上开着工具，手机同局域网远程访问 | 电脑手机都在手边 |

## ✨ 功能一览

- **一键下载**：输入本子数字代码，自动下载全部图片并合并为 PDF；实时进度与日志，随时终止
- **漫画库**：封面缩略图 + 页数/占用大小统计，一键删除（图片和 PDF 一起删）
- **在线阅读**：浏览器全屏大图翻页；进入前有"注意周围有人"防偷看确认弹窗
- **连续滚动阅读**：手机上下滑动一路看下去（长条漫体验最佳，一页内容跨几屏会自然衔接），电脑 `↑↓` 滚屏、`←→` 跳页、`Esc` 关闭
- **下载记录**：保存标题/作者/标签，支持按标签筛选、导出 TXT、删除单条
- **自动 PDF 合并**：下载完成即生成，界面内直接下载或预览
- **自定义目录**：图片目录与 PDF 输出目录可在设置页修改
- **端口可换**：5000 端口被占用时 `--port 5001` 一条参数解决

手机端针对 Android 做的适配：`requests` 替代 `curl_cffi`（无 Android 版）、纯 Python 的 `fpdf2` 替代 `img2pdf/pikepdf` 合并 PDF、下载改为线程 + 协作式停止、数据存放在应用专属目录（免存储权限）。**下载到本地的漫画不联网也能看。**

## 📥 安装教程

> 所有安装包只从本仓库 [**Releases**](../../releases) 页面下载，其他渠道均为盗版（详见[声明](#-声明)）。

### 🪟 Windows

1. 在 Releases 页下载 `JMComicTool-Setup-x.x.x.exe`（安装版）或 `JMComicTool.exe`（绿色版）
2. 安装版双击安装，可自定义目录（默认 `D:\JMComicTool`，**非提权安装**，不需要管理员权限）
3. 启动后浏览器自动打开 `http://127.0.0.1:5000`，即用

### 📱 安卓独立版（推荐）

1. 在 Releases 页下载独立版 APK（文件名含 `standalone` 或 `app-debug`）
2. 手机上直接安装（允许安装未知来源应用）
3. 首次启动需十几秒（解压内嵌的 Python 引擎），之后正常
4. 下载完成的漫画在无网络环境下也能离线阅读

### 🎛 安卓遥控版

1. 电脑上先运行 JMComicTool
2. 手机安装遥控版 APK，确保手机与电脑在**同一局域网**
3. 在 APP 里填电脑的局域网 IP（如 `192.168.1.100:5000`）即可远程操作

### 💻 源码运行

需要 Python 3.10+：

```shell
pip install jmcomic flask
python gui.py            # 或 ./start.sh
# 5000 被占用时: python gui.py --port 5001
```

## 📖 使用教程

### 1️⃣ 下载本子

在"下载"页输入漫画的数字代码（作品页网址里的那串数字），点**开始爬取**。日志区实时显示进度，随时可点**终止**。完成后出现**下载 PDF** 按钮，图片和 PDF 已分别存入设置的目录。

<img src="assets/screenshots/download.png" width="60%" alt="下载页">

### 2️⃣ 漫画库

"漫画库"页列出所有已下载的本子：封面缩略图、代码、标题、页数、占用大小，可单独**删除**某一本（图片和 PDF 一起删，二次确认）。

<img src="assets/screenshots/library.png" width="60%" alt="漫画库">

### 3️⃣ 下载记录

"记录"页按时间列出下载历史（标题/作者/标签），点标签可筛选，**导出 TXT** 可把记录存为文本，× 只删记录不删文件。

<img src="assets/screenshots/history.png" width="60%" alt="下载记录">

### 4️⃣ 在线阅读

在漫画库或记录页点**在线阅读**，先弹出防偷看确认（提示注意周围有人），确认后进入全屏连续阅读：所有页面按顺序纵向排列，**上下滑动一路看下去**，顶部实时显示当前页码。

- 📱 手机：上下滑动连续阅读。长条漫（一页内容要好几屏才显示完的那种）会自然衔接——不会出现"半页内容挤在下一页"的情况
- 🖥 电脑：`↑↓` / PageUp / PageDown 滚屏，`←→` 跳页，`Esc` 退出

<img src="assets/screenshots/privacy.png" width="45%" alt="防偷看提醒"> <img src="assets/screenshots/reader.png" width="45%" alt="连续滚动阅读（手机）">

### 5️⃣ 设置与关于

设置页可修改图片/PDF 保存目录；"关于"页含作者声明与开源致谢。

## ❓ 常见问题

| 问题 | 解决 |
| --- | --- |
| 启动报错或打不开网页 | 端口 5000 被占用：命令行运行 `JMComicTool.exe --port 5001` 换端口 |
| 下载失败/图片解不出来 | 禁漫域名会变动，检查网络代理设置；上游 jmcomic 更新后重新打包即可 |
| 手机访问不了电脑版 | 确认同一局域网、Windows 防火墙放行 5000 端口 |
| 安卓首次启动卡住十几秒 | 正常现象，正在解压 Python 引擎 |

## ⚖️ 与本家 jmcomic 对比

### 优势

| 方面 | 本家 jmcomic（命令行/Python 库） | JMComicTool（本软件端） |
| --- | --- | --- |
| 上手门槛 | 需安装 Python ≥3.7 + pip，会看命令行 | 双击安装器即用，无需任何编程环境 |
| 操作方式 | 命令行 / 写脚本 | 网页图形界面，输入代码点一下 |
| 任务控制 | 日志打印，Ctrl+C 中断 | 实时进度 + 日志，按钮随时终止 |
| 下载后处理 | 自己翻目录、自己转 PDF | 自动合并 PDF，界面内直接下载/预览 |
| 本地管理 | 依赖文件系统 | 漫画库 + 带标签作者的下载记录 |
| 阅读 | 无 | 浏览器在线阅读 + 防偷看确认 |
| 手机端 | 无官方图形界面 | 独立 APK（离线可看）+ 遥控 APK |
| Windows 细节 | 长路径建目录可能失败（WinError 3） | 已打补丁修复，支持非提权装 D 盘 |

### 缺点（相对本家）

- **功能覆盖窄**：本家支持登录、收藏夹导出、全条件搜索、GitHub Actions 自动下载、插件系统与完整 Python API；本软件端只覆盖"下载 → PDF → 管理 → 阅读"主线
- **更新滞后**：底层 jmcomic 库升级后需要重新打包 exe / APK
- **个人维护**：测试与文档覆盖有限
- **体积与首启**：安卓 APK 内嵌 Python 引擎，包体较大，首次启动约十几秒
- **平台面**：打包发行版主要面向 Windows / Android；macOS/Linux 建议直接用本家或[源码运行](#-源码运行)

> 想写脚本、用插件、跑 GitHub Actions——请直接用本家 [jmcomic](https://github.com/hect0x7/JMComic-Crawler-Python)，它的文档非常完善（[jmcomic.readthedocs.io](https://jmcomic.readthedocs.io/zh-cn/latest)）。

## 🛠 构建与开发

- **Windows**：`pyinstaller` 打包 `JMComicTool.exe`（下载 worker 内嵌于同一 exe，通过 `--worker` 参数启动），再用 Inno Setup 编译 `installer.iss` 生成安装器
- **安卓独立版**：见 [android-standalone/README.md](./android-standalone/README.md)，运行 `./build_apk.sh`（需 JDK 17+ / Android SDK / Python 3.13）
- **安卓遥控版**：`android-apk/build_apk.sh <build-tools目录> <android.jar> <输出.apk>`，无需 Android Studio

```
gui.py                  软件端主体：Flask 网页界面 + 下载 worker（桌面/打包/安卓三态兼容）
start.sh                Linux/macOS 源码一键启动
installer.iss           Inno Setup Windows 安装器脚本
android-apk/            安卓遥控版（免 Android Studio 打包脚本 + WebView 客户端）
android-standalone/     安卓独立版（Chaquopy 内嵌 Python，Gradle 工程）
src/jmcomic/            上游 jmcomic 核心库（来自本家，MIT）
assets/screenshots/     界面截图（本文档用图，演示数据均为占位图）
test_features.py 等     软件端功能抽查测试
```

## 📜 声明

1. **作者**：本仓库中的图形软件端（`gui.py`）与手机移植版（`android-apk/`、`android-standalone/`）由 [@Bogucheese](https://github.com/Bogucheese) 独立开发。
2. **免费**：本软件永久免费。任何形式的收费出售、付费代下、捆绑推广均未经作者授权。
3. **防盗版**：请仅从本仓库 Releases 页面获取安装包。通过网盘转载、二手平台出售、改名换皮等渠道分发的安装包均为盗版，可能被植入木马或篡改，作者不对其安全性负责。
4. **开源致谢**：本项目借鉴并基于同名开源项目 [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python)（MIT License，版权所有 © 2023 hect0x7）构建，原版权与许可声明已保留于 [LICENSE](./LICENSE)。本项目同样以 MIT 协议开源。
5. **内容免责**：本工具本身**不包含、不附带任何漫画内容或资源**（"不含 jm 本体"指本仓库不含任何漫画图片/资源文件）。工具面向 JM（18comic）站点的公开成人内容，仅供个人备份与学习研究。你必须已满当地法定年龄，遵守所在地区法律法规；请勿传播下载内容，请勿滥用爬取以免给站点服务器造成压力。使用本软件产生的一切后果由使用者自行承担，与作者无关。

<div align="center">

> 💡 珍爱 JM，为了减轻 JM 的服务器压力，请不要一次性爬取太多本子 🙏

**JMComicTool · JMcomic 漫画爬取工具** · 由 [@Bogucheese](https://github.com/Bogucheese) 开发 · 基于 [jmcomic](https://github.com/hect0x7/JMComic-Crawler-Python) 构建

</div>
