import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI

from .config import load_settings
from .hooks import make_router
from .slack import SlackBridge
from .state import StateStore
from .tmux import has_session, submit_prompt

load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("supervisor")

STATE_PATH = Path(__file__).resolve().parents[2] / "state" / "state.json"
REPORT_INTERVAL_MIN = int(os.environ.get("REPORT_INTERVAL_MIN", "30"))
# 0 disables the scheduled process restart. Default off — we suspect Slack
# rate-limits socket reconnects, so frequent restarts made things worse.
# Set to 1800+ (30min+) if a heartbeat replacement is still needed.
SOCKET_CYCLE_SEC = int(os.environ.get("SOCKET_CYCLE_SEC", "0"))
# Top-level channel messages (not thread replies) are routed to this project's
# tmux session. Unset to drop such messages silently.
DEFAULT_PROJECT = os.environ.get("SLACK_DEFAULT_PROJECT", "").strip() or None


async def scheduled_process_restart() -> None:
    """Exit the process after SOCKET_CYCLE_SEC so LaunchAgent brings us back
    with a completely fresh Slack Socket Mode client. Disabled when
    SOCKET_CYCLE_SEC == 0."""
    if SOCKET_CYCLE_SEC <= 0:
        return
    try:
        await asyncio.sleep(SOCKET_CYCLE_SEC)
    except asyncio.CancelledError:
        return
    log.info("scheduled restart: exiting for LaunchAgent to respawn")
    os._exit(0)


async def progress_reporter(state: StateStore, slack: SlackBridge) -> None:
    """Every REPORT_INTERVAL_MIN, post a delta report to each active session's
    thread. Silent if no turns happened since last report."""
    interval = max(60, REPORT_INTERVAL_MIN * 60)
    while True:
        try:
            await asyncio.sleep(interval)
            for sess in state.all():
                if not sess.thread_ts:
                    continue
                delta = sess.turn_count - sess.last_reported_turn_count
                if delta <= 0:
                    continue
                body = (
                    f"⏱ [{sess.name}] 최근 {REPORT_INTERVAL_MIN}분: {delta} turn 진행 "
                    f"(총 {sess.turn_count})"
                )
                if sess.last_message:
                    body += f"\n> 최근 답변: {sess.last_message[:400]}"
                try:
                    await slack.post(body, thread_ts=sess.thread_ts)
                    state.mark_reported(sess.name)
                except Exception:
                    log.exception("progress report post failed for %s", sess.name)
        except asyncio.CancelledError:
            return
        except Exception:
            log.exception("progress reporter loop error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    state = StateStore(STATE_PATH)

    async def on_slack_reply(thread_ts: str, text: str, user: str) -> None:
        sess = state.find_by_thread(thread_ts)
        if sess is None:
            log.info("reply to unknown thread %s", thread_ts)
            return
        log.info(
            "resume project=%s session=%s user=%s reply=%r",
            sess.name, sess.tmux_session, user, text,
        )
        ok = submit_prompt(sess.tmux_session, text)
        if not ok:
            await slack.post(
                f"[{sess.name}] tmux 세션 '{sess.tmux_session}' 없음 — resume 실패",
                thread_ts=thread_ts,
            )

    async def on_channel_message(text: str, user: str, ts: str) -> None:
        if DEFAULT_PROJECT is None:
            log.info("channel message dropped: SLACK_DEFAULT_PROJECT unset")
            return
        project = settings.projects.get(DEFAULT_PROJECT)
        if project is None:
            log.warning("channel message dropped: default project '%s' not in projects.yml",
                        DEFAULT_PROJECT)
            return
        if not has_session(project.tmux_session):
            log.info("channel message: tmux session '%s' not running", project.tmux_session)
            await slack.post(
                f"⚠️ [{project.name}] tmux 세션 없음. `scripts/start_project.sh {project.name}` 먼저 실행.",
            )
            return
        # Roll the default project's thread_ts over to this user message so the
        # next turn-end posts as a thread reply on their message instead of in
        # the manager's previous session thread.
        state.ensure(project.name, project.tmux_session)
        state.set_thread(project.name, ts)
        log.info(
            "channel-msg route to project=%s tmux=%s user=%s ts=%s text=%r",
            project.name, project.tmux_session, user, ts, text,
        )
        submit_prompt(project.tmux_session, text)
        await slack.add_reaction(ts, "eyes")

    slack = SlackBridge(
        bot_token=settings.slack_bot_token,
        app_token=settings.slack_app_token,
        channel_id=settings.slack_channel_id,
        on_reply=on_slack_reply,
        on_channel_message=on_channel_message,
    )

    app.state.settings = settings
    app.state.state = state
    app.state.slack = slack
    app.include_router(make_router(settings=settings, state=state, slack=slack))

    slack_task = asyncio.create_task(slack.start())
    reporter_task = asyncio.create_task(progress_reporter(state, slack))
    restart_task = asyncio.create_task(scheduled_process_restart())
    log.info(
        "supervisor started projects=%s state=%s report_interval=%dm socket_cycle=%ds default_project=%s",
        list(settings.projects.keys()), STATE_PATH,
        REPORT_INTERVAL_MIN, SOCKET_CYCLE_SEC, DEFAULT_PROJECT,
    )
    try:
        yield
    finally:
        reporter_task.cancel()
        restart_task.cancel()
        try:
            await slack.stop()
        except Exception:
            pass
        slack_task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health():
    state: StateStore | None = getattr(app.state, "state", None)
    settings = getattr(app.state, "settings", None)
    sessions = []
    if state is not None:
        for s in state.all():
            sessions.append({
                "name": s.name,
                "tmux_session": s.tmux_session,
                "thread_ts": s.thread_ts,
                "turn_count": s.turn_count,
                "last_notify_at": s.last_notify_at,
            })
    return {
        "ok": True,
        "projects": list(settings.projects.keys()) if settings else [],
        "sessions": sessions,
        "report_interval_min": REPORT_INTERVAL_MIN,
    }
