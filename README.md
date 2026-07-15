# ai-supervisor

Claude Code / OpenAI Codex CLI 세션을 Mac에서 24시간 돌리고 Slack으로 조종하는 감독자.

에이전트가 tmux 세션에서 계속 돌아가고, turn이 끝날 때마다 Slack에 알림이 붙는다. 스레드에 답장하면 그 답장이 그대로 다음 프롬프트가 되어 세션으로 들어간다. Mac 앞에 안 있어도 개발이 굴러간다.

## 특징

- **프로젝트당 Slack 스레드 1개** — turn 카운터·마지막 답변·스레드 매핑을 파일에 저장, 재시작해도 유지
- **Claude Code + OpenAI Codex CLI 둘 다** — Claude의 `Notification`/`Stop` hooks, Codex의 `notify` config를 통일된 hook 파이프라인으로 처리
- **자동 복구** — LaunchAgent `KeepAlive`로 크래시·재부팅 후 자동 실행 (OS-level sleep은 Amphetamine 등으로 별도)
- **다중 프로젝트** — `config/projects.yml`에 한 줄 추가하면 새 프로젝트 붙음
- **채널 → 매니저 세션 라우팅** — 채널 top-level 메시지가 관리자 AI에게 자동 전달 (옵션)
- **호스팅 불필요** — Slack Socket Mode로 outbound WebSocket 만 사용, ngrok/public URL 없음

## 동작 흐름

```
   ┌───────────────────────────┐
   │  Codex / Claude in tmux   │
   └──────────┬────────────────┘
              │  notify / Stop hook (turn 종료)
              ▼
   ┌───────────────────────────┐             ┌───────────────────┐
   │   FastAPI Supervisor      │──posts────▶ │  Slack thread     │
   │   (이 프로젝트)           │             │  [project] …      │
   └──────────┬────────────────┘             └────────┬──────────┘
              ▲                                       │
              │  Socket Mode                       답장
              └───────────────────────────────────────┘
                            │
                            ▼
                 tmux send-keys → 다음 turn
```

## 필요한 것

