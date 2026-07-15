# ai-supervisor

Run Claude Code and OpenAI Codex CLI sessions 24/7 on your Mac, controlled from Slack.

Your AI coding agent lives in a tmux session on your desk. Every time it finishes a turn, a message lands in a Slack thread. You reply in the thread from your phone, your laptop, wherever — your reply is fed straight back into the running session. You never have to be in front of the machine.

## Highlights

- **One Slack thread per project session.** Turn counter, last answer, and thread mapping are persisted to disk, so restarts don't lose the conversation.
- **Works with both agents.** Claude Code via its `Notification` / `Stop` hooks, OpenAI Codex CLI via its `notify` config. Same code path from the Slack side.
- **Survives crashes and reboots.** LaunchAgent (with `KeepAlive`) restarts the supervisor. Amphetamine (or `caffeinate`) keeps the Mac from sleeping.
- **Multi-project.** Each project gets its own tmux session and its own Slack thread; add a project by adding a line to `config/projects.yml`.
- **Zero server hosting.** Slack Socket Mode means the supervisor talks to Slack over an outbound WebSocket — no public URL, no ngrok, no port forwarding.

## How it works

```
   ┌──────────────────────────┐
   │  Codex / Claude in tmux  │
   └──────────┬───────────────┘
              │  notify / Stop hook (turn ended)
              ▼
   ┌──────────────────────────┐             ┌─────────────────┐
   │   FastAPI supervisor     │──posts────▶ │  Slack thread   │
   │   (this project)         │             │  [project] …    │
   └──────────┬───────────────┘             └────────┬────────┘
              ▲                                      │
              │  Socket Mode                    your reply
              └──────────────────────────────────────┘
                            │
                            ▼
                 tmux send-keys → next turn
```

## Prerequisites

