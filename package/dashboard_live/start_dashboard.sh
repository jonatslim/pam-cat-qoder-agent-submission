#!/bin/sh
# Start the P178 dashboard in the background (pid file, log). Safe to re-run.
cd "$(dirname "$0")" || exit 1
mkdir -p data
if [ -f data/server.pid ] && kill -0 "$(cat data/server.pid)" 2>/dev/null; then
  echo "already running pid $(cat data/server.pid)"; exit 0
fi
PORT=$(python3 -c "import json;print(json.load(open('config.json'))['port'])")
nohup python3 server.py >> data/server.log 2>&1 &
echo $! > data/server.pid
echo "started pid $! -> http://127.0.0.1:$PORT"
