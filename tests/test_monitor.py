from dataclasses import asdict

from monitor import Monitor, Outage


def test_only_consecutive_failures_trigger_an_alert():
    monitor = Monitor(3, 3600, None)
    assert monitor.observe(1, "offline") is None
    assert monitor.observe(2, "timeout") is None
    assert monitor.observe(3, None) is None
    assert monitor.observe(4, "offline") is None
    assert monitor.observe(5, "offline") is None
    assert monitor.observe(6, "offline") == Outage(4, "offline")
    monitor.acknowledge(6)
    assert monitor.observe(7, None) == Outage(4, "offline", 6, 7)
    monitor.acknowledge(7)
    assert monitor.observe(8, None) is None


def test_restart_preserves_reminder_window_and_failed_delivery_retries():
    monitor = Monitor(1, 3600, None)
    assert monitor.observe(10, "offline")
    assert monitor.observe(20, "offline")
    monitor.acknowledge(20)
    saved = asdict(monitor.outage)
    restarted = Monitor(1, 3600, Outage(**saved))
    assert restarted.observe(3619, "offline") is None
    reminder = restarted.observe(3620, "offline")
    assert reminder.started == 10
    assert restarted.observe(3621, "offline")
    restarted.acknowledge(3621)
    assert restarted.observe(3622, "offline") is None
    assert Monitor(1, 0, Outage(**saved)).observe(99999, "offline") is None


def test_discord_outage_preserves_actual_recovery_time_for_late_delivery():
    monitor = Monitor(1, 0, None)
    assert monitor.observe(20, "timeout")
    assert monitor.observe(30, None)
    restored = Monitor(1, 0, Outage(**asdict(monitor.outage)))
    recovery = restored.observe(90, None)
    assert recovery == Outage(20, "timeout", None, 30)
    assert "补报" in recovery.message(90)
    restored.acknowledge(90)
    assert restored.observe(100, None) is None
