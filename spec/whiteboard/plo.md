# The .plo language (plo 2)

A `.plo` file is a whiteboard written as text. Plovane saves every whiteboard
as one, rebuilds the board when the file changes (`git pull`, a teammate, a
hand edit), and Atlas — Plovane's whiteboard AI — writes this language to draw,
add checks and show what is happening while AI agents work.

```
plo 2
# Comments start with #.
check test_health
block api service "Orders API" at 80,80 size 200x100
widget progress train "Training" on api {
  track task "train"
  if task.status = "failed" { color red }
}
```

The first line is always `plo 2`. After it, each statement sits on its own line,
or several sit on one line separated by `;`. A full example is in
[whiteboard.plo](whiteboard.plo).

The JSON `.plo` files from before this language no longer open. Convert them once
with `python -m backend.whiteboard.plo upgrade FILE.plo`, which keeps the
original in the project's `.plovane/plo-v1/` folder.

## Four kinds of line

| Line | Example | What it does |
|---|---|---|
| A statement | `block api service "Orders API"` | One of the statements below |
| A command | `/theme dark` or `theme dark` | Any Plovane command; the `/` may be left out |
| A sketch | `service api; database db` / `api -> db "reads"` | Boxes and arrows by name, laid out for you |
| An `if` | `if widget.train.percent > 50 { … }` | Runs now (only in `/plo run`, never in a file) |

Atlas runs .plo text with `/plo run`, which can be followed by several lines.
`/plo check` reads text and reports the first mistake. `/plo show` prints the
current whiteboard as .plo.

## The drawing

| Statement | Meaning |
|---|---|
| `block ID KIND "Name" [layer N] [at X,Y] [size WxH] [parent ID] [path "p"] [symbol "s"] [preset P] [status S] [style {json}] [meta {json}]` | One block, exactly |
| `arrow ID FROM -> TO [TYPE] [endpoint "svc:GET /x"] [status S] [style {json}] [meta {json}]` | One arrow; `TYPE` is calls, imports, api, database, … |
| `endpoint "svc:METHOD /path" [status S] [handler "h"] [request {json}] [response {json}] [mock {json}] [last-test {json}]` | One API endpoint on a service block |
| `layer N "Name" zoom A-B [show "kind,kind"]` | A zoom layer |
| `agent NAME block ID [grants [json]] [regions [json]]` | An agent and its access; only `whiteboard.plo` holds these |

Names can be written without quotes when they are one word of letters, digits,
`_ - . / @`. Anything else goes in double quotes.

## Checks and overlays

`check NAME` puts a built-in check on the board. Boards start with no checks.
Putting `check cyber_security` on a board brings in every check in that group.
`/overlay template list` lists the built-in checks.

An `overlay` colours blocks and arrows by rules:

```
overlay slow_calls "Slow API calls" {
  on arrow if live.ms > 800 { color orange; badge "slow" }
  on block {
    if test.status = "failing" { color red }
    elif test.status = "untested" { color orange; message "no tests" }
    else { color green }
  }
}
```

- `on block` and `on arrow` say what a rule paints.
- Write `if`, `elif` and `else` chains inside `{ }`. The first branch that holds wins.
- A rule can set `color` (red, orange, blue, green, purple or gray), `badge "text"`
  and `message "text"`. A message may include facts, for example `"{live.status}"`.
- Optional settings on the overlay line: `by WHO` (saved files keep the author),
  `channel C`, `priority N`, `appearance {json}` and `style {json}`.
- Any other overlay is written exactly as `overlay ID data {json}`.

Block facts: `kind`, `name`, `path`, `status`, `language`, `code.calls`,
`code.imports`, `code.handles_errors`, `code.todos`, `change.by`, `test.status`,
`log.count`, `live.agent`, and `premade.<check>`.

Arrow facts: `type`, `status`, `label`, `source.kind`, `target.kind`, `live.ok`,
`live.status`, `live.fails`, `live.count` and `live.ms`.

## Roles

`role ID "Label" [level N] [overlays a, b]` saves a set of overlays as a role.
`role ID data {json}` writes any role exactly. `role remove ID` takes a
built-in role away.

## Widgets: showing what the AI is doing

