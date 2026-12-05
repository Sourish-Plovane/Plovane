# Plovane: film script v4 (as built)

96.7 s, cut to Launch Day (123 BPM). Every scene lands on the music's bars, and the drop hits on "Meet Plovane".
Style: minimal, a flowing 3D camera (push in, pull out, fly through), no glitch effects, no shake. Numbers marked * are illustrative.

---

## Act 1: The loop (0–12 s)
A dark room at night, lit by one yellow desk lamp and a monitor. Gloomy. Low drone, a muffled heartbeat on the music's beat.

| Time | Picture | Text | Camera |
|---|---|---|---|
| 0–2.4 | The monitor shows `refunds/client.py`; red squiggles appear on the code; the AI chat says "Done! Refunds are in. 14 files changed." | (none) | Slow dolly in |
| 2.4–4.9 | **fix this** is typed. AI: "Fixed it! I updated 6 files." New errors: 500 on POST /refunds, test_refund_partial failed | | Dolly in |
| 4.9–7.4 | **fix it**. AI: "Done. It should work now." More errors: KeyError, test_retry timeout | | Dolly in |
| 7.4–9.0 | **fix that**. AI: "Sorry, I couldn't fix this. The tests still fail." | | Hold |
| 9.0–12.0 | The token counter on screen races to **1,042,880 tokens*** and turns red | **1,042,880 tokens. Still broken.** | Push into the counter, ease back |

## Act 2: The light comes on (12–16 s)
| Time | Picture | Text | Camera |
|---|---|---|---|
| 11.6–12.8 | The screen goes black (a deep soft thud) | | Hold |
| 12.8–14.6 | Plovane boots **on the monitor**: the logo assembles on the screen. The screen's light comes on and the room warms out of the gloom into soft daylight. | **Meet Plovane.** (on the screen; the music drops) | Hold, then lean in |
| 14.6–16.0 | The screen grows until it fills the frame | | Fly through the screen |

## Act 3: How it works (16–69.5 s)
| Time | Part | Picture | Text |
|---|---|---|---|
| 16–22 | **Connect** | `claude mcp add plovane` → ✓ connected; permissions: read and write, read only, blocked, needs approval | One command. Plovane is in your agent. / You decide what it can touch. |
| 22–26.8 | **Build** | A real laptop in a bright room; push into its screen | Watch every piece come together. |
| 26.8–31.8 | **Build and verify** | Agents (claude, reviewer, test-writer) write their files live; `test_billing.py` lifts out | Built. Reviewed. Tested. |
| 31.8–36.2 | **Protect** | Every connection draws; a scan finds an exposed key; the fix lands | Every connection, clear. / Every secret, safe. |
| 36.2–44.2 | **Reuse** | The agent runs `/suggest refunds`. The Plovane library searches **Hugging Face** and **GitHub**. Two verified blocks snap into the file. Tokens 18,400 → 9,600*; the savings curve compounds. | Before it writes, your agent asks Plovane. / Open-source code that already works. / Every reuse saves tokens. And it compounds. |
| 44.2–51.9 | **Save (the tree)** | "Save these to your library?" → Save. The card becomes a seed and falls; a tree grows with the saved blocks as its leaves; projects use 100% → 62% → 41% of the tokens* | Save what works. / Your library grows with every build. / Each project starts further ahead. |
| 51.9–59.5 | **Map** (Atlas) | Atlas applies a library template; it renames, adds the ledger, fills slots with verified code; Payments turns amber → blue → green; a metric and a progress bar come in from the library | Atlas draws the whiteboard for you. / Then makes it yours. / Colors follow your code. / Needs a metric? Atlas pulls one in. |
| 59.5–69.5 | **Understand** | The board separates into the app's overlays (API endpoints, Agent access, Test health, Cyber security); the refunds call fails red; the file opens in plain English | It maps everything. / Every overlay. Every signal. / See what it does. / Down to every line. |

## Act 4: The dream (69.5–96.7 s)
| Time | Picture | Text |
|---|---|---|
| 69.5–73.2 | Hundreds of projects stream past | (none) |
| 73.2–85 | ANYTHING; one big project grows | Whatever you imagine. / And when it grows… dozens of agents, hundreds of folders, still reliable, easy to maintain. |
| 85–93 | It splits into parts, each shared with a teammate, then joins | Share each part, anywhere. / Understood by everyone. |
| 93–96.7 | Logo; final hit | **Plovane** / Know what your AI built. |
