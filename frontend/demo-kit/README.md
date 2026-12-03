# Demo kit

A standalone, no-backend demo of the Plovane whiteboard with a polished, Apple-style light theme.

## Run it

```bash
python3 -m http.server 8000
```

Then open http://localhost:8000/ (it redirects to `frontend/whiteboard/index.html`).
Opening the HTML file straight from disk also works; the embedded CLI panel then keeps its own copy of the board.

## What is in here

| File | Does |
|---|---|
| `fixtures.js` | Replies recorded from the real whiteboard server on a sample project (`nebula-pay`). |
| `mock-api.js` | Answers every `/api/v1/whiteboard/*` call in the browser: replays the fixtures and applies `/block add`, `/connect`, `/sketch`, `/block rename`, `/block delete`, undo/redo, plain-English prompts and agent chat to an in-memory board. |
| `refine.css` | Polish on top of the app's own light theme: system font, frosted bars, hairline borders, soft shadows, quieter tiles, a gentle animation for new blocks. |


Nothing here talks to a server, and nothing is written to disk.
