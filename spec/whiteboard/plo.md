# The .plo language (plo 2)

A `.plo` file is a whiteboard written as text, in words that read close to
English. Plovane saves every whiteboard as one. It rebuilds the board when the
file changes, for example after `git pull`, a teammate's edit or your own.
Atlas, Plovane's whiteboard AI, writes this language to do these things:
- draw;
- pick what each person sees;
- show what is happening while AI agents work.

```
plo 2
# Comments start with #.
check test_health
block api service "Orders API" at 80,80 size 200x100
widget progress train "Training" on api {
  track task "train"
  if task.status is "failed" { color red }
  otherwise if percent is at least 90 { color green }
}
```

The first line is always `plo 2`. After it, each statement goes on its own
line. Several can share a line if `;` separates them. A full example is in
[whiteboard.plo](whiteboard.plo).

The language has no `/` commands and no `--flags`. A setting is a name followed
by its value: `grid 20 snap on`, `style db fill "#E6F4EA"`.

The JSON `.plo` files from before this language no longer open. Convert each one
once with `python -m backend.whiteboard.plo upgrade FILE.plo`. The original is
kept in the project's `.plovane/plo-v1/` folder.

## Four kinds of line

| Line | Example | What it does |
|---|---|---|
| A statement | `block api service "Orders API"` | One of the statements below |
| A command | `theme dark`, `style db fill red` | Any Plovane command, without the `/`, with settings as `name value` |
| A sketch | `service api; database db` / `api -> db "reads"` | Boxes and arrows by name, laid out for you |
| An `if` | `if widget.train.percent is above 50 { … }` | Runs now (only when Atlas runs .plo, never in a file) |

In the chat, Atlas runs .plo text with the `/plo run` command:
- `/plo check` reads text and reports the first mistake;
- `/plo show` prints the current whiteboard as .plo.

## The board

| Statement | Meaning |
|---|---|
| `about "A small shop backend"` | What the project is |
| `theme dark` | Light or dark |
| `grid 20 snap on` | Grid size and snapping |
| `layer N "Name" zoom A-B [show "kind,kind"]` | A zoom layer; `remove layer N` takes one away |
| `preset NAME color red fill-color "#FDECEA"` | How a kind of block looks |
| `template NAME [about "…"] blocks [json] arrows [json]` | A reusable group of blocks |

## The drawing

| Statement | Meaning |
|---|---|
| `block ID KIND "Name" [layer N] [at X,Y] [size WxH] [parent ID] [path "p"] [symbol "s"] [preset P] [status S] [style {json}] [meta {json}]` | One block, exactly |
| `arrow ID FROM -> TO [TYPE] [endpoint "svc:GET /x"] [status S] [style {json}] [meta {json}]` | One arrow; `TYPE` is calls, imports, api, database, … |
| `endpoint "svc:METHOD /path" [status S] [handler "h"] [request {json}] [response {json}] [mock {json}] [last-test {json}]` | One API endpoint on a service block |
| `agent NAME block ID [grants [json]] [regions [json]]` | An agent and its access; only `whiteboard.plo` holds these |

Names can be written without quotes when they are one word of letters, digits,
`_ - . / @`. Anything else goes in double quotes.

## Bases, overlays and setups

Three words describe what a person sees:

- **A base** is the sheet itself: which diagram is drawn on top and what goes
  under it.
- **An overlay** is a filter on a base. It shows one aspect of the code, such as
  security, tests or requests. A *focused* overlay shows only what it is about;
  the rest fades.
- **A setup** is a premade combination: a base, the overlays on it, which of them
  are focused, and how far in to start.

### Bases

```
base payments_flow "How a payment works" top flow bottom parts about "Only what a payment touches." hide kind is "folder"
```

- `top flow` draws the diagram of the parts and what talks to what. Click an
  arrow to see the steps and layers it goes through. `top none` leaves it out.
- `bottom parts` says what each file does. `bottom folders` lists the folders and
  files. `bottom none` leaves the bottom empty.
- `hide CONDITION` leaves out every block the condition holds for.
- `about "…"` describes the base.

Three bases are built in. A file can replace one by using the same id.

| Base | Shows |
|---|---|
| `code` | How the code works: the diagram on top, and what each file does under it |
| `overview` | Only the diagram |
| `files` | The folders and files |

### Overlays

`check NAME` puts a built-in check on the board. Boards start with no checks.
`check cyber_security` brings in every check in that group. The built-in checks
are listed in the whiteboard's Overlays menu.

An `overlay` colours blocks and arrows by rules:

```
overlay slow_calls "Slow API calls" {
  on arrow if live.ms is above 800 { color orange; badge "slow" }
  on block {
    if test.status is "failing" { color red }
    otherwise if test.status is "untested" { color orange; message "no tests" }
    otherwise { color green }
  }
}
```

- `on block` and `on arrow` say what a rule paints.
- Inside `{ }`, write `if`, then any number of `otherwise if`, then `otherwise`.
  The first branch that holds wins.
- A rule can set `color` (red, orange, blue, green, purple or gray), `badge "text"`
  and `message "text"`. A message may include facts, for example `"{live.status}"`.
- These optional settings go on the overlay line: `by WHO` (saved files keep the
  author), `channel C`, `priority N`, `appearance {json}` and `style {json}`.
- Any other overlay is written exactly as `overlay ID data {json}`.

Block facts: `kind`, `name`, `path`, `status`, `language`, `code.calls`,
`code.imports`, `code.handles_errors`, `code.todos`, `change.by`, `test.status`,
`log.count`, `live.agent`, and `premade.<check>`.

