import asyncio
import time
from contextlib import suppress
from dataclasses import asdict
from urllib.parse import urlsplit

from aiocqhttp.exceptions import ApiNotAvailable
from astrbot.api import AstrBotConfig
from astrbot.api.star import Context, Star

from .monitor import Monitor, Outage


class NapCatWatchdog(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context, config)
        self.config = config
        self.task: asyncio.Task | None = None
        self.listener = None
        self.last_message = time.monotonic()
        self.silence_notified = False
        self.onebot_id = config["onebot_id"].strip()
        self.qq_id = config["qq_id"].strip()
        self.discord_id = config["discord_id"].strip()
        self.target = config["target_id"].strip()
        self.panel = config["panel_url"].strip()
        self.state_key = f"incident:{self.onebot_id}:{self.qq_id}"

    async def initialize(self) -> None:
        """Start one polling task once a valid destination is configured."""
        if self.task and not self.task.done():
            return
        if not self.onebot_id or not self.discord_id or not self.target:
            self.logger.warning(
                "Set onebot_id, discord_id and target_id to start monitoring."
            )
            return
        if (
            not self.target.isdecimal()
            or int(self.target) <= 0
            or (self.qq_id and not self.qq_id.isdecimal())
            or self.config["target_type"] not in ("user", "channel")
        ):
            self.logger.error("Invalid target_type, target_id or qq_id.")
            return
        if self.panel:
            try:
                url = urlsplit(self.panel)
            except ValueError:
                url = urlsplit("")
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.username is not None
                or url.query
                or url.fragment
            ):
                self.logger.error(
                    "Ignoring panel_url. Use an HTTP(S) URL without credentials, query or fragment."
                )
                self.panel = ""
        self.interval = max(1, int(self.config["interval_seconds"]))
        self.silence = max(0, int(self.config["silence_minutes"])) * 60
        self.saved = await self.get_kv_data(self.state_key, None)
        self.monitor = Monitor(
            max(1, int(self.config["failure_threshold"])),
            max(0, int(self.config["reminder_hours"])) * 3600,
            Outage(**self.saved) if self.saved else None,
        )
        self.task = asyncio.create_task(self._run(), name="napcat-watchdog")
        self.logger.info(
            "Monitoring OneBot instance %s every %s seconds.",
            self.onebot_id,
            self.interval,
        )

    async def terminate(self) -> None:
        """Stop polling and release any passive OneBot subscription."""
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        self._listen(None)

    def _listen(self, client) -> None:
        if self.listener is client:
            return
        if self.listener is not None:
            self.listener.unsubscribe("message", self._on_message)
        self.listener = client
        if client is not None:
            client.subscribe("message", self._on_message)
            self.last_message = time.monotonic()

    async def _on_message(self, event) -> None:
        account = str(event.get("self_id"))
        if self.qq_id and account != self.qq_id:
            return
        if str(event.get("user_id")) != account:
            self.last_message = time.monotonic()
            self.silence_notified = False

    async def _probe(self) -> str | None:
        platform = self.context.get_platform_inst(self.onebot_id)
        if not platform or platform.meta().name != "aiocqhttp":
            self._listen(None)
            return "OneBot 实例未加载，请检查实例 ID 和启用状态"
        client = platform.get_client()
        if self.silence:
            self._listen(client)
        params = {"self_id": self.qq_id} if self.qq_id else {}
        try:
            async with asyncio.timeout(10):
                status = await client.call_action("get_status", **params)
        except ApiNotAvailable:
            return "OneBot 反向 WebSocket 不可用，请检查连接和 QQ 账号配置"
        except TimeoutError:
            return "OneBot 状态查询超时"
        except Exception:
            self.logger.exception("OneBot get_status failed.")
            return "OneBot 状态查询失败"
        if not isinstance(status, dict) or type(status.get("online")) is not bool:
            return "OneBot 返回了无效的在线状态"
        if not status["online"]:
            return "NapCat 报告 QQ 账号离线"
        if status.get("good", True) is not True:
            return "OneBot 报告服务异常"
        return None

    async def _send(self, text: str) -> None:
        from discord import AllowedMentions

        platform = self.context.get_platform_inst(self.discord_id)
        if not platform or platform.meta().name != "discord":
            raise RuntimeError("Discord instance unavailable. Check discord_id.")
        client = getattr(platform, "client", None)
        if not client or not client.is_ready():
            raise RuntimeError("Discord client is not ready.")
        target = int(self.target)
        text += f"\nOneBot：{self.onebot_id}"
        if self.qq_id:
            text += f"\nQQ：{self.qq_id}"
        if self.panel:
            text += f"\n管理面板：<{self.panel}>"
        async with asyncio.timeout(20):
            if self.config["target_type"] == "user":
                destination = client.get_user(target) or await client.fetch_user(target)
            else:
                destination = client.get_channel(target) or await client.fetch_channel(
                    target
                )
            await destination.send(text, allowed_mentions=AllowedMentions.none())

    async def _save(self) -> None:
        current = asdict(self.monitor.outage) if self.monitor.outage else None
        if current != self.saved:
            await self.put_kv_data(self.state_key, current)
            self.saved = current

    async def _check(self) -> None:
        error = await self._probe()
        now = int(time.time())
        due = self.monitor.observe(now, error)
        if error or due:
            self.last_message = time.monotonic()
            self.silence_notified = False
        await self._save()
        if due:
            if (
                due.ended is None
                or self.config["notify_recovery"]
                or due.last_sent is None
            ):
                await self._send(due.message(now))
                self.logger.info(
                    "Delivered NapCat %s notification.",
                    "recovery" if due.ended else "outage",
                )
            self.monitor.acknowledge(int(time.time()))
            await self._save()
        elif (
            self.silence
            and not self.silence_notified
            and time.monotonic() - self.last_message >= self.silence
        ):
            last_message = self.last_message
            await self._send(
                f"🟡 NapCat 消息静默提醒\nOneBot 报告在线，已至少 {self.silence // 60} 分钟未收到 QQ 消息，请核对群聊活跃情况。"
            )
            self.silence_notified = last_message == self.last_message

    async def _run(self) -> None:
        await asyncio.sleep(max(0, int(self.config["startup_grace_seconds"])))
        while True:
            try:
                await self._check()
            except Exception:
                self.logger.exception(
                    "NapCat watchdog cycle failed. Retrying next interval."
                )
            await asyncio.sleep(self.interval)
