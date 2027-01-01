# -*- coding: utf-8 -*-
"""功能抽查：漫画库/缩略图/PDF/设置/在线阅读接口/删除（Windows 构建机上运行）"""
import json, time, urllib.request, subprocess, sys, os

EXE = r'C:\JMComic-build\dist\JMComicTool.exe'
proc = subprocess.Popen([EXE, '--no-browser'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    base = 'http://127.0.0.1:5000'
    for _ in range(60):
        try:
            urllib.request.urlopen(base + '/', timeout=2); break
        except Exception:
            time.sleep(1)
    def req(path, data=None):
        r = urllib.request.Request(base + path, data=json.dumps(data).encode() if data else None,
                                   headers={'Content-Type': 'application/json'})
        try:
            return json.loads(urllib.request.urlopen(r, timeout=30).read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read().decode('utf-8', 'replace'))

    lib = req('/api/library')
    item = next((i for i in lib['items'] if i['id'] == '1477266'), None)
    assert item and item['has_pdf'] and item['has_images'], f'library item bad: {item}'
    print('library ok:', item['id'], item['pages'], 'pages,', item['size_mb'], 'MB, pdf:', item['has_pdf'])

    for p, ct in [('/thumb/1477266', 'image/'), ('/pdf/1477266.pdf', 'application/pdf'),
                  ('/image/1477266/1', 'image/'), ('/image/1477266/69', 'image/')]:
        r = urllib.request.urlopen(base + p, timeout=30)
        assert r.status == 200 and r.headers['Content-Type'].startswith(ct.rstrip('/')), (p, r.status, r.headers['Content-Type'])
        r.read()  # 读完并关闭响应，避免服务器端继续持有文件句柄
        r.close()
        print(p, '->', r.status, r.headers['Content-Type'])

    for p, code in [('/image/1477266/70', 404), ('/image/1477266/0', 400), ('/image/abc/1', 400)]:
        try:
            urllib.request.urlopen(base + p, timeout=10)
            raise AssertionError(f'{p} should fail with {code}')
        except urllib.error.HTTPError as e:
            assert e.code == code, (p, e.code)
        print(p, '->', code, 'ok')

    meta = req('/api/album/1477266')
    assert meta['ok'] and meta['pages'] == 69 and meta['title'], meta
    print('album meta ok:', meta['pages'], 'pages')

    hist = req('/api/history')
    h = next((r for r in hist['items'] if r['id'] == '1477266'), None)
    assert h and h['title'] and h['tags'] and h['authors'], h
    print('history ok:', h['id'], 'tags:', h['tags'][:3], 'authors:', h['authors'])

    hd = req('/api/history/delete', {'id': '1477266'})
    assert hd['ok'] and '1477266' in hd['removed'], hd
    hd2 = req('/api/history/delete', {'id': '1477266'})
    assert hd2['ok'], hd2  # 再删一次应成功且 removed 为空
    print('history delete ok')

    html = urllib.request.urlopen(base + '/', timeout=10).read().decode('utf-8')
    for token in ['privacyModal', 'backdrop-filter: blur', 'function startDownload',
                  'function askRead', 'function confirmRead',
                  'function openReader', 'id="aboutModal"']:
        assert token in html, f'HTML missing {token}'
    print('HTML tokens ok')

    s = req('/api/settings')
    assert os.path.isabs(s['download_dir']) and os.path.isabs(s['pdf_dir']), s
    print('settings ok:', s)

    # 删除（Windows 下新写入的文件可能被短暂占用，允许整体重试一次）
    d = req('/api/delete', {'id': '1477266'})
    if not d.get('ok'):
        time.sleep(3)
        d = req('/api/delete', {'id': '1477266'})
    assert d['ok'], d
    assert not d.get('failed'), d
    lib2 = req('/api/library')
    assert not any(i['id'] == '1477266' for i in lib2['items']), 'record still present'
    assert not os.path.exists(r'C:\JMComic-build\dist\data\pdf\1477266.pdf'), 'pdf still on disk'
    print('delete ok:', d['deleted'])
    print('FEATURES_TEST_PASSED')
finally:
    subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
