#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ -f data/server.pid ] && kill -0 "$(cat data/server.pid)" 2>/dev/null; then
  kill "$(cat data/server.pid)" && echo "stopped"; rm -f data/server.pid
else echo "not running"; rm -f data/server.pid; fi
