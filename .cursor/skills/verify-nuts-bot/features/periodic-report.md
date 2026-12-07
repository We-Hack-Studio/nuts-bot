# 定期汇报

worker 大约每 30 秒把总况、持仓和 Store 打到自己的日志，并通过 websocket 发给坚果。

## Sub-features

- `report-overview` 打出交易对和计价币。
- `report-position` 打出当前持仓数量、均价和强平价。
- `report-store` 打出策略算出的开仓数量和最大持仓。

## How to get to it (user POV)

- 启用机器人并启动 worker。不需要额外命令，等下一轮汇报即可。
- 汇报出现在 worker 日志里，也会出现在坚果的机器人日志流里。

## Driving it with verify-nuts-bot

Preconditions:

- `doctor` 为 `doctor: ok`。
- 机器人是启用的。`report()` 先睡 30 秒；第一次 `trade_once` 在打出 `Robot is ready to start` 之后的主循环里发生，所以 drive 会等到总况出现，而不是假设 `READY=1` 时汇报已经写完。

- **启动。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch`。stdout 含 `READY=1`。
- **等待汇报。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive periodic-report`。命令最多等 45 秒。退出码 0，stdout 含 `drive: ok` 和 `report_lines: yes`。
- **日志。** `evidence/periodic-report/bot.stderr.txt` 含 `总况 <pair: ETHUSDT, target_currency: USDT>`、`当前持仓情况：` 和 `Store：`。`api-journal.jsonl` 里同样三句出现在 `robotLog` 文本中。

## Gotchas

- 汇报任务启动后先睡 30 秒。就绪后立刻断言会失败。
- 关闭的机器人还没有同步持仓时，`report()` 读 `position["side"]` 会抛异常，总况不会出现。这不是把等待时间拉长就能看到的。必须先启用并让 `trade_once` 跑过。
- 空仓时的持仓句是 `当前持仓情况：0.0@0.0，强平价格：0.0`。默认 Store 含 `open_pos_qty` 0.3 和 `max_pos_qty` 3.0。
