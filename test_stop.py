# -*- coding: utf-8 -*-
"""终止功能测试: 启动任务后立刻终止"""
import http.client
import json
import time

HOST = '127.0.0.1:5000'

def req(method, path, body=None):
    c = http.client.HTTPConnection(HOST, timeout=30)
    headers = {}
    if body:
        body = json.dumps(body)
        headers['Content-Type'] = 'application/json'
    c.request(method, path, body=body, headers=headers)
    r = c.getresponse()
    raw = r.read().decode('utf-8', 'replace')
    c.close()
    try:
        return r.status, json.loads(raw)
    except Exception:
        return r.status, raw

print('start ->', req('POST', '/start', {'album_id': '1477266'}))
time.sleep(1.0)
print('stop  ->', req('POST', '/stop'))

# 读取事件流直到 done
c = http.client.HTTPConnection(HOST, timeout=120)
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
print('done  ->', done)
assert done and done.get('stopped') is True, done
print('STOP_TEST_PASSED')
