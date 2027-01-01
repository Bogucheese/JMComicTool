# -*- coding: utf-8 -*-
"""安卓独立版启动器：由 Java 侧调用 start(data_dir)，拉起 Flask 界面服务"""
import os
import sys
import threading

_started = False


def start(data_dir):
    global _started
    if _started:
        return
    os.environ['JM_ANDROID'] = '1'
    os.environ['JMDATA_DIR'] = data_dir
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    sys.argv = ['jmtool.py', '--no-browser']

    import jmtool
    jmtool.ensure_android_patches()
    threading.Thread(
        target=lambda: jmtool.app.run(host='127.0.0.1', port=5000, threaded=True),
        daemon=True).start()
    _started = True
