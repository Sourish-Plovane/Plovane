#!/bin/bash
# usage: take.sh <recording-name> <project> "<prompt>" [tries]  - retries only when the live planner returned no valid plan; failed attempts' logs are kept.
source "$(dirname "$0")/model.env"; export WORK=${WORK:-/tmp/plovane-rec}; mkdir -p $WORK/failed
for i in $(seq 1 ${4:-4}); do
  rm -rf $WORK/profile_$2; "$(dirname "$0")/start.sh" $2 >/dev/null
  PROFILE=$WORK/profile_$2 timeout 1200 node "$(dirname "$0")/live.js" $1 $WORK/$2 build "$3" 2>&1 | grep -v "^PAGEERR" | grep -v "^ " | tail -8
  grep -q 'plan approved' $WORK/$1_log.json && exit 0
  mv $WORK/$1_log.json $WORK/failed/$1_attempt_$(date +%H%M%S).json
done; exit 1
