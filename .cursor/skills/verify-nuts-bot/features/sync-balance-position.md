# 同步余额和持仓

worker 从交易所读余额和持仓，再写回坚果：余额走 `PATCH /assetRecord/`，持仓走 `PUT /positionStore/`，并在 websocket 上广播 `robotPositionStore`。

## Sub-features

- `sync-flat` 在空仓时上传余额，并把持仓仓库写成空数组。
- `sync-open` 在持仓方向不是 0 时上传一条持仓。

## How to get to it (user POV)

- 启用机器人并启动 worker。主循环会先同步余额和持仓，反馈任务大约每 5 秒上传一次。
- 交易所上的持仓变化后，下一次交易循环会把它抄走，再由反馈任务上传。

## Driving it with verify-nuts-bot

Preconditions:

- `doctor` 为 `doctor: ok`。
- 机器人是启用的。关闭时 `trade_once` 不会跑，持仓字典是空的，反馈任务会在读 `position["side"]` 时抛异常，上传不会发生。

- **空仓。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch`，然后 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive sync-balance-position`。退出码 0。`api-journal.jsonl` 里有 `PATCH /assetRecord/`，body 为 `{"total_balance": 1000.0}`，以及 `PUT /positionStore/`，body 为 `[]`。websocket 有 `robotPositionStore`，`positions` 为 `[]`。
- **有仓。** 在同一次启用的运行上执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot fixture position --side 1 --qty 1.5 --avg-price 340.1 --liq-price 280 --unrealized-pnl -1`，再执行 `drive sync-balance-position`。退出码 0。最新的 `PUT /positionStore/` body 是一条记录：`side` 1、`qty` 1.5、`avgPrice` 340.1、`liqPrice` 280、`unrealizedPnl` -1。这最多要等下一轮 `trade_once`（约 10 秒）加上反馈间隔（约 5 秒）。

## Gotchas

- 空仓上传的是 `[]`，不是一条数量为 0 的持仓。只看到余额补丁还不够。
- 有仓时 `ensure_order` 会先补止盈止损单。那是持仓同步的伴随动作，不能把它当成同步失败。
- 关闭状态下这条路径到不了。先重新 `launch`，不要在关闭的实例上把断言改成「允许缺少 PUT」。
- 反馈任务先睡 5 秒。启动后立刻看日记会还没有 PATCH。
