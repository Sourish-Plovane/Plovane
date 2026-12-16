<!--
Input: A Windows machine with nothing installed
Output: A running Plovane whiteboard, and the optional parts beside it
Processing: Copy-paste PowerShell runbook; every step is idempotent and safe to re-run
Changed by: Claude Code
Date: 2026-11-25
-->

# Run Plovane on Windows

PowerShell only. Run every block from the repository root unless a step says otherwise.
Each step is safe to run again, so a failed step can be retried without undoing anything.

The whiteboard needs **only `numpy` and `flask`**. The 1 GB model download is for the
recommendation library (`/rank`, `/palette`, `/insert`) and nothing else — skip step 5
unless you need those.

## 0. Check the tools (no install yet)

```powershell
py --version        # want 3.11 or newer
node --version      # want 20 or newer, desktop app only
git --version
```

Missing Python: install from [python.org](https://www.python.org/downloads/) with
**Add python.exe to PATH** ticked, then open a new terminal.

## 1. Get the code

```powershell
git clone https://github.com/Sourish-Plovane/Plovane.git
cd Plovane
```

Already cloned: `cd` to it and `git pull` instead.

## 2. Python environment

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

If PowerShell refuses `Activate.ps1`:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.\.venv\Scripts\Activate.ps1
```

Activate it again in every new terminal. The desktop app looks for `.venv` at the
repository root, so create it there and nowhere else.

## 3. Install (whiteboard only — fast, no model weights)

```powershell
pip install -e ".[dev,trace,agents]"
```

- `dev` → pytest
- `trace` → `/trace run <file>` line and branch coverage
- `agents` → the `anthropic` client, for agent chat and `/explain`

This also installs the `plovane` command. Check it:

```powershell
python -c "import backend.whiteboard.server; print('whiteboard imports ok')"
plovane --help
```

## 4. Run the whiteboard in a browser

```powershell
python -m backend.whiteboard.server --project .
```

Then open <http://127.0.0.1:8700/whiteboard>. `--project .` looks at Plovane itself;
point `--project` at any other folder to work on that project.

Check it from a second terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8700/healthz
```

Equivalent through the CLI, same server:

```powershell
plovane serve .
```

The first open runs `/project import` by itself and draws the folders and files.

## 5. Optional: the recommendation library (~1 GB, 10–20 min, needs ~4 GB RAM)

Only for `/rank`, `/palette`, `/insert` and the library panel. Needs a GitHub token that
can read the repository ([create one](https://github.com/settings/tokens)).

```powershell
pip install -e ".[neural,boost]" huggingface_hub "mcp>=1.2"
$env:GITHUB_TOKEN = [Net.NetworkCredential]::new('', (Read-Host "Paste GitHub token" -AsSecureString)).Password
python -m ml.serving.setup
```

Then, in its own terminal:

```powershell
python -m ml.serving.service.app      # http://127.0.0.1:8600
```

First request loads the models, about 10 seconds. Low-RAM machine:
`$env:PLOVANE_NO_CROSS_ENCODER = "1"` for faster, less accurate search.

## 6. Optional: desktop app (Electron window)

```powershell
cd frontend\desktop
npm install
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
npm start
cd ..\..
```

Clearing `ELECTRON_RUN_AS_NODE` matters in VS Code's terminal: it sets that variable, and
with it set no window opens. The app starts the whiteboard server itself, then asks which
folder to open. From a terminal instead: `plovane open --dir <project folder>`.

## 7. Optional: MCP server, so an AI agent drives the whiteboard

```powershell
claude mcp add plovane -- plovane mcp --dir <project folder> --agent claude
```

For Claude Desktop or Cursor, see `backend/mcp_server/README.md`. The agent gets 16 tools
grouped by noun, and its changes appear live in an open whiteboard.

## 8. Tests

```powershell
python -m pytest                                   # everything
python -m pytest backend/whiteboard/tests -q       # whiteboard only, no models needed
```

## Optional environment variables

| Variable | Effect | Set with |
|---|---|---|
| `ANTHROPIC_API_KEY` | Agent chat, `/explain`, AI wording of lines no rule covers | `$env:ANTHROPIC_API_KEY = "sk-..."` |
| `PLOVANE_PYTHON` | The Python the desktop app uses, if not `.venv` | `$env:PLOVANE_PYTHON = "C:\path\to\python.exe"` |
| `PLOVANE_NO_CROSS_ENCODER` | Lighter, faster, less accurate library search | `$env:PLOVANE_NO_CROSS_ENCODER = "1"` |

`$env:` settings last for that terminal only. To keep one:
`[Environment]::SetEnvironmentVariable('ANTHROPIC_API_KEY', 'sk-...', 'User')`, then open a
new terminal.

## When something goes wrong

| Symptom | Fix |
|---|---|
| `py` or `python` not found | Reinstall Python with **Add python.exe to PATH** ticked, then a new terminal |
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, once |
| `Port 8700 already serves another project` | Another whiteboard server is up: `Get-NetTCPConnection -LocalPort 8700 \| Select-Object OwningProcess`, then `Stop-Process -Id <pid>` |
| Desktop app opens no window | `Remove-Item Env:ELECTRON_RUN_AS_NODE`, then `npm start` again |
| `could not download ...` in step 5 | `GITHUB_TOKEN` missing, or it cannot read this repository |
| Board looks empty | Run `/project import` in the prompt box, or File → Import project |
| `/rank`, `/palette` or the library panel error out | Step 5 not done, or the API on port 8600 is not running |
| First library search takes ~10 s | Normal: the models load once |

## What not to touch

- `.plovane/` is local derived state (cache, undo history, logs) and is gitignored. Deleting
  it is safe: the board rebuilds from the `.plo` files.
- `whiteboard.plo` and any other `.plo` **is** the whiteboard. It is committed, and only the
  `/board` commands write it.
