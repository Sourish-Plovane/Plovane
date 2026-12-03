# Live demo recordings

Screen recordings of the live Plovane whiteboard (Sourish branch). The real Claude API is used and nothing is scripted or intercepted.
Needs `ANTHROPIC_API_KEY` in the session's environment variables.

Every recording uses the same window (1440×900 at 2×, encoded at 1920×1200, 60 fps). The cursor moves slowly, and each recording holds still for 2 s at the start and end.
Each run writes a `<name>_log.json` with timestamps and the token counts the app showed, for the speed report.

```bash
export WORK=/tmp/plovane-rec
./start.sh sentiment
node live.js 01_simple $WORK/sentiment build "Build a sentiment classifier that labels customer reviews as positive or negative."
python3 assemble.py $WORK/frames_01_simple 01_simple.mp4

./start.sh northstar
node live.js 02_complex $WORK/northstar build "Create a team of agents to build Northstar, an AI support assistant that learns from a company's docs, with ingestion, a vector database, retrieval, inference, fine-tuning, a model registry and an eval harness."
python3 assemble.py $WORK/frames_02_complex 02_complex.mp4
node live.js 02_complex_final $WORK/northstar final
python3 assemble.py $WORK/frames_02_complex_final 02_complex_final.mp4
```

For 01_simple, set `EXPLAIN` to a CSS selector for the block to zoom into. Pick it once the diagram exists.
