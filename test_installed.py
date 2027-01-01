# -*- coding: utf-8 -*-
"""对安装版做最终验证：静默安装 -> 启动 -> e2e -> 阅读功能抽查"""
import subprocess, time, urllib.request, json, os, sys

SETUP = r'D:\JMComicTool-Setup\JMComicTool-Setup-1.4.0.exe'
EXE = r'D:\JMComicTool\JMComicTool.exe'
PY = r'C:\JMComic-build\venv\Scripts\python.exe'

r = subprocess.run([SETUP, '/SILENT', '/SUPPRESSMSGBOXES'], capture_output=True, timeout=300)
print('install rc =', r.returncode)
assert r.returncode == 0 and os.path.exists(EXE), 'install failed'

proc = subprocess.Popen([EXE, '--no-browser'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
rc = 1
try:
    for _ in range(60):
        try:
            urllib.request.urlopen('http://127.0.0.1:5000/', timeout=2); break
        except Exception:
            time.sleep(1)
    r1 = subprocess.run([PY, 'test_e2e.py'], cwd=r'C:\JMComic-build')
    print('installed e2e rc =', r1.returncode, flush=True)
    if r1.returncode == 0:
        base = 'http://127.0.0.1:5000'
        def req(path, data=None):
            rq = urllib.request.Request(base + path, data=json.dumps(data).encode() if data else None,
                                        headers={'Content-Type': 'application/json'})
            try:
                return json.loads(urllib.request.urlopen(rq, timeout=30).read())
            except urllib.error.HTTPError as e:
                return json.loads(e.read().decode('utf-8', 'replace'))
        lib = req('/api/library')
        item = next((i for i in lib['items'] if i['id'] == '1477266'), None)
        assert item and item['has_pdf'] and item['has_images'], item
        s = req('/api/settings')
        assert s['download_dir'].startswith('D:'), s
        meta = req('/api/album/1477266')
        assert meta['ok'] and meta['pages'] == 69, meta
        img = urllib.request.urlopen(base + '/image/1477266/1', timeout=30)
        assert img.headers['Content-Type'].startswith('image/')
        img.read(); img.close()
        # 页面内联脚本必须包含阅读功能（JS 语法错误回归检查）
        html = urllib.request.urlopen(base + '/', timeout=10).read().decode('utf-8')
        for token in ['function startDownload', 'function askRead', 'backdrop-filter: blur']:
            assert token in html, f'HTML missing {token}'
        print('installed library/settings/reader OK:', item['pages'], 'pages,', item['size_mb'], 'MB')
        print('INSTALLED_TEST_PASSED')
        rc = 0
finally:
    subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
sys.exit(rc)
