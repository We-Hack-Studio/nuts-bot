---
name: verify-nuts-bot
description: "Drive the nuts-bot exchange worker (poetry name dynamic-grid-strategy) through its real main.py loop. Use when proving startup, nuts API ping, balance/position sync, order submission, disable, or the periodic report without live exchange keys."
---

# Verify nuts-bot

nuts-bot 是坚果量化的交易所侧常驻 worker。用户不操作网页，而是准备一份 JSON 配置并运行 `python main.py --config-file <file>`。进程用 `yufuquantsdk` 连坚果 REST 和 websocket，向交易所拉行情、余额、持仓，再按动态网格策略挂单。

本技能只驱动这一条 worker。仓库里没有第二个用户入口。`bot/tests/` 是单元测试，不是验收路径。`bot/exchanges/binance.py` 底部的 `main()` 会连测试网，验收不要跑它。

验收命令都从仓库根目录执行：

```bash
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot <command>
```

一次 checkout 同时只跑一个 worker。`bot/log.py` 固定把日志写到仓库根的 `.logs/bot.log`，第二个进程会写进同一个文件。`launch` 发现已有本技能启动的 bot 时会拒绝。

不要使用仓库里的 `config.json`。它指向 `127.0.0.1:8000`，并且带有一把 API key。验收每次 `launch` 都会在运行目录里写一份新的配置，key 是 `verify-nuts-bot-<run-id>`。

## Launch

worker 离开坚果 API 无法进入可用状态。`Bot._prepare` 会先做 websocket `auth`/`sub`，再 `GET /robots/{id}/` 和 `GET /robots/{id}/credentialKey/`，然后 `exchange.prepare()`。这些调用失败时进程到不了 `Robot is ready to start`。本仓库没有随附的 nuts 服务。SDK 包名仍是 `yufuquantsdk`，来自 `https://github.com/We-Hack-Studio/nuts-sdk.git`（`poetry.lock` 的 `resolved_reference` 是 `94e84ba1ee0ac12ba889c6c744c951e54bb51ba4`，`clients.py` 与 `54ea379` 相同）。

因此 launch 做了这些事，后三项是相对「已装好 Python 3.9、poetry 能装上锁定依赖、旁边有真 nuts API、允许连交易所」的目标环境多出来的：

1. 用当前解释器创建 `/tmp/verify-nuts-bot-py`。若 `python3 -m venv` 因缺少 `ensurepip` 失败，先安装发行版的 `python3-venv`。这次证明用的虚拟机执行过 `sudo apt-get install -y python3.12-venv`。
2. 虚拟环境里还没有依赖时，执行：

```bash
/tmp/verify-nuts-bot-py/bin/python -m pip install 'pandas>=2.2.3,<3' 'ccxt>=4.5.6' aiohttp 'git+https://github.com/We-Hack-Studio/nuts-sdk.git@94e84ba1ee0ac12ba889c6c744c951e54bb51ba4' 'websockets>=10.4,<11'
```

这次安装跟锁对齐：`pandas` 用 `^2.2.3`（锁里是 2.3.3），`ccxt>=4.5.6` 与 `requirements.txt` 相同（锁在 Python >=3.10 上是 4.5.96，在 3.9 上是 4.5.64，两版都有 `enable_demo_trading`）。SDK 使用锁里的 `resolved_reference`，并带上它自己的 `httpx 0.14.3`。SDK 声明的 `websockets` 是 `>=8.1,<9`。8.1 在连接时把 `loop` 传给 `asyncio.Lock`，Python 3.10 起这个参数已经删除，所以 3.12 上套接字打不开，stderr 里会留下 `Traceback`。验收在 SDK 之后再装 `websockets>=10.4,<11`。10.4 仍提供 `WebSocketClientProtocol`。`requirements.txt` 里的 `wechat` 没有被 worker 导入，不安装。

