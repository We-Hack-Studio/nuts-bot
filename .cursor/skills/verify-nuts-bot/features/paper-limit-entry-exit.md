# 指定价格入场出场

启用的机器人在策略参数同时带有 entry_price、exit_price、direction、amount 时，按最新一根 1 分钟 K 线的收盘价挂一笔限价单。这条验收是多头、空仓、入场价 102、数量 0.2。收盘价是 102，所以第一轮买入。这笔单还在时，下一轮不撤也不再挂。

## Sub-features

- `limit-entry` 空仓且收盘价不高于入场价时，挂一笔买入限价单。
- `keep-resting-order` 已有挂单与计划一致时，本轮不改单。

## How to get to it (user POV)

- 在坚果里启用机器人，把策略参数设成 entry_price、exit_price、direction 和 amount。
- 启动 worker。worker 自己循环，不需要再发一个下单命令。

## Driving it with verify-nuts-bot

Preconditions:

- 一次 `launch --limit-entry-exit`。不要带 `--disabled` 或 `--credential-denied`。
- `doctor` 为 `doctor: ok`，`robot_enabled: true`。
- 交易所夹具仍是默认空仓。有仓会走出场或什么都不做，不是这条入场路径。

- **启动指定价格 worker。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch --limit-entry-exit`。stdout 含 `READY=1`。
- **确认实例。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot doctor`。stdout 含 `doctor: ok` 和 `proxy_7890: absent`。
- **等待入场和下一轮。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive paper-limit-entry-exit`。退出码 0，stdout 含 `drive: ok`、`orders_placed: 1`、`entry_log: yes`、`unchanged_log: yes`。
- **日志。** `evidence/paper-limit-entry-exit/bot.stderr.txt` 含 `指定价格策略挂入场单` 和 `指定价格策略本轮无需改单`，并且没有 `Traceback`。`api-journal.jsonl` 的 `robotLog` 含 `指定价格策略挂入场单`。
- **订单。** `orders.jsonl` 有 `class` 为 `MockExchange` 的 `init`，`prepare` 的 `test_net` 为 false，没有 `use_test_net`。`place` 恰好一笔：`pair` 为 `ETHUSDT`，`order_type` 为 `limit`，`side` 为 1，`qty` 为 0.2，`price` 为 102。没有第二笔 `place`。
- **没有打到交易所。** `sockets.txt` 和 `doctor.txt` 里没有到端口 `7890` 的连接，也没有非回环远端。`manifest.txt` 含 `result: PASS`。

## Gotchas

- 第二轮主循环大约 10 秒后才打出 `指定价格策略本轮无需改单`。drive 最多等 35 秒。
- 默认 `launch` 不写 `strategy-parameters.json`。`evaluate-and-place-orders` 仍要看到网格参数和四笔 ETHUSDT 买单，数量 0.3。
- 前置条件不满足时 drive 失败，不改 `enabled`，也不改持仓夹具。
- `--credential-denied` 不给替身设置 `NUTS_BOT_VERIFY_PARAMETERS_FILE`。
- mock 的 `price_precision` 是 2。`orders.jsonl` 里的 `price` 写成 `102.0`。drive 按数值 102 认。
- 最新一根 K 线的收盘价是 102。入场价相同，空仓多头才会入场。
- 不要在这次运行上 drive `evaluate-and-place-orders`。那条路径要的是网格参数。
