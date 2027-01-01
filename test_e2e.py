# -*- coding: utf-8 -*-
"""端到端测试: 通过 HTTP 接口走完整下载流程"""
import http.client
import json
import os
import sys

HOST = '127.0.0.1:5000'

# 1. 首页
c = http.client.HTTPConnection(HOST, timeout=10)
c.request('GET', '/')
r = c.getresponse()
r.read()
print('GET / ->', r.status)
assert r.status == 200

# 2. 提交任务
c = http.client.HTTPConnection(HOST, timeout=10)
c.request('POST', '/start', body=json.dumps({'album_id': '1477266'}),
          headers={'Content-Type': 'application/json'})
r = c.getresponse()
data = json.loads(r.read().decode('utf-8'))
print('POST /start ->', data)
assert data.get('ok'), data

# 3. 读取事件流直到 done
c = http.client.HTTPConnection(HOST, timeout=600)
c.request('GET', '/events')
r = c.getresponse()
done = None
buf = b''
while done is None:
    chunk = r.read1(4096)
    if not chunk:
        break
    buf += chunk
    while b'\n\n' in buf:
        event, buf = buf.split(b'\n\n', 1)
        for line in event.split(b'\n'):
            if line.startswith(b'event: done'):
                done = 'found'
            if line.startswith(b'data:') and done == 'found':
                done = json.loads(line[5:].decode('utf-8'))
print('done 事件 ->', done)
assert done and done.get('error') is None and not done.get('stopped'), done

# 4. 验证 PDF 文件（数据目录在安装目录下）
candidates = [
    r'C:\JMComic-build\dist\data\pdf\1477266.pdf',              # 构建目录测试版
    r'D:\JMComicTool\data\pdf\1477266.pdf',                       # 安装版
    os.path.join(os.environ['LOCALAPPDATA'], 'JMComicTool', 'pdf', '1477266.pdf'),
]
pdf = next(p for p in candidates if os.path.exists(p))
size = os.path.getsize(pdf)
print('PDF:', pdf, f'{size/1024/1024:.1f} MB')
assert size > 100 * 1024 * 1024

print('E2E_TEST_PASSED')
