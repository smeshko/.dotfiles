# auto-name

A herdr plugin that names tabs and panes after what they run and keeps the names current.

## What it names

- **Agent pane**: a label Claude Haiku writes from the agent's session title, e.g. `Docentic Firebase backend migration` becomes `migration-plan`. See [Model labels](#model-labels). A generic or empty title becomes `claude · <folder>`, or just the folder when that is too long.
- **Pi pane**: pi titles its terminal `π - <folder>`, so it is named `pi · <folder>` (or the folder) until the session is named with `/name`; then the session name is used like any other title.
- **Shell pane running a command**: the command without its flags, e.g. `nvim plan.md`, `npm dev`, `http.server`, `build.py`, `ssh prod`.
- **Idle shell**: its folder name, or `~` for home.
- **Tab**: the name of its first pane in layout order.

Labels keep at most 16 characters (the sidebar shows about 17), cut at a word boundary without `…`.

## Model labels

When an agent's session gets a title, the daemon runs `claude -p --model haiku` in the background with the project folder, the title and, for Claude Code sessions, the first request from the transcript in `~/.claude/projects`. The reply is reduced to one to three lowercase words joined by hyphens. A call takes about 2 to 3 seconds and uses a little Claude usage; it runs without tools, settings or hooks and saves no session.

- A title is sent once. The label is saved in `names.json` and reused after a restart; a new title is sent again, and the pane keeps its present name until the answer arrives.
- Nothing is sent for a pane whose own name and tab name were both set by hand.
- If `claude` is not on the daemon's `PATH`, fails, or gives no answer in 30s, the pane is named by rule instead: the first two words of the title, lowercased and without filler words (`Sail workflows for this repo` becomes `sail workflows`). The reason is logged and the same title is tried again no sooner than 5 minutes later.

## Names set by hand are kept

The plugin renames a tab only while its label is its number (herdr's default) or the last label the plugin set. It renames a pane only while the pane has no label or has the plugin's last label. Renaming a tab or pane yourself breaks that match, so the plugin leaves it alone from then on.

A tab named by hand gives its name to its first pane, unless that pane was named by hand too. The navigator (`goto`) lists panes and searches tab names, so this keeps the row it shows the same as the tab bar.

## Actions

- **Restart auto-naming** (workspace, tab, pane): stops the daemon and starts a new one.
- **Resume auto-naming** (tab, pane): hands the focused tab's and pane's current labels back to the plugin, so it renames them again.

## How it runs

The startup hook runs `autoname.py start`, which detaches one daemon per server. A lock on `daemon.lock` keeps it to one. Title changes arrive as herdr events; shell commands are polled every 2s for the panes the plugin owns. A target is renamed at most once every 2s. The daemon exits when the herdr server goes away.

Linking the plugin mid-session does not run the startup hook. Run **Restart auto-naming** once instead.

State lives in `$HERDR_PLUGIN_STATE_DIR` (`~/.local/state/herdr/plugins/dotfiles.auto-name/`). A named session (`herdr --session work`) keeps its own copy under `sessions/work/` there, because every server gets the same directory and tab and pane ids repeat across servers:

- `daemon.log`: one line per rename and per error
- `labels.json`: the labels the plugin set, by tab and pane id
- `names.json`: the labels the model wrote, by pane id, each with the title it was written for
- `daemon.lock`: the running daemon's pid

## Tests

```sh
python3 -m unittest discover -s herdr/plugins/auto-name/tests -v
```
