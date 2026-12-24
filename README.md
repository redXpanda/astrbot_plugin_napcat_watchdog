# NapCat 掉线提醒

在 AstrBot 中监控一个 NapCat QQ 账号，通过现有 Discord 机器人向用户私聊或频道发送掉线、持续离线和恢复提醒。适用于 AstrBot 4.30.5 及以上版本，已在 4.30.5 验证。

## 安装和配置

1. 在 AstrBot 中启用 OneBot v11（反向 WebSocket）和 Discord 机器人，记下两者的实例 ID。
2. 打开插件管理，选择从链接安装，填入 `https://github.com/redXpanda/astrbot_plugin_napcat_watchdog`。
3. 在插件配置中填写 `onebot_id` 和 `discord_id`。若多个 QQ 共用同一反向连接入口，填写要监控的 `qq_id`。
4. 在 Discord 的「用户设置 → 高级」开启开发者模式。私聊请选择 `user`，复制收件人的用户 ID。频道请选择 `channel`，复制文字频道 ID。将数字粘贴到 `target_id`。私聊需要用户允许接收机器人消息，频道需要机器人有查看和发送消息权限。
5. 保存配置并重载插件。在日志中查找 `Monitoring OneBot instance`。首次加载时若缺少必填项，监控会等待配置完成。

插件复用 AstrBot 的连接和登录状态。Discord 时间戳按收件人的本地时区显示。可选的管理面板链接将对通知接收者可见。

## 配置项

| 名称 | 默认值 | 作用 |
| --- | --- | --- |
| `onebot_id` | 空 | 必填，OneBot v11 实例 ID |
| `qq_id` | 空 | 指定 QQ 账号，也会显示在提醒中。留空时该实例应只连接一个账号 |
| `discord_id` | `discord` | AstrBot 中的 Discord 实例 ID |
| `target_type` | `user` | 用户私聊 `user` 或频道 `channel` |
| `target_id` | 空 | 必填，对应的 Discord 用户或频道数字 ID |
| `startup_grace_seconds` | 120 | 启动或重载后等待的秒数 |
| `interval_seconds` | 60 | 每轮结束到下一轮检查的间隔秒数，最小 1 |
| `failure_threshold` | 3 | 确认掉线所需的连续异常次数，最小 1 |
| `reminder_hours` | 6 | 持续掉线时再次提醒的小时数，0 关闭重复通知 |
| `notify_recovery` | 开启 | 首次正常时发送恢复通知 |
| `silence_minutes` | 0 | 可选的消息静默提醒，0 关闭 |
| `panel_url` | 空 | 可选的 HTTP(S) 管理地址，请使用不含凭证、查询参数和片段的链接 |

## 如何判断掉线

插件通过 OneBot 反向 WebSocket 调用 `get_status`，超时为 10 秒。实例未加载、连接不可用、接口调用失败、返回无效、`online=false` 或 `good=false` 都会计为一次异常。一次正常响应会清零连续失败次数。通知中的起始时间是首次探测到异常的时间。配置错误也可能导致探测失败，请结合 NapCat 日志确认具体原因。

插件将已确认的故障和上次通知时间写入 AstrBot 插件 KV，按 OneBot 实例和 QQ 账号区分。Discord 暂时不可用时，下轮检查会重试。若首条掉线通知一直未送达，期间 QQ 已恢复，则补发一条含起止时间的记录，即使关闭了常规恢复通知也会补报。AstrBot 停止运行期间监控也会暂停。

部分 NapCat 版本在停止收消息后仍可能报告在线。启用 `silence_minutes` 后，插件单独监听 OneBot 入站消息事件，仅记录活动时间。连续静默达到阈值时额外提醒一次，收到新消息后重新计时。正常的夜间安静和上游消息过滤也可能触发，静默提醒与掉线判定独立。

## 本地测试

在插件仓库根目录运行 `python -m pytest -q`，覆盖连续失败、持续掉线提醒、重载去重和延迟补报。
