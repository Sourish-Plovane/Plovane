#!/bin/bash
# Starts the LIVE Plovane whiteboard (Sourish branch) on a fresh empty project. Real Claude API only:
# ANTHROPIC_API_KEY must be set in the environment. No stand-ins, nothing intercepted.
# usage: ./start.sh <project-name>
set -e
source "$(dirname "$0")/model.env"
WORK=${WORK:-/tmp/plovane-rec}; APP=$WORK/app; P=$WORK/$1
mkdir -p $WORK
if [ ! -d $APP ]; then git -C "$(dirname "$0")/.." fetch -q origin Sourish && git -C "$(dirname "$0")/.." worktree add -q --detach $APP origin/Sourish; fi
[ -d $WORK/venv ] || { python3 -m venv $WORK/venv && $WORK/venv/bin/pip -q install flask numpy more-itertools boltons toolz; }
pkill -f "whiteboard.server --project" || true; sleep 0.5
rm -rf $P && mkdir -p $P && (cd $P && git init -q && echo "# $1" > README.md && git add -A && git -c user.email=demo@example.com -c user.name=demo commit -qm init)
cd $APP; nohup $WORK/venv/bin/python -m backend.whiteboard.server --project $P --port 8712 > $WORK/server_$1.log 2>&1 < /dev/null &
disown
for i in $(seq 1 60); do curl -s -o /dev/null localhost:8712/healthz && break; sleep 0.25; done
echo "live server for $P (ANTHROPIC_API_KEY set: $([ -n "$ANTHROPIC_API_KEY" ] && echo yes || echo NO))"
