#!/bin/bash
# Serves an EXISTING project (keeps what earlier recordings built). usage: ./serve.sh <project-name>
source "$(dirname "$0")/model.env"
WORK=${WORK:-/tmp/plovane-rec}; APP=$WORK/app; P=$WORK/$1
pkill -f "whiteboard.server --project" || true; sleep 0.5
cd $APP; nohup $WORK/venv/bin/python -m backend.whiteboard.server --project $P --port 8712 >> $WORK/server_$1.log 2>&1 < /dev/null &
disown
for i in $(seq 1 60); do curl -s -o /dev/null localhost:8712/healthz && break; sleep 0.25; done; echo "serving $P"