3. 在 `127.0.0.1:8765`（可用 `NUTS_BOT_VERIFY_PORT` 改）启动 `scripts/standin.py`。它实现 SDK 实际请求的路径：`GET/PATCH/PUT/POST /api/v1/robots/9001/...` 和 `GET /ws/v1/streams/`。机器人 9001，`linear_perpetual`，`ETHUSDT`，`test_net` 为 false，默认 enabled。策略参数、201 根上涨 K 线、余额 1000 USDT、空仓都由这个替身和 mock 提供。
4. 用 `scripts/launch_bot.py` 启动真实的 `main.py`。启动前把 `bot.exchanges.EXCHANGE_TABLE["binance"]` 换成 `MockExchange`。工厂只返回 Binance。不替换的话，`prepare()` 会去连交易所。验收不允许那样做。生成的配置带 `"httpProxy": ""`，产品代码会调用 `configure_http_proxy("", trust_env=False)`，强制直连，不使用 `127.0.0.1:7890`。harness 还会从子进程环境里去掉 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`，并设置 `NO_PROXY=127.0.0.1,localhost,::1`。

`launch --disabled` 把替身里的机器人设为关闭，其余相同。

`launch --credential-denied` 只给替身进程设置 `NUTS_BOT_VERIFY_CREDENTIAL_STATUS=403`。替身的 `GET /api/v1/robots/9001/credentialKey/` 返回 403，`detail` 是「实盘机器人需先完成模拟和币安模拟盘验证」。worker 打出 `credentialKey refused:` 和这句正文后退出。这条命令不会等到 `Robot is ready to start`。成功时 stdout 含 `STOPPED=1`。`orders.jsonl` 没有 `auth` 事件。这条命令不设置指定价格参数，即使同时带了 `--limit-entry-exit`。同时带 `--close-breakdown` 也不写收盘参数，也不写收盘价文件。

`launch --limit-entry-exit` 在运行目录写入 `strategy-parameters.json`，内容是 `{"entry_price": 102, "exit_price": 110, "direction": 1, "amount": 0.2}`。只有替身进程拿到 `NUTS_BOT_VERIFY_PARAMETERS_FILE`。`state.env` 里 `LIMIT_ENTRY_EXIT=1`。默认 `launch` 不写这个文件，替身仍返回代码里的 `PARAMETERS`。`evaluate-and-place-orders` 仍看到网格参数，并仍期望 4 笔 ETHUSDT 限价买单，数量 0.3。

`launch --close-breakdown` 不能和 `--limit-entry-exit` 一起用。它写入的参数是 `{"lookback": 20, "exit_lookback": 10, "amount": 0.05, "trade_side": "short"}`。替身进程拿到这份参数。bot 进程另外拿到 `NUTS_BOT_VERIFY_CLOSES_FILE`，内容是 200 根收盘价 100 和最后一根 99。`state.env` 里 `CLOSE_BREAKDOWN=1`。默认 `launch` 不设置这个文件，mock 仍返回从 100 起每根加 0.01 的 201 根 K 线。

就绪的含义是可用，不是进程还活着。`launch` 会一直等到下面两条同时出现，最多 25 秒：

- bot 的 stderr 出现 `Robot is ready to start`（`_prepare` 已完成，交易上下文已打出）
- 替身日记里出现 `POST /api/v1/robots/9001/ping/`（5 秒一次的 ping 循环已经打到 API）

成功时 stdout 含 `READY=1`、`RUN_ID=`、`RUN_DIR=`、`PORT=`。运行目录在 `/tmp/verify-nuts-bot/runs/<run-id>/`。指针在 `/tmp/verify-nuts-bot/current`。

端口已被占用时 launch 直接失败，不会杀掉占用者。失败时 launch 会自己调用 cleanup，停掉它刚拉起的进程。

## Doctor

只读。任何看起来不对的时候先跑它，drive 之前也要是通过的。

```bash
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot doctor
```

通过时 stdout 第一行是 `doctor: ok`，并且同时满足：

- `bot_pid` 仍是这次启动的 `launch_bot.py`，命令行里带有这次运行目录下的 `config.json`
- `standin_pid` 仍是这次启动的 `standin.py`，并且在 `127.0.0.1:$PORT` 上监听
- bot 至少有一条到该端口的 ESTABLISHED 连接
- bot 和 stand-in 都没有连到端口 `7890`，也没有连到非回环地址
- stderr 含有 `Robot is ready to start`，替身日记含有 POST ping
- 用本次 key 调 `GET /api/v1/robots/9001/` 返回 200，且 `enabled` 与替身文件一致；错误 key 返回 401

退出码 0 是通过，1 是不通过。不要去驱动 doctor 没通过的实例。

## Drive

用户路径就是启动 worker，并由坚果 API 上的机器人开关和策略参数决定它做不做交易。没有浏览器。驱动命令：

```bash
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive <feature>
```

`feature` 只能是：

- `start-register-ping`
- `sync-balance-position`
- `evaluate-and-place-orders`
- `paper-limit-entry-exit`
- `paper-close-breakdown`
- `idle-when-disabled`
- `periodic-report`

`drive` 会先跑 doctor。doctor 失败就不做后面的动作。每个功能的前置条件、命令和终态写在 `features/` 里。默认 `launch` 是 enabled、空仓、ETHUSDT 永续，用来证明开仓挂单。`idle-when-disabled` 必须先 `launch --disabled`，或者在当前运行上执行 `fixture enabled false` 之后再 drive。drive 不会偷偷改开关来让自己通过。这条检查的是模拟替身：`MockExchange.is_live` 固定为 false，关闭分支不会撤单，也不会写出 `place`。实盘限额和关闭后的撤单、`reduceOnly` 平仓由 `pytest bot/tests/test_live_funds.py` 覆盖。不要在这条 drive 里调用币安。

改替身状态：

```bash
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot fixture enabled false
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot fixture position --side 1 --qty 1.5 --avg-price 340.1 --liq-price 280 --unrealized-pnl -1
```

`fixture` 只改本次运行目录里的文件。stand-in 每次 GET 机器人时重读开关；mock 每次拉余额和持仓时重读持仓文件。worker 要到下一次 `trade_once`（主循环约 10 秒）才会把新持仓抄进内存，`feedback_task` 再隔约 5 秒上传。

## Evidence

证明要留下动作和结果，不能只留最后一张静止快照。`drive` 把下面的文件写到：

`.cursor/skills/verify-nuts-bot/evidence/<feature>/`

- `bot.stderr.txt`：worker 控制台日志，含 `Starting robot...`、`Robot is ready to start`、指标和 `Orders was placed, waiting for filling...`。扩展名不用 `.log`，因为仓库 `.gitignore` 忽略 `*.log`，那样证明文件不会进入版本库。
- `api-journal.jsonl`：替身看到的 REST 和 websocket。挂单成功时其中有 `robotLog` 文本 `已挂单，等待成交...`
- `orders.jsonl`：交易所边界上的事件。开仓路径是先 `cancel` 且 `n` 为 0，随后四笔 `place`
- `sockets.txt`：捕获时 bot 进程的套接字
- `doctor.txt`：同一次捕获时的 doctor 报告
- `manifest.txt`：`result: PASS` 或 `FAIL`、feature、run id、git HEAD

复制进 evidence 之前会把本次 API key、`verify-not-a-real-key` 和 `verify-not-a-secret` 换成 `[redacted]`。

套接字是「没有打到交易所」的证据，不要只看 mock 的类名。通过的运行里，bot 的 ESTABLISHED 远端只能是 `127.0.0.1:<stand-in port>`，不能出现 `7890` 或任何非回环地址。`orders.jsonl` 里应有 `{"event": "init", "class": "MockExchange"}` 和 `prepare` 且 `test_net` 为 false。没有 `use_test_net`。

mock 记录的是策略提交给交易所边界的价格，没有走 ccxt 的 `price_to_precision`。浮点尾巴是策略算出来的，不是交易所回执。

## Cleanup

```bash
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot cleanup
```

只向本次 `state.env` 里记下的 `STANDIN_PID` 和 `BOT_PID` 发信号，而且 `/proc/<pid>/cmdline` 必须仍分别包含 `standin.py` 和 `launch_bot.py`。对不上就不动那个 pid。先 SIGTERM，约 3 秒后仍在才 SIGKILL。

然后删除 `/tmp/verify-nuts-bot/runs/<run-id>/` 和 `current` 指针。若 launch 时仓库里还没有 `.logs/`，cleanup 删掉这次生成的 `.logs/bot.log`，并在目录空了之后删掉 `.logs/`。原先就有的 `.logs/` 留下。

cleanup 不删除 `.cursor/skills/verify-nuts-bot/evidence/`，也不删除 `/tmp/verify-nuts-bot-py`。没有运行可清时退出码 0。

## Helpers

唯一面向操作的命令是 `scripts/verify-nuts-bot`，上面各节的子命令就是它的用法。它在第一次 `launch` / `doctor` / `drive` / `fixture` 时把自己换进 `/tmp/verify-nuts-bot-py`。`cleanup` 可以用系统 Python，避免为了停进程再装一遍依赖。

它拉起的两个进程，环境变量由 CLI 写入，不要手改：

```bash
PYTHONUNBUFFERED=1 \
NO_PROXY=127.0.0.1,localhost,::1 \
NUTS_BOT_VERIFY_PORT=8765 \
NUTS_BOT_VERIFY_API_KEY=verify-nuts-bot-<run-id> \
NUTS_BOT_VERIFY_ROBOT_ID=9001 \
NUTS_BOT_VERIFY_API_JOURNAL=/tmp/verify-nuts-bot/runs/<run-id>/api.jsonl \
NUTS_BOT_VERIFY_ENABLED_FILE=/tmp/verify-nuts-bot/runs/<run-id>/enabled \
/tmp/verify-nuts-bot-py/bin/python .cursor/skills/verify-nuts-bot/scripts/standin.py
```

```bash
PYTHONUNBUFFERED=1 \
PYTHONPATH=<repo>:<repo>/.cursor/skills/verify-nuts-bot/scripts \
NUTS_BOT_REPO=<repo> \
NUTS_BOT_VERIFY_SCRIPTS=<repo>/.cursor/skills/verify-nuts-bot/scripts \
NUTS_BOT_VERIFY_CONFIG=/tmp/verify-nuts-bot/runs/<run-id>/config.json \
NUTS_BOT_VERIFY_ORDER_JOURNAL=/tmp/verify-nuts-bot/runs/<run-id>/orders.jsonl \
NUTS_BOT_VERIFY_EXCHANGE_STATE=/tmp/verify-nuts-bot/runs/<run-id>/exchange_state.json \
NUTS_BOT_VERIFY_MOCK=1 \
NO_PROXY=127.0.0.1,localhost,::1 \
NUTS_BOT_VERIFY_PORT=8765 \
NUTS_BOT_VERIFY_API_KEY=verify-nuts-bot-<run-id> \
NUTS_BOT_VERIFY_ROBOT_ID=9001 \
NUTS_BOT_VERIFY_API_JOURNAL=/tmp/verify-nuts-bot/runs/<run-id>/api.jsonl \
NUTS_BOT_VERIFY_ENABLED_FILE=/tmp/verify-nuts-bot/runs/<run-id>/enabled \
/tmp/verify-nuts-bot-py/bin/python .cursor/skills/verify-nuts-bot/scripts/launch_bot.py \
  /tmp/verify-nuts-bot/runs/<run-id>/config.json