- macOS
- Python 3.11+
- `tmux` (`brew install tmux`)
- [Claude Code](https://claude.com/claude-code) 또는 [OpenAI Codex CLI](https://github.com/openai/codex)
- 봇 앱을 만들 Slack 워크스페이스

## 설치

### 1. 클론 + 설치

```bash
git clone https://github.com/dldnfl1357/ai-supervisor.git
cd ai-supervisor
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 2. Slack 앱 만들기

<https://api.slack.com/apps> → **Create New App → From scratch**.

- **Socket Mode** → On
- **Basic Information → App-Level Tokens** → 스코프 `connections:write`로 토큰 생성 → `SLACK_APP_TOKEN` (xapp-…)
- **Event Subscriptions** → On, **Subscribe to bot events**에 추가:
  - `message.channels` (public 채널) / `message.groups` (private 채널) / `app_mention`
- **OAuth & Permissions → Bot Token Scopes**: `chat:write`, `channels:history`, `groups:history`
- **Install App to Workspace** → Bot User OAuth Token 복사 → `SLACK_BOT_TOKEN` (xoxb-…)
- Slack에서 채널에 봇 초대 (`/invite @your-bot`), 채널 상세에서 Channel ID 복사

### 3. 설정

```bash
cp .env.example .env
$EDITOR .env             # SLACK_BOT_TOKEN / APP_TOKEN / CHANNEL_ID

cp config/projects.example.yml config/projects.yml
$EDITOR config/projects.yml     # 관리할 프로젝트 경로 지정
```

### 4. Hook 설치

Claude Code 프로젝트 (프로젝트마다 한 번):

```bash
scripts/install_hooks.sh /path/to/repo
```

Codex 전역 (`~/.codex/config.toml`에 notify 라인 주입):

```bash
scripts/install_codex_hooks.sh
```

> 기존 `notify` command가 있어서 유지하고 싶으면 shell profile에 `CODEX_NOTIFY_CHAIN=/path/to/original` 지정. wrapper가 forward함.

### 5. LaunchAgent 설치

```bash
scripts/install_launchagent.sh
```

Supervisor가 지금 실행 + 로그인/재부팅마다 자동 실행. 확인:

```bash
curl http://127.0.0.1:8765/health
```

### 6. 프로젝트 세션 시작

```bash
scripts/start_project.sh myapp
tmux attach -t myapp     # 필수 아님, 눈으로 볼 때만
```

Codex(또는 Claude)가 tmux에서 뜬다. 첫 turn 끝나면 Slack 채널에 `[myapp] 세션 시작 (runner=codex)` 메시지가 뜨고, 이후 답변은 같은 스레드에 append.

### (옵션) 매니저 세션

`projects.yml`에 `manager` 이름으로 스크래치 디렉토리 프로젝트를 등록하고 `.env`에 `SLACK_DEFAULT_PROJECT=manager` 넣으면, **채널 top-level 메시지가 매니저 세션으로 자동 전달**되고 응답은 그 사용자 메시지의 스레드로 붙는다. 매니저 AI는 `tmux send-keys`로 다른 세션에 지시를 던지거나 shell로 직접 실행할 수 있음. 스레드 답장은 예전대로 각 프로젝트로 라우팅.

## Slack 소통 룰

| 사용자 액션 | 라우팅 |
| --- | --- |
| `[project]` 스레드에 답장 | 그 project의 tmux 세션 |
| 채널 top-level 메시지 | `SLACK_DEFAULT_PROJECT` 프로젝트 (설정되어 있으면). 응답은 그 메시지 스레드로 |
| `@봇 …` 멘션 | 항상 확실히 도달함 — Slack event 설정이 완벽하지 않아도 fallback으로 동작 |

## Config 참조

### `.env`

| 변수 | 용도 |
| --- | --- |
| `SLACK_BOT_TOKEN` | `xoxb-…` 봇 OAuth 토큰 |
| `SLACK_APP_TOKEN` | `xapp-…` 앱 레벨 토큰 (Socket Mode용) |
| `SLACK_CHANNEL_ID` | `C…` 봇이 포스트할 채널 |
| `SUPERVISOR_HOST` | 기본 `127.0.0.1` |
| `SUPERVISOR_PORT` | 기본 `8765` |
| `REPORT_INTERVAL_MIN` | 진행률 리포트 주기, 기본 `30` |
| `SLACK_DEFAULT_PROJECT` | 선택. 채널 top-level 메시지를 이 프로젝트로 라우팅 |

### `config/projects.yml`

```yaml
projects:
  - name: myapp
    path: /path/to/repo
    tmux_session: myapp
    runner: codex     # claude | codex
```

## HTTP endpoints

| Method | Path | 용도 |
| --- | --- | --- |
| GET | `/health` | 활성 세션 + config 요약 |
| POST | `/hooks/notification` | Claude Code Notification hook |
| POST | `/hooks/stop` | Claude Code Stop hook (turn 종료) |
| POST | `/hooks/codex-notify` | Codex `notify` wrapper의 목적지 |
| POST | `/hooks/session-reset/{project_name}` | 다음 turn부터 새 스레드 시작 |

## 트러블슈팅

**Slack 답장이 supervisor에 안 옴.** 두 가지 실증된 원인:

1. **NAT/방화벽 idle timeout**이 WebSocket을 조용히 죽인다. Supervisor가 부팅 시점에 `aiohttp.ClientSession.ws_connect(heartbeat=30.0)`을 monkey-patch로 강제해 30초마다 ping을 보내 방지.
2. **Slack Socket Mode reconnect rate limit.** 짧은 시간에 프로세스를 여러 번 재기동하면 다음 "A new session established" 로그는 뜨지만 실제 이벤트 delivery가 조용히 멈춘다 (outbound API는 계속 정상). 5~10분 재기동 없이 대기하면 회복. **코드 변경은 몰아서 하고 kickstart는 한 번만.**

**`message.groups` 이벤트가 도착 안 함 (private 채널).** Event Subscriptions에 항목이 정확히 있는지, `groups:history` 스코프가 부여됐는지 재확인. **Reinstall to Workspace** 실행 후 채널에서 봇을 `/kick` → `/invite` 재초대. 그래도 평문이 안 오면 **@봇 멘션**으로 호출하는 방식으로 우회 — 멘션은 event pipeline이 완벽하지 않아도 확실히 도달한다.

**Codex/Claude가 텍스트만 받고 submit 안 함.** TUI가 tmux 주입 입력을 bracketed paste로 처리해 첫 Enter가 composer 내부 개행으로 소진됨. Supervisor는 `submit_prompt`에서 `text → Enter → 300ms → Enter`를 보내 강제로 submit. 수동 테스트하려면 Enter 두 번.

**Claude Code에서 turn-ended가 발화 안 됨.** `Notification` hook은 permission/idle만, AskUserQuestion마다는 아님. `Stop` hook을 신호로 사용.

**Codex 데스크톱앱 기능이 hook 설치 후 안 됨.** `~/.codex/config.toml`은 `notify` command 1개만 허용. shell profile에 `CODEX_NOTIFY_CHAIN=/original/path` 설정하면 wrapper가 forward.

## 안 포함된 것

- Docker 배포 (LaunchAgent가 배포)
- Slack 사용자 whitelist (봇은 채널 전체 청취)
- 웹 대시보드 (`/health` JSON이 대시보드)
- Chat 히스토리 export

## License

MIT.
