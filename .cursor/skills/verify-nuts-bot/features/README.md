# nuts-bot 验收图

先读本索引，再按对应的功能文件驱动 worker。命令都从 nuts-bot 仓库根目录执行。

## 基线

- 一次只跑一个验证 worker。`launch` 在已有 bot pid 时会拒绝。
- 默认地址是 `http://127.0.0.1:8765` 和 `ws://127.0.0.1:8765/ws/v1/streams/`。换端口时设置 `NUTS_BOT_VERIFY_PORT`。
- 机器人编号固定为 `9001`，交易对 `ETHUSDT`，`linear_perpetual`，计价币 `USDT`，`test_net` 为 false。
- 默认 `launch` 启用机器人，交易所余额 1000 USDT，持仓为空。K 线是 201 根 1 分钟线，收盘价从 100 起每根加 0.01。最新价 100，卖一 100.01，买一 99.99。
- 不要把仓库里的 `config.json` 交给 worker。`launch` 写入的配置含 `"httpProxy": ""`，用来强制直连。
- 验收子进程会清掉 `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY`。套接字里出现非回环地址或端口 `7890` 时，证明无效。
- 先跑 `doctor`，只驱动这次 `launch` 启动的实例。
- 证据目录 `.cursor/skills/verify-nuts-bot/evidence/` 在 cleanup 之后仍然保留。

## 驱动约定

- 每个功能从自己的前置条件写明的状态开始。默认是一次新的 `launch`。
- 命令按字面执行，不要改机器人编号、交易对或日志句子。
- 中文日志以 worker 实际打出的句子为准。关闭状态的英文日志就是 `Robot it not enabled`。
- websocket 上的中文在 bot stderr 里经常是 `\uXXXX` 转义；以 `api-journal.jsonl` 里的 `robotLog` 文本为准。
- cleanup 只停这次启动的 pid，不删证据。

## 证明和跳过

- 同时留下动作（日志顺序、日记里的请求）和结果（挂出的订单、上传的余额或持仓）。
- 套接字里出现 `7890` 或非回环地址时，这次证明无效。
- 前置条件不满足就停，并把原因写进该功能的 Gotchas 能对上的那一条。不要改夹具来换一条更容易过的路径。
- 没有驱动到的入口不要记成已验证。

## 功能文件

每个功能文件以标题和一段用户可见行为开头，然后按这个顺序只有四个二级标题：`Sub-features`、`How to get to it (user POV)`、`Driving it with verify-nuts-bot`、`Gotchas`。

## 功能

- [启动、登记并 ping](./start-register-ping.md) 覆盖进程启动、websocket 认证与订阅、拉取机器人和凭证、以及第一次 ping。
- [凭证被拒绝时退出](./credential-key-refused.md) 覆盖 credentialKey 返回 403 时进程退出。`orders.jsonl` 没有 `auth` 事件。
- [同步余额和持仓](./sync-balance-position.md) 覆盖空仓和有仓两种上传结果。
- [计算指标并挂单](./evaluate-and-place-orders.md) 覆盖启用状态下的开仓四笔限价单。
- [指定价格入场出场](./paper-limit-entry-exit.md) 覆盖空仓时按入场价挂一笔限价单，以及下一轮不再改单。
- [收盘跌破做空](./paper-close-breakdown.md) 覆盖空仓时按触发收盘价挂一笔卖出限价单，以及下一轮不再改单。
- [关闭后不再交易](./idle-when-disabled.md) 覆盖启动时关闭，以及运行中被关掉之后不再新增订单。
- [定期汇报](./periodic-report.md) 覆盖约 30 秒一次的总况、持仓和 Store 日志。