Arrow facts: `type`, `status`, `label`, `source.kind`, `target.kind`, `live.ok`,
`live.status`, `live.fails`, `live.count` and `live.ms`.

### Setups

```
setup qa_review "QA review" base code overlays test_health, failing_calls focus failing_calls level 2
```

- `setup ID "Label"` names it.
- `base B` is the sheet.
- `overlays a, b` lists the overlays it shows. They can be built-in checks.
- `focus a` lists the overlays to focus on.
- `level N` is the zoom level to start at.
- `about "…"` describes the setup.

These setups are built in: `developer`, `security`, `reviewer`, `newcomer` and
`product`. In the chat, Atlas asks questions to put one together for you. It
starts with "What is your role?", then asks a follow-up and how much detail you
want. Each question has options, and you can also type your own answer.

### Roles

`role ID "Label" [level N] [overlays a, b]` saves a set of overlays as a role. It is
the older, simpler form of a setup. `role ID data {json}` writes any role exactly.
`remove role ID` takes one away.

## Linking files

```
link "security.plo"
```

`link` pulls another `.plo` file into this one. The linked file's overlays,
checks, roles, bases, setups, widgets and reactions join the board. Blocks and
arrows stay in each board's own file. When the board is saved, a link stays a
`link` line, and what came from the file is not copied in. The commands are:
- `/plo link FILE` links a file;
- `/plo unlink FILE` unlinks it and removes everything it brought;
- `/plo links` lists the linked files.

## Widgets: showing what the AI is doing

```
widget KIND ID ["Label"] [on BLOCK] [color C] [value N] [max N] [unit "u"]
       [state S] [text "t"] [icon "i"] [items [...]] [pulse] [by WHO] {
  track task "NAME"      # or: track agent "NAME"
  if CONDITION { SETTINGS } otherwise if CONDITION { SETTINGS } otherwise { SETTINGS }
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
| `chart` | A `style line`, `area`, `bar` or `pie` chart of `points`, with optional `labels` |
| `animation` | A block or arrow that moves (usually written with `animate`, below) |

- `on BLOCK` attaches the widget to a block. Widgets without one sit in the
  board's widget column.
- `color` is one of red, orange, yellow, green, teal, blue, purple or gray.
- `track task "train"` takes the value, state and text from a task.
  `track agent "builder"` follows an agent: whether it is working, and what it is
  doing.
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

| Statement | Effect |
|---|---|
| `set ID value 40 text "epoch 4"` | Change any setting |
| `set ID item "tests" done` | Tick a checklist item |
| `log ID "tests passed"` | Add a line to a log |
| `remove widget ID` | Take it off the board |

Anyone may set live values. This is how an agent reports its progress.

### Charts

```
widget chart loss "Training loss" style line points [2.3, 1.9, 1.4] color blue
widget chart langs "Code by language" style pie labels ["Python", "TypeScript"] points [70, 30]
set loss point 1.1        # adds a point at the end (the last 200 are kept)
```

`line` and `area` draw points left to right. `bar` and `pie` take one label per
point. A chart's `value` is its newest point, so rules and reactions can read
`widget.loss.value`.

## Animation

```
animate BLOCK EFFECT [for N seconds | forever] [color C]
animate BLOCK -> BLOCK EFFECT [for N seconds] [color C]
stop animating BLOCK            # or: stop animating A -> B
```

| Effect | On a block | On an arrow |
|---|---|---|
| `pulse` | Grows and shrinks | Thickens and thins |
| `glow` | A coloured halo that breathes | Thickens and thins |
| `shake` | Shakes side to side | — |
| `bounce` | Hops up and down | — |
| `spin` | Turns round | — |
| `blink` | Fades in and out | Fades in and out |
| `flow` | — | Dashes run along it, showing data moving |

An animation with `for N seconds` stops by itself. One without runs until
`stop animating`. Animations are allowed in reactions, so the board can react to
what happens:

```
when trained if widget.train.percent >= 100 {
  animate model bounce for 3 seconds
  animate api -> model flow for 10 seconds
}
```

People who turn on "reduce motion" see a steady outline instead of movement.

While an agent works, the board also shows a status light on that agent's block
on its own, saying what it is doing.

## Logic: reactions and asking agents

```
when trained if task.train.status is "done" {
  set plan item "evaluate" doing
  ask trainer "Training finished: run the evaluation and report the score in the score widget"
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

| Write | Means |
|---|---|
| `state is "working"` | equal (a single word may skip the quotes: `state is working`) |
| `state is not "failed"` | not equal |
| `percent is above 50`, `percent is below 10` | greater than, less than |
| `percent is at least 90`, `percent is at most 20` | greater or equal, less or equal |
| `state is one of [working, waiting]` | in a list (`is not one of` for not in) |
| `agent.doing is set` | the fact has a value (`is not set`: it has none) |
| `code.calls contains "execute"` | a list or text contains the value |
| `path matches "src/*"`, `code.text regex "TODO"` | a pattern, a regular expression |
| `not code.handles_errors`, `live.ok` | a bare fact means it is true |
| `always` | always holds |

Join conditions with `and`, `or`, `not` and `( )`. The symbols `=`, `!=`, `>`,
`>=`, `<`, `<=` and `in` are read too, but Plovane writes the words.

## What a file may hold

A `.plo` file that someone sends you can only change the drawing and what people
see. It may hold:
- statements;
- links;
- board commands: theme, grid, presets, templates, style, place and size;
- sketch lines.

It may never hold any of these:
- commands that change project files;
- `ask`;
- `set`;
- `if`.

Loading is all or nothing. The first bad line stops the load and names that line.
