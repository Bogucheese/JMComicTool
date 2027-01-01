# -*- coding: utf-8 -*-
"""启动 dist exe 并依次运行 e2e / features / stop 测试（Windows 构建机上运行）"""
import subprocess, time, urllib.request, json, sys, os

EXE = r'C:\JMComic-build\dist\JMComicTool.exe'
PY = r'C:\JMComic-build\venv\Scripts\python.exe'
proc = subprocess.Popen([EXE, '--no-browser'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
rc = 1
try:
    ok = False
    for _ in range(60):
        try:
            urllib.request.urlopen('http://127.0.0.1:5000/', timeout=2); ok = True; break
        except Exception:
            time.sleep(1)
    assert ok, 'server did not start'
    # 确认监听 5000 的确实是本次启动的 dist 实例，防止连到其他旧进程
    cfg = json.loads(urllib.request.urlopen('http://127.0.0.1:5000/api/settings', timeout=5).read())
    assert cfg['download_dir'].startswith(r'C:\JMComic-build\dist'), f'port 5000 occupied by another instance: {cfg}'
    print('=== server up, running test_e2e ===', flush=True)
    r1 = subprocess.run([PY, 'test_e2e.py'], cwd=r'C:\JMComic-build')
    print('e2e rc =', r1.returncode, flush=True)
    if r1.returncode == 0:
        print('=== running test_features ===', flush=True)
        r2 = subprocess.run([PY, 'test_features.py'], cwd=r'C:\JMComic-build')
        print('features rc =', r2.returncode, flush=True)
        if r2.returncode == 0:
            print('=== running test_stop ===', flush=True)
            r3 = subprocess.run([PY, 'test_stop.py'], cwd=r'C:\JMComic-build')
            print('stop rc =', r3.returncode, flush=True)
            rc = r3.returncode
        else:
            rc = r2.returncode
    else:
        rc = r1.returncode
finally:
    subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
print('ALL_TESTS_RC=', rc, flush=True)
sys.exit(rc)
