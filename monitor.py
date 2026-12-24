from dataclasses import dataclass


@dataclass
class Outage:
    """Persist confirmed incidents and successful Discord deliveries."""

    started: int
    reason: str
    last_sent: int | None = None
    ended: int | None = None

    def message(self, now: int) -> str:
        """Format a notification with timestamps localized by Discord.

        Args:
            now: Unix timestamp of the current observation.

        Returns:
            A message body suitable for a channel or DM.
        """
        if self.ended is not None:
            title = "🟢 NapCat 已恢复上线"
            if self.last_sent is None:
                title = "🟢 NapCat 曾掉线，现已恢复（补报）"
        elif self.last_sent is None:
            title = "🔴 NapCat 掉线警告"
        else:
            title = "🔴 NapCat 仍处于离线状态"
        end = self.ended if self.ended is not None else now
        minutes, seconds = divmod(max(0, end - self.started), 60)
        hours, minutes = divmod(minutes, 60)
        text = (
            f"{title}\n异常原因：{self.reason}"
            f"\n首次检测异常：<t:{self.started}:F>"
            f"\n持续时间：{hours} 小时 {minutes} 分 {seconds} 秒"
        )
        if self.ended is not None:
            text += f"\n恢复时间：<t:{self.ended}:F>"
        return text


class Monitor:
    def __init__(self, threshold: int, reminder_seconds: int, outage: Outage | None):
        self.threshold = threshold
        self.reminder_seconds = reminder_seconds
        self.outage = outage
        self.failures = 0
        self.first_failure = 0

    def observe(self, now: int, error: str | None) -> Outage | None:
        """Record a probe and select an incident for notification.

        Args:
            now: Unix timestamp of this observation.
            error: A user-facing failure reason, or None for a healthy probe.

        Returns:
            An incident awaiting delivery, or None when no action is due.
        """
        if not error:
            self.failures = 0
            if self.outage and self.outage.ended is None:
                self.outage.ended = now
            return self.outage

        if not self.failures:
            self.first_failure = now
        self.failures += 1
        if self.outage is None:
            if self.failures < self.threshold:
                return None
            self.outage = Outage(self.first_failure, error)

        # Merge a relapse if Discord never received the recovery notification.
        self.outage.ended = None
        self.outage.reason = error
        last_sent = self.outage.last_sent
        if last_sent is None or (
            self.reminder_seconds and now - last_sent >= self.reminder_seconds
        ):
            return self.outage
        return None

    def acknowledge(self, now: int) -> None:
        """Commit a delivered alert or close a resolved incident.

        Args:
            now: Unix timestamp of the successful delivery.
        """
        if self.outage is None:
            return
        if self.outage.ended is not None:
            self.outage = None
        else:
            self.outage.last_sent = now
