#!/usr/bin/env bash
# JMComic 爬取工具一键启动脚本
cd "$(dirname "$0")"
exec .venv/bin/python gui.py "$@"
