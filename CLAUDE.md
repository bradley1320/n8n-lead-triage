# n8n-lead-triage — working notes for Claude

Read `README.md` for what this is and `STATE.md` for where it is. This file is
only what is not obvious from the code. Keep it under 200 lines: past that,
adherence measurably drops.

## Environment
- Windows 11, PowerShell 5.1. `&&` is a parser error; use `;`.
- **uv only.** `uv run`, `uv add`, `uv sync`. Never bare `pip` or `python`.
- n8n runs in the `n8n-lead-triage` container (`docker compose up -d`).

## Traps
- **Git Bash rewrites container paths.** `docker exec ... --input=/workflows/x`
  becomes `C:/Program Files/Git/workflows/x`. Prefix `MSYS_NO_PATHCONV=1`, or
  run it from PowerShell.
- **Never hand-edit `workflows/lead-triage.json`.** It is generated; edit
  `build.py`, `js/*.js` or `triage.py` and run `uv run n8n-lead-triage build`.
  A test fails if the two differ.
- **Real settings never go into the committed file.** The owner's address,
  sheet id and credential ids belong in a `--local` build only
  (`workflows/_local/`, gitignored). `check` fails on them.
- **n8n's editor saves a text field only after it loses focus.** Clicking
  Save straight after typing saved the first letter of an allowed domain
  ("a"), which blocked every Claude call. Click elsewhere, then Save, then
  reload to confirm.
- **A credential save in the editor can leave its secret broken.** After
  the allowed-domain fix the Anthropic key tested "Unauthorized" and the
  owner had to paste it again. Re-run the credential test after any save.
- **The double-submit memory survives a re-import.** Use `send --fresh` for
  reruns; re-importing does not clear workflow static data.
- **n8n's Assistant keeps its own copy of an API key** ("n8n Assistant
  model") that cannot be deleted while assigned. It was disabled and its key
  overwritten with a dummy; do not re-enable it with the owner's key.
- **Credential secrets are the owner's to type.** Never paste or print an
  API key, client secret or token; list credentials by `id` and `name` only.

## Conventions
- Heavy deps are extras, imported inside the function that needs them.
- No versioned files or directories. No `_v2`, no `thing_final.py`. Edit the
  file; git has the history.