```

`launch_bot.py` 在缺少 `NUTS_BOT_VERIFY_MOCK=1` 时直接退出。`mock_exchange.py` 只被 `launch_bot.py` 导入。工作目录是仓库根，这样 `bot/log.py` 里的 `.logs/bot.log` 落在 checkout 里。

## Demo Trading

这一节只说明产品路径，不属于上面的 mock 证明，也不要在验收里执行。不要把 API key、secret 或 `.env` 写进仓库。

机器人的 `test_net` 为 true 时，`apply_exchange_network` 默认走 Binance Demo Trading：ccxt `enable_demo_trading(True)`，USD-M 主机是 `https://demo-fapi.binance.com`。这不是 `set_sandbox_mode`，也不是已停用的 `testnet.binancefuture.com`。

只有操作者明确要旧沙箱时才离开默认值。配置 `testNetMode` 为 `sandbox`（或 `testnet` / `test_net`）优先于环境变量 `NUTS_BOT_TEST_NET_MODE`。两者都空时是 `demo`。`test_net` 为 false 的生产机器人忽略这两个值，留在正式主机上。mock 替身的 `test_net` 就是 false，所以验收日记里不能出现 `use_test_net` 或 `use_test_environment`。

代理只来自配置 `httpProxy` 或环境变量 `NUTS_BOT_HTTP_PROXY`。配置里的 `httpProxy` 优先。空字符串强制直连并忽略 `HTTP_PROXY`。不要写回 `http://127.0.0.1:7890`。

`poetry.lock` 里的 ccxt 是 4.5.96（Python >=3.10）和 4.5.64（其余受支持的解释器），都提供 `enable_demo_trading`。只有安装的 ccxt 没有这个方法时，`use_demo_trading` 才抛 `ExchangeException`，并提示改用 `testNetMode=sandbox` 或安装 `ccxt>=4.5.6`。持仓风险优先调用 `fapiPrivateV2GetPositionRisk`。这些行为由 `bot/tests/test_exchange_network.py` 覆盖，不需要真实密钥，也不要为了看主机名去连交易所。

## Maintenance

功能图过期时用 `/maintain-verification-skill` 对这个目录做一次对照源码和实跑的校正。不要在那次校正里改产品代码。
