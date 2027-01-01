# -*- coding: utf-8 -*-
"""
JMComic 爬取工具 - 网页可视化界面
源码运行: .venv/bin/python gui.py   或   ./start.sh
打包后:   JMComicTool.exe（下载 worker 内嵌在同一 exe 内，通过 --worker 参数启动）
"""
import datetime
import json
import mimetypes
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser

from flask import Flask, Response, jsonify, render_template_string, request, send_from_directory

FROZEN = getattr(sys, 'frozen', False)  # PyInstaller 打包后为 True
IS_ANDROID = os.environ.get('JM_ANDROID') == '1'  # Chaquopy 安卓独立版

if IS_ANDROID:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = os.environ['JMDATA_DIR']  # 安卓启动器传入 app 数据目录
elif FROZEN:
    BASE_DIR = os.path.dirname(sys.executable)
    # 数据放在安装目录下（安装到 D 盘时下载内容不占 C 盘），安装器用非提权模式安装，目录可写
    DATA_DIR = os.path.join(BASE_DIR, 'data')
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = BASE_DIR

CONFIG_FILE = os.path.join(DATA_DIR, 'config.json')
LIBRARY_FILE = os.path.join(DATA_DIR, 'library.json')
OPTION_FILE = os.path.join(DATA_DIR, 'option.yml')

DEFAULT_DOWNLOAD_DIR = os.path.join(DATA_DIR, 'download')
DEFAULT_PDF_DIR = os.path.join(DATA_DIR, 'pdf')

OPTION_TEMPLATE = """dir_rule:
  base_dir: '{download}'
  rule: Bd / {{Aalbum_id}} - {{Aname}} / {{Psort}} - {{Pname}}
{client_section}plugins:
  after_album:
    - plugin: img2pdf
      kwargs:
        pdf_dir: '{pdf}'
        filename_rule: Aid
        delete_original_file: false
"""

# 安卓没有 curl_cffi（无 Android 版），HTTP 客户端切到 requests
ANDROID_CLIENT_SECTION = """client:
  postman:
    type: requests
    meta_data:
      impersonate: null
      headers: null
      proxies: null
"""

RESULT_PREFIX = '__JM_RESULT__'  # worker 打印此前缀的 JSON 行回传漫画信息

android_stop = threading.Event()  # 安卓线程版 worker 的协作式停止标志


def load_config():
    cfg = {'download_dir': DEFAULT_DOWNLOAD_DIR, 'pdf_dir': DEFAULT_PDF_DIR}
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            saved = json.load(f)
        for k in cfg:
            if isinstance(saved.get(k), str) and os.path.isabs(saved[k]):
                cfg[k] = saved[k]
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def current_dirs():
    cfg = load_config()
    return cfg['download_dir'], cfg['pdf_dir']


def write_option_file():
    download_dir, pdf_dir = current_dirs()
    os.makedirs(download_dir, exist_ok=True)
    os.makedirs(pdf_dir, exist_ok=True)
    with open(OPTION_FILE, 'w', encoding='utf-8') as f:
        f.write(OPTION_TEMPLATE.format(
            download=download_dir, pdf=pdf_dir,
            client_section=ANDROID_CLIENT_SECTION if IS_ANDROID else ''))


def load_library():
    try:
        with open(LIBRARY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict) and str(r.get('id', '')).isdigit()]
    except (OSError, ValueError):
        pass
    return []


def save_library(records):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(LIBRARY_FILE, 'w', encoding='utf-8') as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def dir_size_mb(path):
    total = 0
    for dp, _, fns in os.walk(path):
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(dp, fn))
            except OSError:
                pass
    return round(total / 1024 / 1024, 1)


def count_images(path):
    n = 0
    for _, _, fns in os.walk(path):
        for fn in fns:
            if fn.lower().endswith(('.webp', '.jpg', '.jpeg', '.png', '.gif')):
                n += 1
    return n


def find_album_dir(download_dir, album_id):
    """按 'id - 标题' 规则找图片目录"""
    prefix = f'{album_id} - '
    if not os.path.isdir(download_dir):
        return None
    for name in os.listdir(download_dir):
        if name.startswith(prefix) and os.path.isdir(os.path.join(download_dir, name)):
            return name
    return None


def scan_library():
    """合并 library.json 记录与磁盘实况，返回漫画库列表（新的在前）"""
    download_dir, pdf_dir = current_dirs()
    records = {r['id']: r for r in load_library()}
    items = {}  # id -> item

    # 1. 从下载目录识别（新命名的目录带 'id - ' 前缀）
    if os.path.isdir(download_dir):
        for name in os.listdir(download_dir):
            m = re.match(r'^(\d+) - ', name)
            if not m:
                continue
            aid = m.group(1)
            path = os.path.join(download_dir, name)
            if not os.path.isdir(path):
                continue
            items[aid] = {
                'id': aid,
                'title': name[len(aid) + 3:],
                'pages': count_images(path),
                'size_mb': dir_size_mb(path),
                'has_images': True,
                'has_pdf': False,
                'downloaded_at': None,
            }

    # 2. 从 PDF 目录识别
    if os.path.isdir(pdf_dir):
        for fn in os.listdir(pdf_dir):
            m = re.fullmatch(r'(\d+)\.pdf', fn)
            if not m:
                continue
            aid = m.group(1)
            pdf_path = os.path.join(pdf_dir, fn)
            size = round(os.path.getsize(pdf_path) / 1024 / 1024, 1)
            try:
                mtime = datetime.datetime.fromtimestamp(os.path.getmtime(pdf_path)).isoformat(timespec='seconds')
            except OSError:
                mtime = None
            item = items.get(aid) or {
                'id': aid,
                'title': None,
                'pages': None,
                'size_mb': 0,
                'has_images': False,
                'has_pdf': False,
                'downloaded_at': None,
            }
            item['has_pdf'] = True
            item['size_mb'] = round(item['size_mb'] + size, 1)
            item['downloaded_at'] = item['downloaded_at'] or mtime
            items[aid] = item

    # 3. 用记录补全标题/页数/时间
    for aid, rec in records.items():
        item = items.get(aid)
        if item is None:
            continue
        if not item['title']:
            item['title'] = rec.get('title')
        if item['pages'] is None:
            item['pages'] = rec.get('pages')
        if not item['downloaded_at']:
            item['downloaded_at'] = rec.get('downloaded_at')

    result = sorted(items.values(), key=lambda x: x['downloaded_at'] or '', reverse=True)
    for item in result:
        if not item['title']:
            item['title'] = f"（未命名 {item['id']}）"
    return result


def add_library_record(album_id, title, pages):
    records = load_library()
    for rec in records:
        if rec['id'] == album_id:
            rec.update(title=title, pages=pages,
                       downloaded_at=datetime.datetime.now().isoformat(timespec='seconds'))
            break
    else:
        records.append({
            'id': album_id,
            'title': title,
            'pages': pages,
            'downloaded_at': datetime.datetime.now().isoformat(timespec='seconds'),
        })
    save_library(records)


HISTORY_FILE = os.path.join(DATA_DIR, 'download_history.json')


def load_history():
    try:
        with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict) and str(r.get('id', '')).isdigit()]
    except (OSError, ValueError):
        pass
    return []


def save_history(records):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = HISTORY_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    os.replace(tmp, HISTORY_FILE)


def add_history_record(info):
    """下载成功后写入历史日志：代号/标题/作者/关键词。删除漫画不影响该记录。"""
    records = load_history()
    aid = str(info.get('id', ''))
    now = datetime.datetime.now().isoformat(timespec='seconds')
    entry = {
        'id': aid,
        'title': str(info.get('title', '')),
        'pages': info.get('pages'),
        'tags': [str(t) for t in (info.get('tags') or [])],
        'authors': [str(a) for a in (info.get('authors') or [])],
        'downloaded_at': now,
    }
    for rec in records:
        if rec.get('id') == aid:
            rec.update(entry)
            break
    else:
        records.append(entry)
    save_history(records)


app = Flask(__name__)


def take_snapshot(root):
    """记录目录现状: 文件名 -> ('file',) 或 ('dir', {目录内相对路径集合})"""
    snap = {}
    if not os.path.isdir(root):
        return snap
    for name in os.listdir(root):
        p = os.path.join(root, name)
        if os.path.isfile(p):
            snap[name] = ('file',)
        else:
            files = set()
            for dp, _, fns in os.walk(p):
                for fn in fns:
                    files.add(os.path.relpath(os.path.join(dp, fn), p))
            snap[name] = ('dir', files)
    return snap


