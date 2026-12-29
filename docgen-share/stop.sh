#!/usr/bin/env bash
# Stops only the shared copy and its ngrok link (pids written by start.sh).
SH=/home/vishnu/ai-projects-repo/igot-docgen-delievery-intelligent/docgen-share
for f in ngrok.pid server.pid; do [ -f "$SH/$f" ] && kill "$(cat "$SH/$f")" 2>/dev/null && echo "stopped $f"; rm -f "$SH/$f"; done