```
widget KIND ID ["Label"] [on BLOCK] [color C] [value N] [max N] [unit "u"]
       [state S] [text "t"] [icon "i"] [items [...]] [pulse] [by WHO] {
  track task "NAME"      # or: track agent "NAME"
  if CONDITION { SETTINGS } elif CONDITION { SETTINGS } else { SETTINGS }
}
```

| Kind | Shows |
|---|---|
| `progress` | A bar: `value` of `max` (a GPU run, files written, tests passed) |
| `status` | A light that is idle, working, waiting, done or failed, with a line of `text` |
| `checklist` | A plan: `items` that are todo, doing, done or failed |
| `metric` | One number with a `unit` and a sparkline of its recent values (tokens, cost, GPU memory) |
| `timer` | Time so far, and time left when it tracks a task |
| `log` | The last lines something wrote |
| `note` | A callout with `text` |
| `highlight` | A glow on its block; `pulse` makes it beat |

- `on BLOCK` attaches the widget to a block. Widgets without one sit in the
  board's top strip.
- `color` is one of red, orange, yellow, green, teal, blue, purple or gray.
- `track task "train"` takes the value, state and text from a task (`/task start`,
  `/task update`). `track agent "builder"` follows an agent: whether it is working,
  and what it is doing.
- Each widget's rules run in order. Every rule that holds changes what the widget
  shows.

What each widget shows is built up in this order:
1. its definition;
2. what it tracks;
3. its live values;
4. its rules.

Widget facts:
- `value`, `max`, `percent`, `state` and `text`;
- `items.done`, `items.total` and `items.failed`;
- `task.status`, `task.progress`, `task.left`, `task.message` and `task.overdue`;
- `agent.state`, `agent.working`, `agent.doing` and `agent.file`.

Live values change often, so they are kept beside the board in
`.plovane/widgets.json` rather than in the file:

| Statement | Command | Effect |
|---|---|---|
| `set ID value 40 text "epoch 4"` | `/widget set ID --value 40 --text "epoch 4"` | Change any setting |
| `set ID item "tests" done` | `/widget set ID --item tests --item-state done` | Tick a checklist item |
| `log ID "tests passed"` | `/widget log ID tests passed` | Add a line to a log |
| `remove widget ID` | `/widget remove ID` | Take it off the board |

Anyone may set live values. This is how an agent reports its progress.

While an agent works, the board also shows a status light on that agent's block
on its own, saying what it is doing.

## Logic: reactions and asking agents

```
when trained if task.train.status = "done" {
  set plan item "evaluate" doing
  ask trainer "Training finished: run the evaluation and report the score with /widget set score --value N"
}
```

- `when ID if CONDITION { … }` is a reaction. It runs once each time its condition
  becomes true. A reaction may only do these things:
  - set, log, put or remove widgets;
  - `ask` agents;
  - switch overlays on or off;
  - update tasks.
- `ask AGENT "prompt"` slips a prompt into an agent's chat. If the agent is busy,
  the prompt waits until it finishes. Only people and Atlas can ask. Atlas uses
  this to have an agent report its progress into a widget.
- `remove when ID` deletes a reaction.
- Reactions and `if` use board-wide facts: `task.NAME.*`, `widget.ID.*` and
  `agent.NAME.*`. A name in a fact is written in lower case, with `_` in place of
  any other characters, so the task "GPU train" is `task.gpu_train.status`.

## Conditions

- A comparison is a fact, an operator, then a value: `live.fails > 0`.
- The operators are `=`, `!=`, `>`, `>=`, `<`, `<=`, `in [a, b]`, `contains`,
  `matches` (a pattern like `src/*`) and `regex`. `FACT exists` checks that a
  fact has a value.
- Join comparisons with `and`, `or`, `not` and `( )`.
- A bare fact means it is true: `not code.handles_errors`.
- On the right, text goes in quotes. A single word may be written without them:
  `state = working`.

## What a file may hold

A `.plo` file that someone sends you can only change the drawing. It may hold:
- statements;
- board commands: theme, grid, `project describe`, presets, templates, style,
  place and size;
- sketch lines.

It may never hold any of these:
- commands that change project files;
- `ask`;
- `set`;
- `if`.

Loading is all or nothing. The first bad line stops the load and names that line.
