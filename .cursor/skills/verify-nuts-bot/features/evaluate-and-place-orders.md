# 计算指标并挂单

启用的机器人在每个交易循环里同步账户、按 K 线算指标，条件通过后撤销当前挂单并提交开仓单。默认夹具下这是四笔 ETHUSDT 买单。

## Sub-features

- `indicator-long` 用默认 K 线得到多头指标。
- `open-grid` 在空仓时提交四笔开仓限价单。
- `report-to-nuts` 把「已挂单，等待成交」写到坚果日志流。

## How to get to it (user POV)

- 在坚果里启用机器人，配好策略参数，然后启动 worker。
- worker 自己循环，不需要再发一个「下单」命令。

## Driving it with verify-nuts-bot

Preconditions:

- 一次新的 `launch`（不带 `--disabled`）。
- `doctor` 为 `doctor: ok`，`robot_enabled: true`。
- 交易所夹具仍是默认空仓。有仓会走补仓或止盈止损，不是这条开仓路径。

- **启动启用的 worker。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch`。stdout 含 `READY=1`。
- **确认实例。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot doctor`。stdout 含 `doctor: ok` 和 `proxy_7890: absent`。
- **等待开仓循环。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive evaluate-and-place-orders`。退出码 0，stdout 含 `drive: ok`、`orders_placed: 4`、`log_orders_placed: yes`、`ws_order_log: yes`。
- **日志顺序。** `evidence/evaluate-and-place-orders/bot.stderr.txt` 含 `Robot is ready to start`、`Indicator {side: 1, rw:`、`Preparing open position orders...`、`Orders was placed, waiting for filling...`，并且没有 `Traceback`。
- **订单。** `orders.jsonl` 先有 `class` 为 `MockExchange` 的 `init`，`prepare` 的 `test_net` 为 false，`candles` 的 `period` 为 `1m`、`n` 为 201，然后第一笔 `cancel` 的 `n` 为 0，紧接着四笔 `place`：`pair` 为 `ETHUSDT`，`order_type` 为 `limit`，`side` 为 1，`qty` 为 0.3。
- **坚果侧。** `api-journal.jsonl` 的 `robotLog` 含 `已挂单，等待成交...`，并且有 POST ping。
- **没有打到交易所。** `sockets.txt` 和 `doctor.txt` 里没有到端口 `7890` 的连接，也没有非回环远端。`manifest.txt` 含 `result: PASS`。

## Gotchas

- 大约 10 秒后主循环会再跑一轮，撤掉刚才的单再挂一批。以 drive 写进 evidence 的 `orders.jsonl` 为准，不要等进程继续跑之后再去看内存里的未完成订单。
- 价格是策略交给交易所边界的原始浮点，可以带二进制尾巴。断言认交易对、方向、类型和数量，不认某一位之后的价格小数。
- 默认序列的指标是多头。若日志不是 `Indicator {side: 1, rw:`，开仓方向已经变了，这条不算通过。
- 这四笔单没有发到 Binance。套接字若出现 `7890` 或公网地址，结果作废。
- `maxRw`、`allowLong` 和空仓都是替身夹具的一部分。把夹具改宽松来躲避失败条件，不算这条路径通过。
