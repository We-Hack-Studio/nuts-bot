# 关闭后不再交易

坚果里的机器人被关掉之后，worker 保持运行并继续 ping，但不再算指标，也不再挂单。

## Sub-features

- `idle-at-start` 在启动时机器人就是关闭的，全程没有 `place` 事件。
- `idle-after-disable` 运行中被关掉之后，不再增加新的 `place` 事件。
- `still-pings` 关闭期间 POST ping 仍在继续。

## How to get to it (user POV)

- 先在坚果里关闭机器人，再启动 worker。
- 或者 worker 已经在跑，再到坚果里把它关掉。下一次循环读到 `enabled` 为 false 后停止交易。

## Driving it with verify-nuts-bot

Preconditions:

- 目标实例的开关已经是关闭。drive 不会替你改开关。
- `doctor` 为 `doctor: ok`。

- **启动时关闭。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch --disabled`。stdout 含 `READY=1`。再执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot doctor`，stdout 含 `robot_enabled: false`。
- **确认不交易。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive idle-when-disabled`。退出码 0，stdout 含 `drive: ok`、`place_events: 0`、`disabled_log: yes`。`bot.stderr.txt` 含 `Robot it not enabled`。`api-journal.jsonl` 的 `robotLog` 含 `未开启机器人...`，并且有 POST ping。`orders.jsonl` 没有 `place`。
- **运行中关闭。** 另一次 `launch`（启用）之后，执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot fixture enabled false`，再执行 `drive idle-when-disabled`。退出码 0。日志出现 `Robot it not enabled` 之后的 12 秒内 `place` 事件数不再增加。这条允许关闭前已经挂过单，但 `place_events: 0` 只属于上一条启动时关闭的入口。

## Gotchas

- 英文日志就是 `Robot it not enabled`，不是 `Robot is not enabled`。
- 关闭且还没同步过持仓时，反馈任务每 5 秒会在 `position["side"]` 上抛 `KeyError`，被主循环的任务吞掉。stderr 里因此可以有 `Traceback`。只要没有新的 `place`，这条仍然成立。不要为了消掉 Traceback 去改断言。
- 启动时关闭的入口必须是 `launch --disabled`。在已经挂过单的实例上把 `place_events` 改成大于 0 也算通过，会把两个子功能混成一个。
- drive 发现开关仍是 true 时会失败，并要求先 `launch --disabled` 或 `fixture enabled false`。
- 这条 drive 的交易所是 `MockExchange`。`is_live` 固定为 false，`note_network(None)` 也不会把它改成 true。关闭后不撤已有挂单，也不平仓，并且不能多出 `place`。实盘关闭时的撤单和 `reduceOnly` 市价平仓在 `bot/tests/test_live_funds.py`。不要把本 drive 改成要求 `cancel`，也不要让它去连币安。