- macOS
- Python 3.11+
- `tmux` (`brew install tmux`)
- [Claude Code](https://claude.com/claude-code) and/or [OpenAI Codex CLI](https://github.com/openai/codex) installed
- A Slack workspace where you can create a bot app

## Setup

### 1. Clone and install

```bash
git clone https://github.com/dldnfl1357/ai-supervisor.git
cd ai-supervisor
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 2. Create a Slack app

At <https://api.slack.com/apps> → **Create New App → From scratch**.

- **Socket Mode** → enable.
- **Basic Information → App-Level Tokens** → generate a token with scope `connections:write`. This is your `SLACK_APP_TOKEN` (starts with `xapp-`).
- **Event Subscriptions** → enable. Under **Subscribe to bot events**, add `message.channels` (public channels) and/or `message.groups` (private channels).
- **OAuth & Permissions → Bot Token Scopes** → add `chat:write`, `channels:history`, `groups:history`.
- **Install App to Workspace** → copy the Bot User OAuth Token. This is your `SLACK_BOT_TOKEN` (starts with `xoxb-`).
- In Slack, invite the bot to the channel you want to use (`/invite @your-bot`) and copy the Channel ID from the channel details view.

### 3. Configure

```bash
cp .env.example .env
$EDITOR .env   # fill in SLACK_BOT_TOKEN, SLACK_APP_TOKEN, SLACK_CHANNEL_ID

cp config/projects.example.yml config/projects.yml
$EDITOR config/projects.yml   # point at the repo(s) you want supervised
```

### 4. Install the hooks

For each Claude Code project:

```bash
scripts/install_hooks.sh /path/to/your/repo
```

Global Codex hook (edits `~/.codex/config.toml`):

```bash
scripts/install_codex_hooks.sh
```

> If your `~/.codex/config.toml` already had a `notify` command you want to keep (e.g. the Codex desktop app's Computer Use client), set `CODEX_NOTIFY_CHAIN=/path/to/original` in your shell profile — the wrapper will forward calls to it.

### 5. Install the LaunchAgent

```bash
scripts/install_launchagent.sh
```

The supervisor is now running and will restart automatically on crash, login, and reboot.

Sanity check:

```bash
curl http://127.0.0.1:8765/health
```

### 6. Start a project session

```bash
scripts/start_project.sh myapp
tmux attach -t myapp
```

Codex (or Claude) comes up in that tmux session. Its first turn-end notification pops a message in your Slack channel: `[myapp] 세션 시작 (runner=codex)`. Reply in that thread from anywhere.

### Optional: drive a "manager" session from top-level channel messages

If you want to type instructions directly in the channel (not inside a project's thread), register a `manager` project pointing at a scratch directory whose `AGENTS.md` describes the manager's role, then set `SLACK_DEFAULT_PROJECT=manager` in `.env`. Any top-level channel message will be forwarded to that session's tmux — so the manager agent can either handle the request itself or dispatch to another session via `tmux send-keys`. Thread replies still route to their own project as before.

## Configuration reference

### `.env`

| Variable | Purpose |
| --- | --- |
| `SLACK_BOT_TOKEN` | `xoxb-…` — bot user OAuth token |
| `SLACK_APP_TOKEN` | `xapp-…` — app-level token for Socket Mode |
| `SLACK_CHANNEL_ID` | `C…` — channel the bot posts to |
| `SUPERVISOR_HOST` | default `127.0.0.1` |
| `SUPERVISOR_PORT` | default `8765` |
| `REPORT_INTERVAL_MIN` | progress-report cadence, default `30` |
| `SLACK_DEFAULT_PROJECT` | optional; top-level channel messages route to this project's tmux session |

### `config/projects.yml`

```yaml
projects:
  - name: myapp
    path: /path/to/repo
    tmux_session: myapp
    runner: codex     # claude | codex
```

## HTTP endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | active sessions + config summary |
| POST | `/hooks/notification` | Claude Code Notification hook |
| POST | `/hooks/stop` | Claude Code Stop hook (turn ended) |
| POST | `/hooks/codex-notify` | Codex `notify` wrapper posts here |
| POST | `/hooks/session-reset/{project_name}` | start a fresh Slack thread for the next turn |

## Troubleshooting

**Slack replies never reach the supervisor.**
Two causes, both empirically confirmed. (1) NAT / firewall idle timeouts kill the WebSocket silently if it goes quiet for a few minutes. The supervisor monkey-patches `aiohttp.ClientSession.ws_connect(heartbeat=30.0)` at startup so the socket sends a proactive ping every 30 seconds, which prevents this. (2) Slack Socket Mode rate-limits reconnects; if you kickstart the process too many times in a short window, the next "A new session established" line appears but Slack silently stops delivering events — outbound `chat.postMessage` keeps working, which makes the failure counter-intuitive. Wait about 5–10 minutes without any restarts and it clears. In practice this means: batch code changes and kickstart once, not repeatedly.

**Codex/Claude receives text but doesn't actually submit.**
The TUIs treat tmux-injected input as bracketed paste, so the first trailing Enter is a newline inside the composer. The supervisor uses `text → Enter → sleep 0.3s → Enter` (`submit_prompt`) to force a submit. If you're testing manually with `tmux send-keys`, send two Enter presses.

**Turn-ended events aren't firing for Claude Code.**
Claude Code's `Notification` hook fires for permission prompts and idle waits, not for every AskUserQuestion. Rely on the `Stop` hook — it fires at every turn end.

**Codex desktop app features stop working after installing the hook.**
`~/.codex/config.toml` only allows one `notify` command. `scripts/install_codex_hooks.sh` replaces the existing one. Set `CODEX_NOTIFY_CHAIN=/original/path` (or `AI_SUPERVISOR_CHAIN=…` if you like the naming) in your shell profile so the wrapper forwards to the original.

## What isn't included

- Docker deployment (LaunchAgent is the deployment)
- Multi-user Slack whitelisting (bot listens to the whole channel)
- Web dashboard (the `/health` JSON is the dashboard)
- Chat-history export

Contributions welcome.

## License

MIT.
