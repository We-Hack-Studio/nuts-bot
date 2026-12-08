# 收盘跌破做空

启用的机器人在策略参数同时带有 lookback、exit_lookback、amount 和 trade_side=short 时，按 4 小时 K 线的最新收盘价挂一笔限价卖单。当前这根 K 线不进入比较窗口。收盘价严格低于前 lookback 根收盘价的最小值时，按该收盘价卖出 amount。这条验收是空仓、lookback 20、exit_lookback 10、数量 0.05。前 200 根收盘价是 100，最新收盘价是 99，所以第一轮卖出。这笔单还在时，下一轮不撤也不再挂。

## Sub-features

- `short-entry` 空仓且收盘价严格低于前 20 根收盘价的最小值时，挂一笔卖出限价单。
- `keep-resting-order` 已有挂单与计划一致时，本轮不改单。

## How to get to it (user POV)

- 在坚果里启用机器人，把策略参数设成 lookback 20、exit_lookback 10、trade_side short，以及一个小的 amount。
- 启动 worker。worker 自己循环，不需要再发一个下单命令。
- K 线周期是 4 小时。回看数的是 K 线根数，控制台里已经跑过的 ETHUSDT 回测也是 4 小时。
- 之后的 Demo 使用 lookback 20、exit_lookback 10、trade_side short，以及一个小的 amount。这次 drive 不调用币安。

## Driving it with verify-nuts-bot

Preconditions:

- 一次 `launch --close-breakdown`。不要带 `--disabled`、`--credential-denied` 或 `--limit-entry-exit`。
- `doctor` 为 `doctor: ok`，`robot_enabled: true`。
- 交易所夹具仍是默认空仓。有仓会走出场或什么都不做，不是这条入场路径。

- **启动收盘跌破 worker。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch --close-breakdown`。stdout 含 `READY=1`。
- **确认实例。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot doctor`。stdout 含 `doctor: ok` 和 `proxy_7890: absent`。
- **等待入场和下一轮。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive paper-close-breakdown`。退出码 0，stdout 含 `drive: ok`、`orders_placed: 1`、`entry_log: yes`、`unchanged_log: yes`。
- **日志。** `evidence/paper-close-breakdown/bot.stderr.txt` 含 `收盘跌破策略挂入场单` 和 `收盘策略本轮无需改单`，并且没有 `Traceback`。`api-journal.jsonl` 的 `robotLog` 含 `收盘跌破策略挂入场单`。
- **订单。** `orders.jsonl` 有 `class` 为 `MockExchange` 的 `init`，`prepare` 的 `test_net` 为 false，没有 `use_test_net`。`candles` 的 `period` 为 `4h`。`place` 恰好一笔：`pair` 为 `ETHUSDT`，`order_type` 为 `limit`，`side` 为 -1，`qty` 为 0.05，`price` 为 99。没有第二笔 `place`。
- **没有打到交易所。** `sockets.txt` 和 `doctor.txt` 里没有到端口 `7890` 的连接，也没有非回环远端。`manifest.txt` 含 `result: PASS`。这次驱动不调用币安。

## Gotchas

- 第二轮主循环大约 10 秒后才打出 `收盘策略本轮无需改单`。drive 最多等 35 秒。
- 默认 `launch` 不写 `strategy-parameters.json`，也不设置 `NUTS_BOT_VERIFY_CLOSES_FILE`。`evaluate-and-place-orders` 仍要看到网格参数和四笔 ETHUSDT 买单，数量 0.3。
- 前置条件不满足时 drive 失败，不改 `enabled`，也不改持仓夹具。
- `--credential-denied` 不给替身设置参数文件，也不给 bot 设置收盘价文件。
- `--limit-entry-exit` 和 `--close-breakdown` 不能同时使用。
- mock 的 `price_precision` 是 2。`orders.jsonl` 里的 `price` 写成 `99.0`。drive 按数值 99 认。
- 不要在这次运行上 drive `evaluate-and-place-orders` 或 `paper-limit-entry-exit`。那两条路径要的是另一组参数和另一组 K 线。
