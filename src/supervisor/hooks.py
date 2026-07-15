import json
import logging

from fastapi import APIRouter, Request

from .config import ProjectConfig, Settings, find_project_by_cwd
from .slack import SlackBridge
from .state import StateStore

log = logging.getLogger(__name__)


async def _handle_turn_ended(
    project: ProjectConfig,
    message: str,
    state: StateStore,
    slack: SlackBridge,
) -> tuple[str, bool]:
    """Common: bump turn counter, post to session's Slack thread (create if
    absent). Returns (thread_ts, reused)."""
    state.ensure(project.name, project.tmux_session)
    state.record_turn(project.name, message)
    sess = state.get(project.name)
    assert sess is not None

    body = f"[{project.name}] turn {sess.turn_count}"
    if message:
        body += f"\n\n> {message[:1500]}"

    if sess.thread_ts:
        await slack.post(body, thread_ts=sess.thread_ts)
        return sess.thread_ts, True

    header = f"[{project.name}] 세션 시작 (runner={project.runner})"
    new_ts = await slack.post(f"{header}\n\n{body}")
    state.set_thread(project.name, new_ts)
    return new_ts, False


def make_router(
    settings: Settings,
    state: StateStore,
    slack: SlackBridge,
) -> APIRouter:
    router = APIRouter(prefix="/hooks", tags=["hooks"])

    @router.post("/notification")
    async def notification(request: Request):
        """Claude Code Notification hook."""
        payload = await request.json()
        cwd = payload.get("cwd", "")
        message = payload.get("message") or ""
        project = find_project_by_cwd(settings, cwd)
        if not project:
            return {"ok": False, "reason": "unknown project", "cwd": cwd}
        thread_ts, reused = await _handle_turn_ended(project, message, state, slack)
        log.info("claude notification project=%s thread=%s reused=%s", project.name, thread_ts, reused)
        return {"ok": True, "thread_ts": thread_ts, "reused": reused}

    @router.post("/stop")
    async def stop(request: Request):
        """Claude Code Stop hook — turn ended."""
        payload = await request.json()
        cwd = payload.get("cwd", "")
        project = find_project_by_cwd(settings, cwd)
        if not project:
            return {"ok": False, "reason": "unknown project"}
        thread_ts, reused = await _handle_turn_ended(project, "(claude turn ended)", state, slack)
        log.info("claude stop project=%s thread=%s reused=%s", project.name, thread_ts, reused)
        return {"ok": True, "thread_ts": thread_ts, "reused": reused}

    @router.post("/codex-notify")
    async def codex_notify(request: Request):
        """Codex notify wrapper. Payload: {argv:[...], stdin:"<raw>"}. The JSON
        blob is typically the last argv element."""
        payload = await request.json()
        argv = payload.get("argv") or []
        stdin_raw = payload.get("stdin") or ""

        blob = None
        for candidate in ([stdin_raw] if stdin_raw else []) + list(reversed(argv)):
            candidate = (candidate or "").strip()
            if candidate.startswith("{"):
                try:
                    blob = json.loads(candidate)
                    break
                except Exception:
                    continue

        cwd = ""
        event_type = ""
        message = ""
        if isinstance(blob, dict):
            cwd = blob.get("cwd") or blob.get("working_dir") or ""
            event_type = blob.get("type") or blob.get("event") or blob.get("kind") or ""
            # Codex uses hyphenated keys (e.g. "last-assistant-message").
            message = (
                blob.get("message")
                or blob.get("last-assistant-message")
                or blob.get("last_assistant_message")
                or blob.get("summary")
                or ""
            )

        if not event_type and argv:
            event_type = str(argv[0])

        project = find_project_by_cwd(settings, cwd) if cwd else None

        log.info(
            "codex-notify project=%s event=%s cwd=%s",
            project.name if project else "?", event_type, cwd,
        )

        if project is None:
            return {"ok": True, "routed": False, "reason": "no cwd or unmatched", "event": event_type}

        if event_type not in ("turn-ended", "agent-turn-complete"):
            return {"ok": True, "routed": False, "event": event_type}

        thread_ts, reused = await _handle_turn_ended(project, message, state, slack)
        return {"ok": True, "routed": True, "thread_ts": thread_ts, "reused": reused, "event": event_type}

    @router.post("/session-reset/{project_name}")
    async def session_reset(project_name: str):
        """Clear the active Slack thread for a project so the next turn opens
        a fresh one (useful when a conversation gets too long)."""
        s = state.get(project_name)
        if s is None:
            return {"ok": False, "reason": "unknown project"}
        state.clear_thread(project_name)
        return {"ok": True, "cleared": project_name}

    return router
