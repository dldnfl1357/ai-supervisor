import logging
from typing import Awaitable, Callable

from slack_bolt.adapter.socket_mode.aiohttp import AsyncSocketModeHandler
from slack_bolt.async_app import AsyncApp

log = logging.getLogger(__name__)

ReplyHandler = Callable[[str, str, str], Awaitable[None]]


class SlackBridge:
    def __init__(
        self,
        bot_token: str,
        app_token: str,
        channel_id: str,
        on_reply: ReplyHandler,
    ) -> None:
        self.bot_token = bot_token
        self.app_token = app_token
        self.channel_id = channel_id
        self.on_reply = on_reply
        self.app = AsyncApp(token=bot_token)

        # Diagnostic middleware — logs EVERY event body pre-dispatch to help
        # distinguish "no events arriving" from "listener not matching".
        @self.app.middleware
        async def _trace(body, next):  # noqa: A002
            evt = (body or {}).get("event") or {}
            log.info(
                "MW: body.type=%s event.type=%s subtype=%s channel=%s",
                (body or {}).get("type"), evt.get("type"),
                evt.get("subtype"), evt.get("channel"),
            )
            await next()

        self.app.event("message")(self._handle_message)
        log.info(
            "SlackBridge init: channel=%s async_listeners=%d",
            channel_id, len(self.app._async_listeners),
        )
        self.handler: AsyncSocketModeHandler | None = None

    async def _handle_message(self, event, say) -> None:  # noqa: ARG002
        log.info(
            "slack message event: channel=%s subtype=%s thread_ts=%s user=%s bot_id=%s text=%r",
            event.get("channel"), event.get("subtype"), event.get("thread_ts"),
            event.get("user"), event.get("bot_id"), (event.get("text") or "")[:80],
        )
        if event.get("channel") != self.channel_id:
            log.info("  → skip: channel mismatch (want %s)", self.channel_id)
            return
        thread_ts = event.get("thread_ts")
        if not thread_ts:
            log.info("  → skip: not a thread reply")
            return
        if event.get("bot_id"):
            log.info("  → skip: bot message")
            return
        text = (event.get("text") or "").strip()
        user = event.get("user", "")
        if not text:
            log.info("  → skip: empty text")
            return
        try:
            await self.on_reply(thread_ts, text, user)
        except Exception:
            log.exception("on_reply handler failed")

    async def start(self) -> None:
        # Fresh handler each start so reconnect cycles get a clean client.
        self.handler = AsyncSocketModeHandler(self.app, self.app_token)
        await self.handler.start_async()

    async def stop(self) -> None:
        h = self.handler
        if h is None:
            return
        # Disable auto-reconnect first so slack_bolt stops trying to revive
        # the doomed session in a background loop.
        try:
            client = getattr(h, "client", None)
            if client is not None:
                client.auto_reconnect_enabled = False
        except Exception:
            log.exception("failed to disable auto_reconnect")
        try:
            await h.close_async()
        finally:
            self.handler = None

    async def post(self, text: str, thread_ts: str | None = None) -> str:
        resp = await self.app.client.chat_postMessage(
            channel=self.channel_id,
            text=text,
            thread_ts=thread_ts,
        )
        return resp["ts"]