def cleanup_new_files(snapshots):
    """删除快照之后新增的文件/目录（用于终止任务后清理半成品），返回删除列表"""
    deleted = []
    for root, snap in snapshots:
        if not os.path.isdir(root):
            continue
        for name in os.listdir(root):
            p = os.path.join(root, name)
            if name not in snap:
                # 本任务新建的条目，整个删除
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    try:
                        os.remove(p)
                    except OSError:
                        pass
                deleted.append(name)
            else:
                entry = snap[name]
                if entry[0] == 'dir':
                    # 已存在的目录：只删除本次新增的文件
                    old_files = entry[1]
                    for dp, _, fns in os.walk(p):
                        for fn in fns:
                            full = os.path.join(dp, fn)
                            rel = os.path.relpath(full, p)
                            if rel not in old_files:
                                try:
                                    os.remove(full)
                                    deleted.append(os.path.join(name, rel))
                                except OSError:
                                    pass
    return deleted


def build_worker_cmd(album_id):
    """打包后 worker 就是 exe 本身；源码运行时通过脚本路径启动"""
    if FROZEN:
        return [sys.executable, '--worker', album_id]
    return [sys.executable, '-u', os.path.abspath(__file__), '--worker', album_id]


def kill_proc_tree(proc, force=False):
    """终止下载进程树。jmcomic 只用线程不用子进程，但 PyInstaller onefile
    的引导进程会再派生一个子进程，Windows 上必须用 taskkill /T 整树结束"""
    if os.name == 'nt':
        if force:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                           capture_output=True)
        else:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                               capture_output=True)
    else:
        sig = signal.SIGKILL if force else signal.SIGTERM
        try:
            os.killpg(os.getpgid(proc.pid), sig)
        except (ProcessLookupError, PermissionError):
            pass


class JobState:
    """全局任务状态，同一时间只允许一个下载任务"""

    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.album_id = None
        self.proc = None
        self.stop_requested = False
        self.log_queue = queue.Queue()
        self.result_info = None

    def start(self, album_id):
        with self.lock:
            if self.running:
                return False
            self.running = True
            self.album_id = album_id
            self.stop_requested = False
            self.result_info = None
            self.log_queue = queue.Queue()

            write_option_file()

            # 启动前记录下载目录现状，供终止后清理
            download_dir, pdf_dir = current_dirs()
            snapshots = [
                (download_dir, take_snapshot(download_dir)),
                (pdf_dir, take_snapshot(pdf_dir)),
            ]

            if IS_ANDROID:
                # 安卓上没有独立解释器可 fork，用线程 + 协作式停止
                android_stop.clear()
                threading.Thread(target=self._android_run,
                                 args=(album_id, snapshots), daemon=True).start()
                return True

            popen_kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding='utf-8', errors='replace',
                                bufsize=1,
                                env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
            if os.name == 'nt':
                popen_kwargs['creationflags'] = subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                popen_kwargs['start_new_session'] = True

            try:
                self.proc = subprocess.Popen(build_worker_cmd(album_id), **popen_kwargs)
            except OSError as e:
                self.running = False
                raise RuntimeError(f'无法启动下载进程: {e}')

        threading.Thread(target=self._reader, args=(snapshots,), daemon=True).start()
        return True

    def _android_run(self, album_id, snapshots):
        """安卓线程版 worker：把 stdout 捕获为日志流，结束后收尾（与 _reader 相同语义）"""
        class _LogWriter:
            def __init__(self, job):
                self.job = job
                self.buf = ''

            def write(self, s):
                self.buf += s
                while '\n' in self.buf:
                    line, self.buf = self.buf.split('\n', 1)
                    line = line.rstrip()
                    if not line:
                        continue
                    if line.startswith(RESULT_PREFIX):
                        try:
                            self.job.result_info = json.loads(line[len(RESULT_PREFIX):])
                        except ValueError:
                            pass
                    else:
                        self.job.log_queue.put(('log', line))

            def flush(self):
                pass

        old_stdout = sys.stdout
        sys.stdout = _LogWriter(self)
        try:
            run_worker(album_id)
            result = {'error': None, 'stopped': False}
            if self.result_info:
                info = self.result_info
                try:
                    add_library_record(str(info.get('id', self.album_id)),
                                       str(info.get('title', '')),
                                       info.get('pages'))
                except OSError:
                    pass
                try:
                    add_history_record(info)
                except OSError:
                    pass
        except BaseException as e:
            if self.stop_requested or android_stop.is_set():
                result = {'error': None, 'stopped': True}
            else:
                result = {'error': f'{type(e).__name__}: {e}', 'stopped': False}
        finally:
            sys.stdout = old_stdout

        if result.get('stopped'):
            deleted = cleanup_new_files(snapshots)
            if deleted:
                self.log_queue.put(('log', f'已终止，清理了 {len(deleted)} 个未完成的文件/目录:'))
                for name in deleted[:20]:
                    self.log_queue.put(('log', f'  已删除: {name}'))

        self.log_queue.put(('end', result))
        with self.lock:
            self.running = False

    def stop(self):
        with self.lock:
            if not self.running:
                return False
            self.stop_requested = True
            if IS_ANDROID:
                android_stop.set()
                return True
            if self.proc is None:
                return False
            kill_proc_tree(self.proc, force=False)
            return True

    def _reader(self, snapshots):
        """读取下载进程的输出推给前端，进程结束后收尾（含终止清理）"""
        for line in self.proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            if line.startswith(RESULT_PREFIX):
                # worker 回传的漫画信息，不入日志
                try:
                    self.result_info = json.loads(line[len(RESULT_PREFIX):])
                except ValueError:
                    pass
                continue
            self.log_queue.put(('log', line))

        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            # 没能正常结束，强制杀掉
            kill_proc_tree(self.proc, force=True)
            self.proc.wait()

        if self.stop_requested:
            deleted = cleanup_new_files(snapshots)
            if deleted:
                self.log_queue.put(('log', f'已终止，清理了 {len(deleted)} 个未完成的文件/目录:'))
                for name in deleted[:20]:
                    self.log_queue.put(('log', f'  已删除: {name}'))
            result = {'error': None, 'stopped': True}
        elif self.proc.returncode == 0:
            result = {'error': None, 'stopped': False}
            if self.result_info:
                info = self.result_info
                try:
                    add_library_record(str(info.get('id', self.album_id)),
                                       str(info.get('title', '')),
                                       info.get('pages'))
                except OSError:
                    pass
                try:
                    add_history_record(info)
                except OSError:
                    pass
        else:
            result = {'error': f'下载进程异常退出 (退出码 {self.proc.returncode})', 'stopped': False}

        self.log_queue.put(('end', result))
        with self.lock:
            self.running = False
            self.proc = None


job = JobState()

HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JMComic 爬取工具</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "PingFang SC", "Microsoft YaHei", sans-serif;
    background: #0f1117; color: #e6e6e6;
    display: flex; justify-content: center; padding: 40px 16px;
  }
  .container { width: 100%; max-width: 860px; }
  h1 { font-size: 22px; margin-bottom: 6px; }
  .subtitle { color: #8b8f98; font-size: 13px; margin-bottom: 20px; }
  .nav { display: flex; gap: 8px; margin-bottom: 16px; }
  .nav button {
    padding: 9px 22px; font-size: 14px; border-radius: 8px;
    background: #1a1d26; color: #8b8f98; border: 1px solid #2a2e3a;
  }
  .nav button.active { background: #4f7cff; color: #fff; border-color: #4f7cff; }
  .panel {
    background: #1a1d26; border: 1px solid #2a2e3a;
    border-radius: 12px; padding: 20px; margin-bottom: 16px;
  }
  .input-row { display: flex; gap: 12px; flex-wrap: wrap; }
  input[type=text] {
    flex: 1; min-width: 200px; padding: 12px 14px; font-size: 16px;
    background: #12141b; color: #e6e6e6;
    border: 1px solid #333849; border-radius: 8px; outline: none;
  }
  input[type=text]:focus { border-color: #4f7cff; }
  input[type=text]:disabled { opacity: .5; }
  button {
    padding: 12px 28px; font-size: 15px; border: none; border-radius: 8px;
    cursor: pointer; white-space: nowrap; color: #fff;
  }
  #btn { background: #4f7cff; }
  #stopBtn { background: #dc2626; display: none; }
  button:disabled { background: #333849; color: #777; cursor: not-allowed; }
  .status { margin-top: 14px; font-size: 14px; min-height: 20px; }
  .status.ok { color: #4ade80; }
  .status.err { color: #f87171; }
  #log {
    background: #0a0c10; border: 1px solid #2a2e3a; border-radius: 8px;
    padding: 12px; height: 360px; overflow-y: auto;
    font-family: "Cascadia Code", Consolas, monospace; font-size: 12px;
    line-height: 1.7; white-space: pre-wrap; word-break: break-all;
  }
  #log:empty::before { content: "日志输出…"; color: #555; }
  a.download {
    display: inline-block; margin-top: 10px; padding: 10px 22px;
    background: #16a34a; color: #fff; border-radius: 8px;
    text-decoration: none; font-size: 14px;
  }
  .tab-page { display: none; }
  .tab-page.active { display: block; }
  table.lib { width: 100%; border-collapse: collapse; font-size: 14px; }
  table.lib th, table.lib td {
    padding: 10px 8px; border-bottom: 1px solid #2a2e3a;
    text-align: left; vertical-align: middle;
  }
  table.lib th { color: #8b8f98; font-weight: normal; font-size: 13px; }
  table.lib img.thumb {
    width: 46px; height: 60px; object-fit: cover;
    border-radius: 4px; background: #0a0c10; display: block;
  }
  table.lib .title-cell {
    max-width: 320px; overflow: hidden; text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lib-empty { color: #555; text-align: center; padding: 40px 0; }
  .mini-btn {
    padding: 6px 14px; font-size: 13px; border-radius: 6px;
    margin-right: 6px;
  }
  .mini-btn.pdf { background: #16a34a; }
  .mini-btn.del { background: #dc2626; }
  .mini-btn.read { background: #7c3aed; }
  .field { margin-bottom: 18px; }
  .field label { display: block; margin-bottom: 8px; font-size: 14px; color: #c9cdd6; }
  .field .hint { font-size: 12px; color: #6b7180; margin-top: 6px; }
  #saveSettingsBtn { background: #4f7cff; }

  /* 弹窗（隐私提醒/关于）：背后整页模糊 */
  #privacyModal, #aboutModal {
    position: fixed; inset: 0; z-index: 200;
    background: rgba(10, 12, 18, .35);
    -webkit-backdrop-filter: blur(14px);
    backdrop-filter: blur(14px);
    display: flex; align-items: center; justify-content: center;
  }
  #privacyModal[hidden], #aboutModal[hidden] { display: none; }
  .modal-box {
    background: #1a1d26; border: 1px solid #3b4152; border-radius: 14px;
    padding: 28px 32px; max-width: 400px; width: calc(100% - 48px);
    box-shadow: 0 18px 60px rgba(0, 0, 0, .6);
    text-align: center;
  }
  .modal-box .modal-icon { font-size: 40px; margin-bottom: 10px; }
  .modal-box .modal-title { font-size: 18px; font-weight: 600; margin-bottom: 12px; }
  .modal-box .modal-text { font-size: 14px; color: #b7bcc8; line-height: 1.8; margin-bottom: 22px; }
  .modal-actions { display: flex; gap: 12px; justify-content: center; }
  .modal-actions .btn-ok { background: #4f7cff; }
  .modal-actions .btn-cancel { background: #333849; }
  .modal-text a { color: #4f7cff; }

  /* 在线阅读器（全屏） */
  #reader {
    position: fixed; inset: 0; z-index: 150;
    background: #0a0c10; display: flex; flex-direction: column;
  }
  #reader[hidden] { display: none; }
  .reader-bar {
    display: flex; align-items: center; gap: 14px;
    padding: 10px 16px; background: #12141b; border-bottom: 1px solid #2a2e3a;
    flex-shrink: 0;
  }
  .reader-bar .reader-title {
    flex: 1; font-size: 14px; color: #c9cdd6;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .reader-bar .reader-page { font-size: 13px; color: #8b8f98; white-space: nowrap; }
  .reader-bar .reader-close { background: #dc2626; padding: 8px 16px; font-size: 13px; }
  .reader-body {
    flex: 1; overflow-y: auto; overflow-x: hidden; position: relative;
    -webkit-overflow-scrolling: touch;
  }
  .reader-body img {
    display: block; margin: 0 auto;
    width: 100%; max-width: 900px; height: auto;
  }
  .reader-tip { text-align: center; color: #555; font-size: 12px; padding: 6px 0 10px; }

  /* 漫画库手机卡片 */
  .lib-grid { display: grid; gap: 12px; }
  .lib-card { background: #12141b; border: 1px solid #2a2e3a; border-radius: 10px; padding: 10px; }
  .lib-card-top { display: flex; gap: 10px; align-items: flex-start; }
  .lib-card .thumb { width: 56px; height: 74px; margin: 0; flex-shrink: 0; }
  .lib-card .thumb-ph { width: 56px; height: 74px; flex-shrink: 0; border-radius: 4px; background: #0a0c10; }
  .lib-card-title {
    font-size: 13px; color: #e6e6e6; line-height: 1.4;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }
  .lib-card-meta { font-size: 12px; color: #8b8f98; margin-top: 5px; }
  .lib-card-actions { display: flex; gap: 6px; margin-top: 10px; }
  .lib-card-actions .mini-btn {
    margin: 0; flex: 1; text-align: center; padding: 9px 0;
  }
  .lib-card-actions a.mini-btn { display: block; }

  /* 手机屏幕适配 */
  @media (max-width: 640px) {
    body { padding: 16px 8px; }
    h1 { font-size: 19px; }
    .subtitle { font-size: 12px; margin-bottom: 14px; }
    .panel { padding: 14px; border-radius: 10px; margin-bottom: 12px; }
    .nav { gap: 6px; margin-bottom: 12px; }
    .nav button { flex: 1; padding: 11px 4px; font-size: 14px; }
    .input-row { gap: 8px; }
    .input-row input[type=text] { width: 100%; flex: none; }
    .input-row button { flex: 1; padding: 13px 0; }
    #btn { flex: 2; }
    #log { height: 220px; font-size: 11px; }
    .status { font-size: 13px; }
    table.lib th { display: none; }
    .book-grid { grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 10px; }
    .book-name { font-size: 12px; padding: 6px 8px 2px; }
    .book-code { font-size: 11px; padding: 0 8px 8px; }
    .chip { padding: 6px 11px; font-size: 12px; }
    .modal-box { padding: 22px 18px; }
    .modal-text { font-size: 13px; }
    .mini-btn { padding: 9px 12px; }
    #saveSettingsBtn { width: 100%; }
  }

  /* 记录库：书架网格 */
  .book-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
    gap: 14px;
  }
  .book-card {
    background: #12141b; border: 1px solid #2a2e3a; border-radius: 10px;
    overflow: hidden; cursor: pointer; transition: border-color .15s;
    position: relative;
  }
  .book-card:hover { border-color: #4f7cff; }
  .book-del {
    position: absolute; top: 6px; right: 6px; z-index: 2;
    width: 26px; height: 26px; line-height: 24px; padding: 0;
    font-size: 16px; border-radius: 50%;
    background: rgba(10, 12, 16, .8); color: #8b8f98;
    border: 1px solid #2a2e3a;
  }
  .book-del:hover { background: #dc2626; color: #fff; border-color: #dc2626; }
  .book-coverbox {
    aspect-ratio: 3 / 4; background: #0a0c10;
  }
  .book-cover {
    width: 100%; height: 100%; object-fit: cover; display: block;
  }
  .book-name {
    padding: 8px 10px 2px; font-size: 13px; color: #e6e6e6;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .book-code { padding: 0 10px 10px; font-size: 12px; color: #8b8f98; }
  .tagbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
  .chip {
    padding: 5px 14px; font-size: 13px; border-radius: 999px;
    background: #1a1d26; color: #8b8f98; border: 1px solid #2a2e3a;
    cursor: pointer; white-space: nowrap;
  }
  .chip:hover { color: #e6e6e6; }
  .chip.on { background: #4f7cff; color: #fff; border-color: #4f7cff; }
  .chip.more { color: #6b7180; }
</style>
</head>
<body>
<div class="container">
  <h1>JMComic 漫画爬取工具</h1>
  <div class="subtitle">输入漫画代码（纯数字），自动下载全部图片并合并为 PDF</div>

  <div class="nav">
    <button id="tabDownload" class="active" onclick="switchTab('download')">下载</button>
    <button id="tabLibrary" onclick="switchTab('library')">漫画库</button>
    <button id="tabHistory" onclick="switchTab('history')">记录</button>
    <button id="tabSettings" onclick="switchTab('settings')">设置</button>
    <button id="tabAbout" onclick="showAbout()">关于</button>
  </div>

  <div id="page-download" class="tab-page active">
    <div class="panel">
      <div class="input-row">
        <input type="text" id="albumId" placeholder="例如: 1477266" autocomplete="off">
        <button id="btn" onclick="startDownload()">开始爬取</button>
        <button id="stopBtn" onclick="stopDownload()">终止</button>
      </div>
      <div class="status" id="status"></div>
      <a class="download" id="downloadLink" style="display:none">下载 PDF</a>
    </div>
    <div id="log"></div>
  </div>

  <div id="page-library" class="tab-page">
    <div class="panel">
      <div id="libraryList"><div class="lib-empty">加载中…</div></div>
    </div>
  </div>

  <div id="page-history" class="tab-page">
    <div class="panel">
      <div style="display:flex;align-items:center;margin-bottom:12px">
        <span style="color:#8b8f98;font-size:13px;flex:1">下载日志：点封面可在线阅读，× 删除本条记录（不影响已下载文件）</span>
        <button class="mini-btn read" style="margin-right:8px" onclick="exportHistory()">导出 TXT</button>
        <button class="mini-btn del" style="margin-right:8px" onclick="clearHistory()">清空</button>
        <button class="mini-btn" style="background:#333849" onclick="loadHistory()">刷新</button>
      </div>
      <div id="historyTagbar" class="tagbar"></div>
      <div id="historyList"><div class="lib-empty">加载中…</div></div>
    </div>
  </div>

  <div id="page-settings" class="tab-page">
    <div class="panel">
      <div class="field">
        <label>图片下载目录</label>
        <input type="text" id="downloadDir" style="width:100%">
        <div class="hint">漫画图片保存的位置</div>
      </div>
      <div class="field">
        <label>PDF 输出目录</label>
        <input type="text" id="pdfDir" style="width:100%">
        <div class="hint">合并后的 PDF 保存的位置</div>
      </div>
      <button id="saveSettingsBtn" onclick="saveSettings()">保存设置</button>
      <div class="status" id="settingsStatus"></div>
    </div>
  </div>
</div>

<div id="privacyModal" hidden>
  <div class="modal-box">
    <div class="modal-icon">⚠️</div>
    <div class="modal-title">隐私提醒</div>
    <div class="modal-text">即将进入在线阅读模式，图片将以大图显示。<br><b>进入前请注意你的周围是否有人。</b></div>
    <div class="modal-actions">
      <button class="btn-ok" onclick="confirmRead()">确认</button>
      <button class="btn-cancel" onclick="cancelRead()">取消</button>
    </div>
  </div>
</div>

<div id="aboutModal" hidden>
  <div class="modal-box">
    <div class="modal-icon">ℹ️</div>
    <div class="modal-title">关于本工具</div>
    <div class="modal-text">
      软件端作者：<a href="https://github.com/Bogucheese" target="_blank">@Bogucheese</a>，<b>永久免费使用</b>。<br>
      本工具发布仓库：<a href="https://github.com/Bogucheese/JMComicTool" target="_blank">github.com/Bogucheese/JMComicTool</a><br>
      请仅从上述仓库的 Releases 下载，其他渠道分发的安装包均为盗版，作者不对其安全性负责。<br>
      底层爬取核心借鉴开源项目 <a href="https://github.com/hect0x7/JMComic-Crawler-Python" target="_blank">JMComic-Crawler-Python</a>（MIT 协议），感谢原作者 hect0x7。
    </div>
    <div class="modal-actions">
      <button class="btn-ok" onclick="hideAbout()">我知道了</button>
    </div>
  </div>
</div>

<div id="reader" hidden>
  <div class="reader-bar">
    <span class="reader-title" id="readerTitle"></span>
    <span class="reader-page" id="readerPage"></span>
    <button class="reader-close" onclick="closeReader()">关闭 (Esc)</button>
  </div>
  <div class="reader-body" id="readerBody"></div>
  <div class="reader-tip">上下滚动连续阅读，← → 跳页，Esc 关闭</div>
</div>

<script>
const albumInput = document.getElementById('albumId');
const btn = document.getElementById('btn');
const stopBtn = document.getElementById('stopBtn');
const statusEl = document.getElementById('status');
const logEl = document.getElementById('log');
const downloadLink = document.getElementById('downloadLink');
let currentId = null;

albumInput.addEventListener('keydown', e => { if (e.key === 'Enter') startDownload(); });

function setStatus(text, cls) {
  statusEl.textContent = text;
  statusEl.className = 'status ' + (cls || '');
}

function appendLog(text) {
  logEl.textContent += text + '\\n';
  logEl.scrollTop = logEl.scrollHeight;
}

function setRunningUI(running) {
  btn.disabled = running;
  albumInput.disabled = running;
  stopBtn.style.display = running ? 'inline-block' : 'none';
  if (running) stopBtn.disabled = false;
}

function switchTab(name) {
  document.querySelectorAll('.tab-page').forEach(el => el.classList.remove('active'));
  document.querySelectorAll('.nav button').forEach(el => el.classList.remove('active'));
  document.getElementById('page-' + name).classList.add('active');
  document.getElementById('tab' + name[0].toUpperCase() + name.slice(1)).classList.add('active');
  if (name === 'library') loadLibrary();
  if (name === 'history') loadHistory();
  if (name === 'settings') loadSettings();
}

function startDownload() {
  const id = albumInput.value.trim();
  if (!/^\\d+$/.test(id)) { setStatus('请输入纯数字的漫画代码', 'err'); return; }

  currentId = id;
  downloadLink.style.display = 'none';
  logEl.textContent = '';
  setStatus('任务已提交，正在启动…');

  fetch('/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ album_id: id })
  })
  .then(r => r.json())
  .then(data => {
    if (!data.ok) {
      setStatus(data.msg, 'err');
      return;
    }
    setRunningUI(true);
    setStatus('正在爬取漫画 ' + id + ' …');
    openEventStream();
  })
  .catch(e => {
    setStatus('请求失败: ' + e, 'err');
  });
}

function stopDownload() {
  if (!confirm('确定要终止当前爬取任务吗？\\n本次任务已下载的部分文件会被删除。')) return;
  stopBtn.disabled = true;
  setStatus('正在终止…');
  fetch('/stop', { method: 'POST' })
    .then(r => r.json())
    .then(data => {
      if (!data.ok) {
        setStatus(data.msg, 'err');
        stopBtn.disabled = false;
      }
    })
    .catch(e => setStatus('请求失败: ' + e, 'err'));
}

function openEventStream() {
  const es = new EventSource('/events');
  es.onmessage = e => {
    const data = JSON.parse(e.data);
    if (data.line) appendLog(data.line);
  };
  es.addEventListener('done', e => {
    es.close();
    setRunningUI(false);
    const data = JSON.parse(e.data);
    if (data.stopped) {
      setStatus('已终止，未完成的下载文件已删除。', 'ok');
    } else if (data.error) {
      setStatus('爬取失败: ' + data.error, 'err');
    } else {
      setStatus('爬取完成，PDF 已生成！已加入漫画库。', 'ok');
      downloadLink.href = '/pdf/' + encodeURIComponent(currentId + '.pdf');
      downloadLink.style.display = 'inline-block';
    }
    if (document.getElementById('page-library').classList.contains('active')) loadLibrary();
    if (document.getElementById('page-history').classList.contains('active')) loadHistory();
  });
  es.onerror = () => {
    es.close();
    setRunningUI(false);
    setStatus('与服务器的连接中断', 'err');
  };
}

function fmtTime(iso) {
  if (!iso) return '-';
  return iso.replace('T', ' ').slice(0, 19);
}

function isNarrowScreen() {
  return window.innerWidth <= 640;
}

function loadLibrary() {
  fetch('/api/library').then(r => r.json()).then(data => {
    const box = document.getElementById('libraryList');
    if (!data.items.length) {
      box.innerHTML = '<div class="lib-empty">还没有下载过漫画</div>';
      return;
    }
    if (isNarrowScreen()) {
      renderLibraryCards(box, data.items);
      return;
    }
    let html = '<table class="lib"><tr><th></th><th>代码</th><th>标题</th><th>页数</th><th>大小</th><th>下载时间</th><th>操作</th></tr>';
    for (const item of data.items) {
      html += '<tr>'
        + '<td>' + (item.has_images ? '<img class="thumb" loading="lazy" src="/thumb/' + item.id + '">' : '') + '</td>'
        + '<td>' + item.id + '</td>'
        + '<td class="title-cell" title="' + escapeHtml(item.title) + '">' + escapeHtml(item.title) + '</td>'
        + '<td>' + (item.pages != null ? item.pages : '-') + '</td>'
        + '<td>' + item.size_mb + ' MB</td>'
        + '<td>' + fmtTime(item.downloaded_at) + '</td>'
        + '<td>'
        + (item.has_images ? '<button class="mini-btn read" onclick="askRead(\\'' + item.id + '\\')">在线阅读</button>' : '')
        + (item.has_pdf ? '<a class="mini-btn pdf" style="display:inline-block;text-decoration:none;color:#fff" href="/pdf/' + item.id + '.pdf">PDF</a>' : '')
        + '<button class="mini-btn del" onclick="deleteAlbum(\\'' + item.id + '\\', this)">删除</button>'
        + '</td></tr>';
    }
    html += '</table>';
    box.innerHTML = html;
  }).catch(e => {
    document.getElementById('libraryList').innerHTML = '<div class="lib-empty">加载失败: ' + e + '</div>';
  });
}

function renderLibraryCards(box, items) {
  let html = '<div class="lib-grid">';
  for (const item of items) {
    html += '<div class="lib-card">'
      + '<div class="lib-card-top">'
      + (item.has_images
          ? '<img class="thumb" loading="lazy" src="/thumb/' + item.id + '">'
          : '<div class="thumb-ph"></div>')
      + '<div style="min-width:0">'
      + '<div class="lib-card-title">' + escapeHtml(item.title) + '</div>'
      + '<div class="lib-card-meta">' + item.id
      + ' · ' + (item.pages != null ? item.pages + '页' : '-')
      + ' · ' + item.size_mb + 'MB'
      + (item.has_pdf ? ' · PDF' : '') + '</div>'
      + '</div></div>'
      + '<div class="lib-card-actions">'
      + (item.has_images ? '<button class="mini-btn read" onclick="askRead(\\'' + item.id + '\\')">在线阅读</button>' : '')
      + (item.has_pdf ? '<a class="mini-btn pdf" href="/pdf/' + item.id + '.pdf">PDF</a>' : '')
      + '<button class="mini-btn del" onclick="deleteAlbum(\\'' + item.id + '\\', this)">删除</button>'
      + '</div></div>';
  }
  box.innerHTML = html + '</div>';
}

// 窗口跨过手机/桌面断点时重渲染漫画库
const narrowMql = window.matchMedia('(max-width: 640px)');
narrowMql.addEventListener('change', () => {
  if (document.getElementById('page-library').classList.contains('active')) loadLibrary();
});

function escapeHtml(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function deleteAlbum(id, btnEl) {
  if (!confirm('确定删除漫画 ' + id + ' 吗？\\n对应的图片目录和 PDF 都会被删除，不可恢复。')) return;
  btnEl.disabled = true;
  fetch('/api/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: id })
  })
  .then(r => r.json())
  .then(data => {
    if (!data.ok) { alert(data.msg); btnEl.disabled = false; return; }
    if (data.failed && data.failed.length) alert('以下文件删除失败（可能被占用），请稍后重试：\\n' + data.failed.join('\\n'));
    loadLibrary();
  })
  .catch(e => { alert('删除失败: ' + e); btnEl.disabled = false; });
}

/* ---------- 下载记录（书架） ---------- */

let historyItems = [];
let shownItems = [];
let activeTags = [];
let historyTags = [];

function loadHistory() {
  fetch('/api/history').then(r => r.json()).then(data => {
    historyItems = data.items || [];
    activeTags = [];
    renderHistory();
  }).catch(e => {
    document.getElementById('historyList').innerHTML = '<div class="lib-empty">加载失败: ' + e + '</div>';
  });
}

function renderHistory() {
  const box = document.getElementById('historyList');
  const tagBox = document.getElementById('historyTagbar');
  if (!historyItems.length) {
    tagBox.innerHTML = '';
    box.innerHTML = '<div class="lib-empty">还没有下载记录</div>';
    return;
  }

  // 标签筛选条：按出现次数排序，最多展示 24 个
  const counts = {};
  for (const it of historyItems) for (const t of (it.tags || [])) counts[t] = (counts[t] || 0) + 1;
  const tags = Object.keys(counts).sort((a, b) => counts[b] - counts[a]).slice(0, 24);
  historyTags = tags;
  let chips = '<span class="chip' + (activeTags.length ? '' : ' on') + '" onclick="clearTags()">全部 (' + historyItems.length + ')</span>';
  tags.forEach((t, i) => {
    chips += '<span class="chip' + (activeTags.includes(t) ? ' on' : '')
      + '" onclick="toggleTag(' + i + ')">' + escapeHtml(t) + ' (' + counts[t] + ')</span>';
  });
  tagBox.innerHTML = chips;

  shownItems = activeTags.length
    ? historyItems.filter(it => activeTags.every(t => (it.tags || []).includes(t)))
    : historyItems;
  if (!shownItems.length) {
    box.innerHTML = '<div class="lib-empty">没有符合筛选的漫画</div>';
    return;
  }
  let html = '<div class="book-grid">';
  shownItems.forEach((it, i) => {
    let badge = it.has_images ? '' : (it.has_pdf ? ' · 仅PDF' : ' · 已删除');
    html += '<div class="book-card" onclick="openHistoryItem(' + i + ')" title="' + escapeHtml(it.title) + '">'
      + '<button class="book-del" title="删除这条记录" onclick="deleteHistory(' + i + ', event)">×</button>'
      + '<div class="book-coverbox"><img class="book-cover" loading="lazy" src="/thumb/' + it.id + '" '
      + 'onerror="this.onerror=null;this.style.display=\\'none\\'"></div>'
      + '<div class="book-name">' + escapeHtml(it.title) + '</div>'
      + '<div class="book-code">' + it.id + badge + '</div>'
      + '</div>';
  });
  html += '</div>';
  box.innerHTML = html;
}

function toggleTag(i) {
  const t = historyTags[i];
  if (t === undefined) return;
  if (activeTags.includes(t)) activeTags = activeTags.filter(x => x !== t);
  else activeTags.push(t);
  renderHistory();
}

function clearTags() {
  activeTags = [];
  renderHistory();
}

function openHistoryItem(i) {
  const it = shownItems[i];
  if (!it) return;
  if (it.has_images) { askRead(it.id); return; }
  if (it.has_pdf) { window.open('/pdf/' + encodeURIComponent(it.id) + '.pdf'); return; }
  alert('该记录的本地文件已被删除，无法打开');
}

function deleteHistory(i, ev) {
  ev.stopPropagation();
  const it = shownItems[i];
  if (!it) return;
  if (!confirm('删除记录「' + it.id + '」？\\n（只删除这条日志，不会删除已下载的文件）')) return;
  fetch('/api/history/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: it.id })
  })
  .then(r => r.json())
  .then(data => {
    if (!data.ok) { alert(data.msg); return; }
    loadHistory();
  })
  .catch(e => alert('删除失败: ' + e));
}

function clearHistory() {
  if (!historyItems.length) { alert('还没有下载记录'); return; }
  if (!confirm('确定清空全部 ' + historyItems.length + ' 条下载记录吗？\\n（只删除日志，不会删除已下载的文件）')) return;
  fetch('/api/history/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ all: true })
  })
  .then(r => r.json())
  .then(data => {
    if (!data.ok) { alert(data.msg); return; }
    loadHistory();
  })
  .catch(e => alert('清空失败: ' + e));
}

function exportHistory() {
  if (!historyItems.length) { alert('还没有下载记录'); return; }
  const lines = historyItems.map(it => {
    const tags = (it.tags || []).join(',');
    const authors = (it.authors || []).join(',');
    return '[' + fmtTime(it.downloaded_at) + '] 代号:' + it.id
      + ' 标题:' + it.title
      + (authors ? ' 作者:' + authors : '')
      + (tags ? ' 关键词:' + tags : '');
  });
  const blob = new Blob(['JMComic 下载记录\\n====================\\n' + lines.join('\\n') + '\\n'],
                        { type: 'text/plain;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = '下载记录.txt';
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/* ---------- 在线阅读 ---------- */

let reading = null; // { id, title, pages, cur }

function askRead(id) {
  const modal = document.getElementById('privacyModal');
  modal.dataset.id = id;
  modal.hidden = false;
}

function cancelRead() {
  document.getElementById('privacyModal').hidden = true;
}

function showAbout() {
  document.getElementById('aboutModal').hidden = false;
}

function hideAbout() {
  document.getElementById('aboutModal').hidden = true;
}

function confirmRead() {
  const modal = document.getElementById('privacyModal');
  const id = modal.dataset.id;
  modal.hidden = true;
  fetch('/api/album/' + id)
    .then(r => r.json())
    .then(data => {
      if (!data.ok) { alert(data.msg); return; }
      openReader(id, data.title, data.pages);
    })
    .catch(e => alert('读取失败: ' + e));
}

// 连续滚动阅读：全部页面按顺序纵向排列，懒加载，适合长条漫
function openReader(id, title, pages) {
  reading = { id: id, title: title, pages: pages, cur: 1 };
  document.getElementById('reader').hidden = false;
  document.getElementById('readerTitle').textContent = title;
  document.getElementById('readerPage').textContent = '1 / ' + pages;
  const body = document.getElementById('readerBody');
  body.innerHTML = '';
  for (let i = 1; i <= pages; i++) {
    const img = document.createElement('img');
    img.dataset.page = i;
    img.loading = 'lazy';
    img.decoding = 'async';
    img.alt = '第' + i + '页';
    img.src = '/image/' + id + '/' + i;
    body.appendChild(img);
  }
  body.scrollTop = 0;
}

function jumpPage(p) {
  if (!reading) return;
  p = Math.min(Math.max(1, p), reading.pages);
  const img = document.querySelector('#readerBody img[data-page="' + p + '"]');
  if (img) { img.scrollIntoView({ block: 'start' }); reading.cur = p; }
}

function closeReader() {
  document.getElementById('reader').hidden = true;
  document.getElementById('readerBody').innerHTML = '';
  reading = null;
}

// 滚动时同步顶部页码指示（以视口中线所在的已加载页为准）
(function () {
  const body = document.getElementById('readerBody');
  let ticking = false;
  body.addEventListener('scroll', () => {
    if (ticking || !reading) return;
    ticking = true;
    requestAnimationFrame(() => {
      ticking = false;
      const y = body.scrollTop + body.clientHeight * 0.5;
      let cur = 1;
      for (const img of body.children) {
        if (img.offsetHeight <= 0) continue;  // 懒加载未完成的页不参与判定
        if (img.offsetTop <= y) cur = +img.dataset.page;
        else break;
      }
      reading.cur = cur;
      document.getElementById('readerPage').textContent = cur + ' / ' + reading.pages;
    });
  }, { passive: true });
})();

document.addEventListener('keydown', e => {
  if (document.getElementById('reader').hidden) return;
  const body = document.getElementById('readerBody');
  if (e.key === 'ArrowDown' || e.key === 'PageDown') body.scrollBy({ top: body.clientHeight * 0.85, behavior: 'smooth' });
  else if (e.key === 'ArrowUp' || e.key === 'PageUp') body.scrollBy({ top: -body.clientHeight * 0.85, behavior: 'smooth' });
  else if (e.key === 'ArrowRight' && reading) jumpPage(reading.cur + 1);
  else if (e.key === 'ArrowLeft' && reading) jumpPage(reading.cur - 1);
  else if (e.key === 'Escape') closeReader();
});

function loadSettings() {
  fetch('/api/settings').then(r => r.json()).then(data => {
    document.getElementById('downloadDir').value = data.download_dir;
    document.getElementById('pdfDir').value = data.pdf_dir;
  });
}

function saveSettings() {
  const st = document.getElementById('settingsStatus');
  st.textContent = '保存中…';
  st.className = 'status';
  fetch('/api/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      download_dir: document.getElementById('downloadDir').value.trim(),
      pdf_dir: document.getElementById('pdfDir').value.trim()
    })
  })
  .then(r => r.json())
  .then(data => {
    if (!data.ok) { st.textContent = data.msg; st.className = 'status err'; return; }
    st.textContent = '已保存，对之后的下载任务生效。';
    st.className = 'status ok';
  })
  .catch(e => { st.textContent = '保存失败: ' + e; st.className = 'status err'; });
}
</script>
</body>
</html>"""


@app.route('/')
def index():
    return render_template_string(HTML)


@app.route('/start', methods=['POST'])
def start():
    album_id = str(request.get_json(force=True).get('album_id', '')).strip()
    if not re.fullmatch(r'\d+', album_id):
        return jsonify(ok=False, msg='漫画代码必须是纯数字'), 400
    try:
        if not job.start(album_id):
            return jsonify(ok=False, msg='已有任务正在进行中，请等待完成'), 409
    except RuntimeError as e:
        return jsonify(ok=False, msg=str(e)), 500
    return jsonify(ok=True)


@app.route('/stop', methods=['POST'])
def stop():
    if not job.stop():
        return jsonify(ok=False, msg='当前没有正在进行的任务'), 400
    return jsonify(ok=True)


@app.route('/events')
def events():
    def stream():
        while True:
            kind, payload = job.log_queue.get()
            if kind == 'end':
                yield f'event: done\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n'
                break
            yield f'data: {json.dumps({"line": payload}, ensure_ascii=False)}\n\n'

    return Response(stream(), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.route('/api/library')
def api_library():
    try:
        items = scan_library()
    except OSError:
        items = []
    return jsonify(items=items, running=job.running)


@app.route('/api/history')
def api_history():
    records = load_history()
    records.sort(key=lambda r: r.get('downloaded_at') or '', reverse=True)
    download_dir, pdf_dir = current_dirs()
    for rec in records:
        rec['has_images'] = find_album_dir(download_dir, rec['id']) is not None
        rec['has_pdf'] = os.path.isfile(os.path.join(pdf_dir, f"{rec['id']}.pdf"))
    return jsonify(items=records)


@app.route('/api/history/delete', methods=['POST'])
def api_history_delete():
    data = request.get_json(force=True) or {}
    records = load_history()
    if data.get('all'):
        save_history([])
        return jsonify(ok=True, removed=len(records))
    ids = [str(i) for i in (data.get('ids') or [data.get('id')] or [])]
    ids = [i for i in ids if i.strip().isdigit()]
    if not ids:
        return jsonify(ok=False, msg='未指定要删除的记录'), 400
    removed = [r['id'] for r in records if r.get('id') in ids]
    records = [r for r in records if r.get('id') not in ids]
    save_history(records)
    return jsonify(ok=True, removed=removed)


def remove_with_retry(remove_fn, path, retries=4, delay=1.0):
    """Windows 下新下载的文件可能被杀毒软件/索引器短暂占用，重试几次再放弃"""
    for attempt in range(retries):
        try:
            remove_fn(path)
            return True
        except OSError:
            if attempt < retries - 1:
                time.sleep(delay)
    return False


@app.route('/api/delete', methods=['POST'])
def api_delete():
    if job.running:
        return jsonify(ok=False, msg='下载任务进行中，请先终止或等待完成'), 409
    album_id = str(request.get_json(force=True).get('id', '')).strip()
    if not re.fullmatch(r'\d+', album_id):
        return jsonify(ok=False, msg='无效的漫画代码'), 400

    download_dir, pdf_dir = current_dirs()
    deleted = []
    failed = []

    dir_name = find_album_dir(download_dir, album_id)
    if dir_name:
        if remove_with_retry(shutil.rmtree, os.path.join(download_dir, dir_name)):
            deleted.append(dir_name)
        else:
            failed.append(dir_name)

    pdf_path = os.path.join(pdf_dir, f'{album_id}.pdf')
    if os.path.isfile(pdf_path):
        if remove_with_retry(os.remove, pdf_path):
            deleted.append(f'{album_id}.pdf')
        else:
            failed.append(f'{album_id}.pdf')

    records = [r for r in load_library() if r['id'] != album_id]
    save_library(records)

    if not deleted:
        return jsonify(ok=False, msg='没有找到该漫画的文件', failed=failed), 404
    return jsonify(ok=True, deleted=deleted, failed=failed)


@app.route('/api/settings', methods=['GET', 'POST'])
def api_settings():
    if request.method == 'GET':
        cfg = load_config()
        return jsonify(download_dir=cfg['download_dir'], pdf_dir=cfg['pdf_dir'])

    if job.running:
        return jsonify(ok=False, msg='下载任务进行中，无法修改设置'), 409

    data = request.get_json(force=True)
    download_dir = str(data.get('download_dir', '')).strip()
    pdf_dir = str(data.get('pdf_dir', '')).strip()
    if not download_dir or not pdf_dir:
        return jsonify(ok=False, msg='路径不能为空'), 400
    for p in (download_dir, pdf_dir):
        if not os.path.isabs(p):
            return jsonify(ok=False, msg=f'必须是绝对路径: {p}'), 400
    try:
        os.makedirs(download_dir, exist_ok=True)
        os.makedirs(pdf_dir, exist_ok=True)
    except OSError as e:
        return jsonify(ok=False, msg=f'无法创建目录: {e}'), 400

    save_config({'download_dir': download_dir, 'pdf_dir': pdf_dir})
    write_option_file()
    return jsonify(ok=True)


@app.route('/pdf/<path:filename>')
def serve_pdf(filename):
    if not re.fullmatch(r'\d+\.pdf', filename):
        return 'invalid filename', 400
    _, pdf_dir = current_dirs()
    return send_from_directory(pdf_dir, filename, as_attachment=True)


IMAGE_EXTS = ('.webp', '.jpg', '.jpeg', '.png', '.gif')
IMAGE_MIMES = {'.webp': 'image/webp', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
               '.png': 'image/png', '.gif': 'image/gif'}


def natural_path_key(rel_path):
    """按路径各段的数字自然排序：'2 - x/10.webp' 排在 '10 - y/1.webp' 之前"""
    key = []
    for seg in rel_path.replace('\\', '/').split('/'):
        m = re.match(r'(\d+)', seg)
        key.append((0, int(m.group(1)), seg) if m else (1, 0, seg))
    return key


def album_images(album_id):
    """返回 (图片目录绝对路径, 递归排序后的相对路径列表)，找不到返回 None"""
    download_dir, _ = current_dirs()
    dir_name = find_album_dir(download_dir, album_id)
    if not dir_name:
        return None
    path = os.path.join(download_dir, dir_name)
    rels = []
    for dp, dns, fns in os.walk(path):
        dns.sort()
        for fn in fns:
            if fn.lower().endswith(IMAGE_EXTS):
                rel = os.path.relpath(os.path.join(dp, fn), path)
                rels.append(rel.replace(os.sep, '/'))
    if not rels:
        return None
    rels.sort(key=natural_path_key)
    return path, rels


def serve_image_file(path, filename):
    ext = os.path.splitext(filename)[1].lower()
    mime = IMAGE_MIMES.get(ext, mimetypes.guess_type(filename)[0] or 'application/octet-stream')
    return send_from_directory(path, filename, mimetype=mime,
                               max_age=3600, conditional=True)


COVER_DIR = os.path.join(DATA_DIR, 'covers')


def _thumb_cache_path(album_id):
    # 安卓版 Pillow 无 webp 编码器，缓存用 png；桌面用 webp（更小）
    ext = 'png' if IS_ANDROID else 'webp'
    return os.path.join(COVER_DIR, f'{album_id}.{ext}')


def _thumb_mime(path):
    return 'image/png' if path.endswith('.png') else 'image/webp'


def fetch_cover(album_id):
    """磁盘上没有该本的图片时，从禁漫接口抓第一张图做封面并缓存，返回缓存路径或 None"""
    if not re.fullmatch(r'\d+', album_id):
        return None
    os.makedirs(COVER_DIR, exist_ok=True)
    cover = _thumb_cache_path(album_id)
    if os.path.isfile(cover) and os.path.getsize(cover) > 0:
        return cover
    try:
        import jmcomic
        option = jmcomic.create_option_by_file(OPTION_FILE)
        client = option.build_jm_client()
        album = client.get_album_detail(album_id)
        photo_id = album.episode_list[0][0]
        photo = client.get_photo_detail(photo_id, fetch_album=False)
        img0 = photo[0]
        tmp = os.path.join(COVER_DIR, f'{album_id}_dl{img0.img_file_suffix}')
        client.download_by_image_detail(img0, tmp)
        # 缩小成书签尺寸再缓存，避免列表加载大图（用内存流打开，Pillow 会自动嗅探格式）
        data = open(tmp, 'rb').read()
        os.remove(tmp)
        with android_open_image_bytes(data) as im:
            if im.width > 320:
                im = im.convert('RGB').resize((320, round(im.height * 320 / im.width)))
            if cover.endswith('.png'):
                im.save(cover, 'PNG')
            else:
                im.save(cover, 'WEBP', quality=85)
        return cover
    except Exception as e:
        print(f'[cover] 获取封面失败 {album_id}: {type(e).__name__}: {e}')
        return None


@app.route('/thumb/<album_id>')
def serve_thumb(album_id):
    if not re.fullmatch(r'\d+', album_id):
        return 'invalid id', 400
    found = album_images(album_id)
    if found:
        path, imgs = found
        # 缩成书签尺寸缓存，避免书架加载整页原图
        os.makedirs(COVER_DIR, exist_ok=True)
        small = _thumb_cache_path(album_id)
        if os.path.isfile(small) and os.path.getsize(small) > 0:
            return send_from_directory(COVER_DIR, os.path.basename(small),
                                       mimetype=_thumb_mime(small), max_age=3600, conditional=True)
        try:
            data = open(os.path.join(path, imgs[0]), 'rb').read()
            with android_open_image_bytes(data) as im:
                if im.width > 320:
                    im = im.convert('RGB').resize((320, round(im.height * 320 / im.width)))
                if small.endswith('.png'):
                    im.save(small, 'PNG')
                else:
                    im.save(small, 'WEBP', quality=85)
            return send_from_directory(COVER_DIR, os.path.basename(small),
                                       mimetype=_thumb_mime(small), max_age=3600, conditional=True)
        except OSError:
            pass
        return serve_image_file(path, imgs[0])
    cover = fetch_cover(album_id)
    if cover:
        ext = os.path.splitext(cover)[1].lower()
        mime = IMAGE_MIMES.get(ext, mimetypes.guess_type(cover)[0] or 'application/octet-stream')
        return send_from_directory(COVER_DIR, os.path.basename(cover),
                                   mimetype=mime, max_age=3600, conditional=True)
    return 'not found', 404


@app.route('/image/<album_id>/<int:page>')
def serve_page_image(album_id, page):
    if not re.fullmatch(r'\d+', album_id) or page < 1:
        return 'invalid id', 400
    found = album_images(album_id)
    if not found:
        return 'not found', 404
    path, imgs = found
    if page > len(imgs):
        return 'not found', 404
    return serve_image_file(path, imgs[page - 1])


@app.route('/api/album/<album_id>')
def api_album(album_id):
    if not re.fullmatch(r'\d+', album_id):
        return jsonify(ok=False, msg='无效的漫画代码'), 400
    download_dir, _ = current_dirs()
    dir_name = find_album_dir(download_dir, album_id)
    if not dir_name:
        return jsonify(ok=False, msg='未找到该漫画的图片目录'), 404
    found = album_images(album_id)
    if not found:
        return jsonify(ok=False, msg='该漫画目录下没有图片'), 404
    _, imgs = found
    title = dir_name[len(album_id) + 3:] if dir_name.startswith(album_id + ' - ') else dir_name
    return jsonify(ok=True, id=album_id, title=title, pages=len(imgs))


def patch_jmcomic_dirname_limit(album_limit=60, photo_limit=40):
    """Windows 路径总长上限 260 字符。超长标题的本子（专辑名+章节名都带长副标题）
    会让建目录失败（WinError 3），jmcomic 自己只处理 Linux 的 errno 36。
    注册 advice 函数把目录名里的标题截断，从源头避免超长路径。"""
    import jmcomic
    cfg = jmcomic.JmModuleConfig
    cfg.AFIELD_ADVICE['name'] = lambda album: album.name[:album_limit]
    cfg.PFIELD_ADVICE['name'] = lambda photo: photo.name[:photo_limit]


def patch_img2pdf_tiny_page():
    """有的本子里混着 1x1 像素的占位 GIF，img2pdf 按像素算出的 PDF 页面
    小于 3pt 下限直接报错（Page size must be between 3 and 14400 PDF units）。
    合并前把这类超小图用 Pillow 放大成 60x60 的占位 PNG，其余图片保持原样。"""
    import os
    import shutil
    import tempfile
    from jmcomic import Img2pdfPlugin

    def safe_write_img_2_pdf(self, pdf_filepath, album, photo, encrypt):
        import img2pdf
        from PIL import Image

        if album is None:
            img_dir_ls = [self.option.decide_image_save_dir(photo)]
        else:
            img_dir_ls = [self.option.decide_image_save_dir(p) for p in album]

        img_path_ls = []
        for d in img_dir_ls:
            if os.path.isdir(d):
                img_path_ls += [os.path.join(d, fn) for fn in sorted(os.listdir(d))
                                if fn.lower().endswith(IMAGE_EXTS)]
        if not img_path_ls:
            self.log(f'所有文件夹都不存在图片，无法生成pdf：{img_dir_ls}', 'error')
            return img_path_ls, img_dir_ls

        tmpdir = tempfile.mkdtemp(prefix='jmfix_')
        fixed_ls = []
        try:
            for p in img_path_ls:
                p2 = p
                try:
                    with Image.open(p) as im:
                        w, h = im.size
                        dpi = im.info.get('dpi') or (96, 96)
                    units = min(w, h) * 72.0 / max(dpi)
                    if units < 3:
                        out = os.path.join(tmpdir, os.path.basename(p) + '.png')
                        with Image.open(p) as im:
                            scale = max(1, -(-60 // max(1, min(w, h))))
                            im.convert('RGB').resize(
                                (max(60, w * scale), max(60, h * scale)),
                                Image.NEAREST).save(out, dpi=(96, 96))
                        p2 = out
                        self.log(f'超小尺寸图片已转为占位图参与合并: {os.path.basename(p)}')
                except Exception:
                    pass
                fixed_ls.append(p2)

            with open(pdf_filepath, 'wb') as f:
                f.write(img2pdf.convert(fixed_ls))

            if encrypt:
                self.encrypt_pdf(pdf_filepath, encrypt)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return img_path_ls, img_dir_ls

    Img2pdfPlugin.write_img_2_pdf = safe_write_img_2_pdf


def _webp_bytes_to_png(data):
    """安卓系统自带的图片解码器（支持 webp）：任意图片字节 → PNG 字节，失败返回 None"""
    try:
        from android.graphics import BitmapFactory, Bitmap
        from java.io import ByteArrayOutputStream
        bmp = BitmapFactory.decodeByteArray(data, 0, len(data))
        if bmp is None:
            return None
        out = ByteArrayOutputStream()
        try:
            fmt = Bitmap.CompressFormat.PNG
        except AttributeError:
            from android.graphics.Bitmap import CompressFormat
            fmt = CompressFormat.PNG
        bmp.compress(fmt, 100, out)
        return out.toByteArray()
    except Exception:
        return None


def android_open_image_bytes(data):
    """让 Pillow 读任意图片字节（Pillow 缺 webp 时用系统解码器兜底）"""
    import io
    from PIL import Image
    try:
        return Image.open(io.BytesIO(data))
    except Exception:
        png = _webp_bytes_to_png(data)
        if png is not None:
            return Image.open(io.BytesIO(png))
        raise


def ensure_android_patches():
    """Chaquopy 的 Pillow 没有编译 webp 编解码器（解码和保存 .webp 都会失败）。
    1) open_image：Pillow 打不开的字节用系统 BitmapFactory 解码后转 PNG 再读；
    2) save_image：.webp 路径改为写入 PNG 字节（消费端按内容嗅探打开）。"""
    from jmcomic import JmImageTool

    if getattr(JmImageTool, '_android_patched', False):
        return
    JmImageTool._android_patched = True

    orig_open = JmImageTool.open_image.__func__

    def android_open_image(cls, fp):
        try:
            return orig_open(cls, fp)
        except Exception:
            if isinstance(fp, (bytes, bytearray)):
                png = _webp_bytes_to_png(bytes(fp))
                if png is not None:
                    return orig_open(cls, png)
            raise

    JmImageTool.open_image = classmethod(android_open_image)

    orig_save = JmImageTool.save_image.__func__

    def android_save_image(cls, image, filepath):
        if str(filepath).lower().endswith('.webp'):
            import io
            buf = io.BytesIO()
            image.save(buf, 'PNG')
            with open(filepath, 'wb') as f:
                f.write(buf.getvalue())
            return
        orig_save(cls, image, filepath)

    JmImageTool.save_image = classmethod(android_save_image)


def patch_android_worker():
    """安卓线程版专属补丁：协作式终止 + 用纯 Python 的 fpdf2 替代 img2pdf
    （pikepdf/curl_cffi 都没有 Android 版）"""
    import jmcomic
    from jmcomic import Img2pdfPlugin

    class JmStopDownload(Exception):
        pass

    # 每张图下载前检查停止标志
    downloader_cls = jmcomic.JmDownloader
    orig_download_image = downloader_cls.download_by_image_detail

    def stoppable_download(self, image):
        if android_stop.is_set():
            raise JmStopDownload()
        return orig_download_image(self, image)

    downloader_cls.download_by_image_detail = stoppable_download

    # fpdf2 版 PDF 合并：图片先经 Pillow 转 JPEG 再逐页写入
    def fpdf_write_img_2_pdf(self, pdf_filepath, album, photo, encrypt):
        from fpdf import FPDF
        from PIL import Image

        if album is None:
            img_dir_ls = [self.option.decide_image_save_dir(photo)]
        else:
            img_dir_ls = [self.option.decide_image_save_dir(p) for p in album]

        img_path_ls = []
        for d in img_dir_ls:
            if os.path.isdir(d):
                img_path_ls += [os.path.join(d, fn) for fn in sorted(os.listdir(d))
                                if fn.lower().endswith(IMAGE_EXTS)]
        if not img_path_ls:
            self.log(f'所有文件夹都不存在图片，无法生成pdf：{img_dir_ls}', 'error')
            return img_path_ls, img_dir_ls

        import tempfile
        tmpdir = tempfile.mkdtemp(prefix='jmf_')
        try:
            pages = []
            for i, p in enumerate(img_path_ls):
                out = os.path.join(tmpdir, f'{i}.jpg')
                with android_open_image_bytes(open(p, 'rb').read()) as im:
                    im.convert('RGB').save(out, 'JPEG', quality=88)
                with Image.open(out) as im:
                    pages.append((out, im.size))
            pdf = FPDF(unit='pt', format=(pages[0][1][0], pages[0][1][1]))
            pdf.set_auto_page_break(False)
            for out, (w, h) in pages:
                pdf.add_page(format=(w, h))
                pdf.image(out, x=0, y=0, w=w, h=h)
            pdf.output(pdf_filepath)
            if encrypt:
                self.encrypt_pdf(pdf_filepath, encrypt)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return img_path_ls, img_dir_ls

    Img2pdfPlugin.write_img_2_pdf = fpdf_write_img_2_pdf


def run_worker(album_id):
    if IS_ANDROID:
        ensure_android_patches()
    # Windows 中文区域默认 GBK，标题含韩文/日文时打印日志会触发 UnicodeEncodeError，
    # 强制 worker 的 stdout/stderr 走 UTF-8
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

    patch_jmcomic_dirname_limit()
    patch_img2pdf_tiny_page()
    if IS_ANDROID:
        patch_android_worker()

    import jmcomic
    option = jmcomic.create_option_by_file(OPTION_FILE)
    client = option.build_jm_client()
    album = client.get_album_detail(album_id)
    jmcomic.download_album(album_id, option)
    print(RESULT_PREFIX + json.dumps(
        {'id': album.album_id, 'title': album.name, 'pages': album.page_count,
         'tags': album.tags, 'authors': album.authors},
        ensure_ascii=False))


if __name__ == '__main__':
    if '--worker' in sys.argv:
        # 打包后的下载进程入口
        run_worker(sys.argv[sys.argv.index('--worker') + 1])
        sys.exit(0)

    port = 5000
    if '--port' in sys.argv:  # 5000 被其他程序占用时可用 --port 换端口
        port = int(sys.argv[sys.argv.index('--port') + 1])
    os.makedirs(DATA_DIR, exist_ok=True)
    save_config(load_config())  # 首次运行写入默认配置
    write_option_file()
    url = f'http://127.0.0.1:{port}'
    print(f'界面地址: {url}')
    print(f'数据目录: {DATA_DIR}')
    if '--no-browser' not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host='127.0.0.1', port=port, threaded=True)
