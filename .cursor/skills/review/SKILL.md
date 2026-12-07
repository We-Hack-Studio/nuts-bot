---
name: review
description: "坚果量化 nuts-bot（交易所侧 worker，Poetry 包名 dynamic-grid-strategy）的 PR 或分支已经可审、还没请人合并时使用。审查测试、verify-nuts-bot 验收和爆炸范围，并给出中文合并建议。本技能不执行合并。"
---

# 审查 nuts-bot

坚果量化的交易所侧 worker 在本仓库。用户准备 JSON 配置，然后从仓库根目录运行 `python main.py --config-file config.json`。`--config-file` 的默认值就是 `config.json`。进程通过 `yufuquantsdk` 连坚果 REST 和 websocket，向交易所拉行情、余额、持仓，再按动态网格策略挂单。仓库里没有第二个用户入口，也没有 `.github/` 工作流。历史上没有 CI。GitHub Actions 变绿不能当作证据，因为这条流水线不存在。

在分支或 PR 已经可审、准备请人合并之前做这次审查。Cursor 里切换到自定义模式 `review`（模式名就是本目录名）。也可以要求代理按本文件审查。对照官方 `develop`（`origin/HEAD` 指向 `origin/develop`）。

本模式只审查。不改产品代码，不改 `.cursor/skills/verify-nuts-bot/`，不把审查时生成的证据提交进被审分支，不执行 `git merge` 或 `gh pr merge`。合并要等人明确同意。

## 先拿到 diff

在仓库根目录：

```bash
git fetch origin develop
git diff --stat origin/develop...HEAD
git log --oneline origin/develop..HEAD
git diff origin/develop...HEAD
```

三点 diff 是相对 `develop` 合并基线的改动。审查对象是这份 diff 里的行为变化，包括 diff 没写明、但调用方会观察到的那一部分。

## 按这些名字借用做法

不要把上游技能的全文贴进本文件或审查回复。审查时按名字应用：

- `/blast-radius`：找出这次改动会在别处弄坏什么。多数看起来危险的改动，安全只依赖一条事实。把时间花在这条事实上。用运行代码证明它，不要靠论证。回复里写清：它做了什么（含不明显的部分）、安全所依赖的那一条事实（已证明或未证明）、已确认的风险、已排除的风险、合并前最便宜的检查。
- `/principle-prove-it-works`：成功必须来自一条真实命令、一条真实流程，或一份已经落盘的结果。构建通过、pytest 退出码单独成立、文件时间戳、以及「应该可以」都不算。
- `/principle-test-behavior-not-implementation`：测试断言调用方能观察到的结果，这样行为坏了测试会失败，只改内部实现时测试仍通过。对本仓库，调用方是 `main.py` 里的 worker、坚果 API 上的请求，以及交易所边界上的订单、主机和网络模式。私有辅助函数的调用次数和内部顺序不是行为。
- `/verify-nuts-bot`：官方验收路径，正文在 `.cursor/skills/verify-nuts-bot/SKILL.md`，功能索引在 `.cursor/skills/verify-nuts-bot/features/README.md`。`bot/tests/` 是单元测试，不是验收路径。

`/blast-radius` 把一条事实的把握分成五层：嘴上说的、指出了 `file:line`、走通失败路径并说明到不了、跑了事实不成立就会失败的命令、在正在运行的 worker 里复现。合并建议里的那条安全事实至少要到「跑了」。做不到就写「未证明」，并因此不建议合并，除非这次 diff 碰不到那条事实。

## 仓库里已经钉死的事实

审查任何一次 diff 都先核对下面这些事实还在不在。它们是本仓库的不变量，不是某次 PR 的安全事实的替代品。某次 PR 自己的那条安全事实仍要单独找、单独跑。

生产机器人留在正式主机。`bot/exchanges/base.py` 的 `apply_exchange_network` 在 `test_net` 为 false 时直接返回，不调用 `use_test_net` 或 `enable_demo_trading`。`main.py` 的 `Bot._prepare` 用 `bool(robot["test_net"])` 调用它。对应测试是 `bot/tests/test_exchange_network.py` 的 `test_production_robot_does_not_select_demo_or_sandbox`。

测试网默认是 Binance Demo Trading，不是旧沙箱。`test_net` 为 true 且配置和环境都没指定模式时，走 `enable_demo_trading(True)`，USD-M 主机是 `https://demo-fapi.binance.com`。`set_sandbox_mode` 和 `testnet.binancefuture.com` 只属于显式的旧沙箱。配置 `testNetMode` 为 `sandbox`（或 `testnet` / `test_net`）优先于环境变量 `NUTS_BOT_TEST_NET_MODE`。两者都空时是 `demo`。未知模式抛 `ImproperConfig`。对应测试：`test_test_net_defaults_to_demo_trading`、`test_runtime_config_selects_legacy_sandbox_over_env`、`test_env_selects_legacy_sandbox_names`、`test_unknown_network_mode_is_rejected`、`test_demo_trading_and_sandbox_hit_different_hosts`、`test_missing_enable_demo_trading_is_an_exchange_error`。最后这条要求缺少 `enable_demo_trading` 时抛 `ExchangeException`，而不是悄悄退回沙箱。

`poetry.lock` 里的 ccxt 是 4.5.96（Python >=3.10）和 4.5.64（其余受支持的解释器），两版都有 `enable_demo_trading`。`pyproject.toml` 要求 `ccxt = "^4.5.6"`，`requirements.txt` 是 `ccxt>=4.5.6`。SDK 锁在 `https://github.com/We-Hack-Studio/nuts-sdk.git` 的 `94e84ba1ee0ac12ba889c6c744c951e54bb51ba4`。

代理不是 `127.0.0.1:7890`。空的 `httpProxy` 强制直连。`test_binance_does_not_hardcode_local_proxy` 断言代理字符串里没有 `7890`。

验收 mock 的机器人 `test_net` 为 false。证据里的 `orders.jsonl` 应有 `{"event": "init", "class": "MockExchange"}`，以及 `prepare` 且 `test_net` 为 false，并且没有 `use_test_net` 或 `use_test_environment`。套接字里的 ESTABLISHED 远端只能是 `127.0.0.1:8765`，或者 `NUTS_BOT_VERIFY_PORT` 改过之后的那个回环端口。

`develop` 上的 `config.json` 已经有字段 `apiKey`，REST 和 websocket 指向 `127.0.0.1:8000`。审查引用这份文件时只写字段名和地址，不写 key 的值，也不要把它交给 worker。`.gitignore` 忽略 `.env`。

## 问题 1：新行为有没有测试，够不够

单元测试在 `bot/tests/`。仓库根目录、在已经能 `import pandas` 和 `import ccxt` 的环境里执行：

```bash
pytest bot/tests
```

pytest 不在 `pyproject.toml` 的依赖里（`[tool.poetry.dev-dependencies]` 是空的），也不在 `requirements.txt` 或 `poetry.lock` 里。环境里没有 pytest 时，先在这个环境安装 pytest，再执行上面同一条命令。`pytest` 不在 `PATH` 上、但模块已安装时，等价命令是 `python3 -m pytest bot/tests`。不要为了审查把 pytest 写进锁文件。

写本技能时，在装有 pandas、ccxt 和 pytest 的 Python 3.12 上，对 `develop` 的 `6e044ba` 执行 `pytest bot/tests`，结果是 `50 passed`。被审分支增删了用例时，结论写这次实际的通过数和失败数，不要照抄 50。没有 `[tool.pytest.ini_options]`、`pytest.ini`、`setup.cfg`、`tox.ini` 或 coverage 配置。`.gitignore` 里的 `.coverage`、`htmlcov/`、`.pytest_cache/` 来自通用 Python 模板，不是覆盖率门禁。不要发明百分比门槛。

「够」的意思是：新的或改过的行为有一条测试会在这个行为坏掉时失败。用 `/principle-test-behavior-not-implementation` 看每条新测试。期望值要从需求来，不能由被测代码现场算出来，也不能只断言测试自己造的数据。交易所真正收到的主机、订单参数、错误类型是行为。

现有文件和它们覆盖的调用方行为：

- `bot/tests/test_exchange_network.py`：工厂仍指向 `Binance`；生产机器人不进入 demo 或沙箱；测试网默认 demo；沙箱名字和配置优先于环境变量；未知模式被拒绝；线性永续不选成现货；精度；代理不写死 `7890`；demo-fapi 与旧 testnet 主机不同；缺少 `enable_demo_trading` 是 `ExchangeException`；持仓优先 `fapiPrivateV2GetPositionRisk`，旧 v1 的 `-5000` 会暴露出来。
- `bot/tests/test_strategy.py`：斐波那契限价单的价格和数量、止损、止盈、store 同步、开仓和加仓订单列表，以及 `TestShouldTrade` 对调用方返回的 `code` 和 `reason`。
- `bot/tests/test_side_math.py`：`Side` 取反，以及多空对价格偏移的影响。收集到的函数名是 `test`。
- `bot/tests/test_utils_math.py`：`fib` 的前 8 项。
- `bot/tests/bybit_precision.py`：不是 pytest 用例。默认收集规则是 `test_*.py` 和 `*_test.py`，这个文件不在其中。它的 `main` 会 `load_markets` 去连 Bybit。不要把它当测试或验收。

网络或 Demo 相关的 diff，除了全套以外，把对应文件再跑一次，方便在结论里引用失败点：

```bash
pytest bot/tests/test_exchange_network.py
```

没有新增或修改测试时，只能在下面三种 diff 里算可接受，并且要在结论里写明是哪一种：

- 只改了说明或注释，没有改 `.py`、锁文件、验收脚本和功能判定。
- 只改了 `.cursor/skills/` 下的说明，验收脚本（`scripts/verify-nuts-bot`、`launch_bot.py`、`standin.py`、`mock_exchange.py`）和 `features/` 里的通过条件都没变。
- 只改了 `poetry.lock`（以及仅仅为了同一锁定结果而动的 `pyproject.toml` / `requirements.txt`），并且 worker 会导入的 pandas、ccxt、yufuquantsdk 解析版本都没变。版本变了，缺测试就是合并阻塞，除非现有测试已经覆盖调用方能观察到的新行为，而且这次审查跑过它们。

除这三种以外，该加的测试没加，就是合并阻塞。只改了技能脚本或功能判定时，单元测试可以不新增，但问题 2 的验收必须跑，不能借用「只是技能」把两个问题一起跳过。

## 问题 2：验收有没有走 `/verify-nuts-bot`

官方验收是仓库根目录的：

```bash
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot doctor
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive evaluate-and-place-orders
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot cleanup
```

子命令只有 `launch`（可加 `--disabled`）、`doctor`、`drive`、`fixture`、`cleanup`。`drive` 的功能名只有 `start-register-ping`、`sync-balance-position`、`evaluate-and-place-orders`、`idle-when-disabled`、`periodic-report`。

一次 checkout 只跑一个 worker。`bot/log.py` 把日志写到仓库根的 `.logs/bot.log`。不要使用仓库里的 `config.json`。`launch` 会在 `/tmp/verify-nuts-bot/runs/<run-id>/` 写一份新配置，key 形如 `verify-nuts-bot-<run-id>`，并带 `"httpProxy": ""`。

mock 约束，审查证据时逐条核对：

- 替身 API 在 `127.0.0.1`，默认端口 `8765`。换端口只能用 `NUTS_BOT_VERIFY_PORT`。
- `launch_bot.py` 在环境变量 `NUTS_BOT_VERIFY_MOCK` 不是 `1` 时直接退出。这个变量由验收 CLI 写给子进程，不要手改，也不要绕过 CLI 去起 `launch_bot.py`。
- 拒绝端口 `7890`。doctor 通过时 stdout 含 `proxy_7890: absent`。bot 和替身都没有连到 `7890`，也没有连到非回环地址。
- 套接字证明以 doctor 和 `sockets.txt` 为准，不要只看 `MockExchange` 这个类名。
- 复制进 evidence 之前，本次 API key、`verify-not-a-real-key` 和 `verify-not-a-secret` 会被换成 `[redacted]`。审查回复里保持这样，不要把运行目录里的原始 key 抄出来。

改动碰到 worker 启动、坚果 API、订单、持仓、交易所联网或 Demo Trading 时，必须跑或明确要求跑完整条路径：`launch`、`doctor`、`drive`、阅读 evidence、`cleanup`。只跑其中一段不算验收。doctor 不是通过（stdout 第一行 `doctor: ok`，退出码 0）就不要 drive。

先读对应功能文件里的 `Driving it with verify-nuts-bot`，再按字面执行。功能名和入口：

- 启动、登记、websocket、拉机器人、拉凭证、第一次 ping：`start-register-ping`。命令是 `launch`，然后 `doctor`，然后 `drive start-register-ping`。关闭状态下的登记是先 `cleanup`，再 `launch --disabled`，再 drive。
- 余额和持仓上传：`sync-balance-position`。空仓用默认 `launch` 后 drive。有仓在同一次启用的运行上执行 `fixture position --side 1 --qty 1.5 --avg-price 340.1 --liq-price 280 --unrealized-pnl -1`，再 drive。
- 启用后的开仓四笔限价单：`evaluate-and-place-orders`。`launch` 不带 `--disabled`，然后 `doctor`，然后 drive。通过时 stdout 含 `drive: ok` 和 `orders_placed: 4`。
- 关闭后不再下单：`idle-when-disabled`。启动时关闭用 `launch --disabled`。运行中关闭是另一次启用的 `launch` 之后 `fixture enabled false`，再 drive。drive 不会自己改开关。
- 大约 30 秒一次的汇报：`periodic-report`。`launch` 之后 drive。这条命令最多等 45 秒。

diff 碰到哪条，就跑哪条，外加它的前置条件里点名的那条。只改了 `Bot._prepare` 的网络选择、还没改下单数学时，至少跑 `start-register-ping`，并在 `orders.jsonl` 里核对 `test_net` 仍是 false、没有 `use_test_net`。改了策略挂单或撤单，就跑 `evaluate-and-place-orders`；如果关闭路径的判定也变了，再跑 `idle-when-disabled`。改了余额或持仓上传，就跑 `sync-balance-position` 的空仓和有仓。改了 `report()`，就跑 `periodic-report`。

证据目录是 `.cursor/skills/verify-nuts-bot/evidence/` 下面与功能同名的那一层，例如 `evidence/evaluate-and-place-orders/`。cleanup 之后还在。通过要同时有：

- `manifest.txt` 里的 `result: PASS`、feature、run id、git HEAD
- `doctor.txt`
- `bot.stderr.txt`（含 `Robot is ready to start`；开仓路径还有挂单日志）
- `api-journal.jsonl`
- `orders.jsonl`
- `sockets.txt`

结论里引用这些文件里的结果行。没有 `result: PASS` 就是这条验收没过。`/principle-prove-it-works`：不要用「脚本退出码曾经是 0」代替打开这些文件。

跑完写进结论之后执行：

```bash
.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot cleanup
```

cleanup 只停这次 `state.env` 里的 pid，不删 evidence，不删 `/tmp/verify-nuts-bot-py`。

验收不适用时，在结论里写原因，不能省略这个问题。适用的原因包括：diff 只动了与 worker 无关的说明；技能说明改了但脚本和通过条件没变，而且产品路径没变；锁文件里 pandas、ccxt、yufuquantsdk 的解析版本没变。脚本、替身、mock 或功能通过条件变了，验收路径本身就是被审对象，必须跑受影响的 feature。

不要把 `bot/exchanges/binance.py` 底部的 `main()` 当验收，也不要执行 `python bot/exchanges/binance.py`。那个 `main()` 会 `use_demo_trading()`、`prepare()` 并下单，仓库里的 key 和 secret 是空字符串，而且它会连交易所。

### 有资金的 Binance Demo 下单

mock 在 `main.py` 之前把 `EXCHANGE_TABLE["binance"]` 换成 `MockExchange`，所以验收不会向币安发出下单。`test_exchange_network.py` 能在不使用密钥的情况下断言主机和模式。这两条都代替不了「一笔真实 Demo 单被接受」。

交易所、凭证或联网改动必须额外写明：要不要在 mock 之外再做一笔有资金的 Binance Demo 下单证明。

需要这笔证明的情况：diff 改变了 mock 替换掉的那一层真实请求。包括 `place_order`、`place_orders_batch`、撤单、签名参数、`credentialKey` 填进 ccxt 的方式、`enable_demo_trading` 或主机选择在单元测试没覆盖到的分支，以及 `poetry.lock` 里 ccxt 解析版本变了且现有测试没有把新版本的下单结果跑出来。

不需要的情况：改动停在策略算出来的订单上，mock 的 `orders.jsonl` 能看到这些订单；或者只改了坚果 API 的登记、ping、上传；或者主机和模式的变化已经由 `test_demo_trading_and_sandbox_hit_different_hosts` 和 `test_production_robot_does_not_select_demo_or_sandbox` 跑过，且请求体没有变。结论里写「不需要」和原因。

本仓库没有「有资金 Demo 下单」的命令。需要时把它写进第 3 点，由对方在自己的环境用未入库的密钥完成。审查不收集、不打印、不提交 API key 或 secret。

## 始终检查的三件危险事

读完 diff 就做，结果写进结论，不要等到爆炸范围一节再想起来。

密钥。通读新增行，查找 `apiKey`、`api_key`、`secret`、`password`、私钥块，以及把用户名写进 URL 的代理。命中时只写文件和行号，不写值。`config.json` 里已有的 key 不要复述。diff 里出现 `.env`、真实密钥或 `http://127.0.0.1:7890` 是合并阻塞。

生产机器人。`test_net` 为 false 的路径必须留在正式主机上。diff 若让生产机器人调用 `use_demo_trading`、`use_test_net`、`set_sandbox_mode`，或把正式主机改成 `demo-fapi.binance.com` / `testnet.binancefuture.com`，这是合并阻塞。证明先跑：

```bash
pytest bot/tests/test_exchange_network.py::test_production_robot_does_not_select_demo_or_sandbox
```

这条测试只证明 `apply_exchange_network` 没有选择 demo 或沙箱。diff 碰到 `bot/exchanges/`、`main.py` 里的 `_prepare`，或 `poetry.lock` 里的 ccxt 版本时，再在仓库根目录、能导入 ccxt 的环境里跑下面这段。它只构造本地的 `Binance()`，调用 `set_market_type` 和 `apply_exchange_network(..., False, ...)`，然后打印 ccxt 自己的 URL 表。不要调用 `prepare()`，不要连交易所，也不要读 `config.json`。

```bash
python3 - <<'PY'
from bot.exchanges.binance import Binance
from bot.exchanges.base import apply_exchange_network
import asyncio

exchange = Binance()
try:
    exchange.set_market_type("linear_perpetual")
    mode = apply_exchange_network(exchange, False, {"testNetMode": "demo"}, {})
    fapi = exchange._ccxt_exchange.urls["api"]["fapiPublic"]
    print("mode", mode)
    print("fapiPublic", fapi)
    print("enableDemoTrading", exchange._ccxt_exchange.options.get("enableDemoTrading"))
    print("sandboxMode", exchange._ccxt_exchange.options.get("sandboxMode"))
    assert mode is None
    assert fapi.startswith("https://fapi.binance.com/")
    assert "demo-fapi.binance.com" not in fapi
    assert "testnet.binancefuture.com" not in fapi
    assert exchange._ccxt_exchange.options.get("enableDemoTrading") is not True
    assert exchange._ccxt_exchange.options.get("sandboxMode") is not True
finally:
    asyncio.run(exchange.close())
PY
```

依赖若装在虚拟环境里，用那个环境的解释器替换 `python3`。验收环境是 `/tmp/verify-nuts-bot-py/bin/python`。不要换一个没有 ccxt 的解释器。

写本技能时，用 `poetry.lock` 在 Python >=3.10 上的 ccxt 4.5.96 跑这段，输出是 `mode None`、`fapiPublic https://fapi.binance.com/fapi/v1`、`enableDemoTrading None`、`sandboxMode False`。断言看的是正式主机 `fapi.binance.com`，以及没有 demo-fapi、没有旧 testnet、没有打开 demo 或 sandbox 标志。断言失败就是生产机器人离开了正式主机，合并阻塞。把这次的四行输出摘要写进安全事实。

Demo 不要退回旧沙箱。`test_net` 为 true 且没有显式 `testNetMode=sandbox`（或 `testnet` / `test_net`）时，必须仍是 `enable_demo_trading` 和 `demo-fapi.binance.com`。把默认改回 `set_sandbox_mode` 或 `testnet.binancefuture.com` 是合并阻塞。显式沙箱可以留下，但必须仍是 opt-in，不能变成默认。证明：

```bash
pytest bot/tests/test_exchange_network.py::test_test_net_defaults_to_demo_trading bot/tests/test_exchange_network.py::test_demo_trading_and_sandbox_hit_different_hosts
```

## 问题 3：爆炸范围，以及是否建议合并

按 `/blast-radius` 审查这次 diff，不要只列出 grep 能找到的调用方。读改动的符号、它现在做得不同的事，以及库的实际版本（本仓库以 `poetry.lock` 为准）。然后找出安全所依赖的那一条事实，并跑代码证明。已确认的风险写清怎么坏、`file:line`、可能性和代价、怎么检查。已排除的风险单独写，并写清排除的依据。没有调用方也是结果，不要编造调用方。

合并前最便宜的检查必须是一条这个仓库里能执行的命令或一条 verify feature，而且它会在真正的回归上失败。典型的便宜检查是：网络 diff 跑上面的 pytest 节点；订单 diff 跑 `drive evaluate-and-place-orders` 并核对 `orders_placed: 4`；生产主机 diff 跑 `test_production_robot_does_not_select_demo_or_sandbox`。

建议合并只在同时满足时给出：问题 1 不是阻塞，问题 2 有证据或有适用的不适用理由，密钥检查通过，生产机器人和 Demo 默认值没有退回，安全事实已用运行证明。任何一条不是这样，结论就是有阻塞，不建议合并。建议不等于合并。

## 给人看的写法

审查回复用中文，并且使用下面这个编号列表。三个问题都要出现在这三节里面。问题 1 和问题 2 放在第 1 节。问题 3 放在第 2 节。不要另起一套标题，也不要省略某一节。

1. 结论（有无阻塞，是否建议合并）。写上 `pytest bot/tests` 这次的通过数和失败数；新行为是否有会失败的测试，或者缺测试为什么可接受（说明、技能、锁文件三种之一）或为什么是阻塞。写上 `/verify-nuts-bot` 跑了哪些 feature、`manifest.txt` 的 `result` 和证据路径；不适用则写原因。写上有资金的 Demo 下单需要还是不需要，以及原因。写上密钥、生产主机、Demo 默认值的检查结果。
2. 爆炸范围（按 blast-radius：安全依赖于哪一条事实，是否已用运行证明，还有哪些风险）。依次写：它做了什么；那一条安全事实，以及证明停在哪一层（已跑过的命令和结果，或「未证明」）；已确认的风险；已排除的风险；合并前最便宜的检查。
3. 需要对方决定的事项（例如是否同意合并）。至少包括是否同意合并。若还需要对方在自己的环境做有资金的 Demo 下单，写在这里，并说明审查不能代跑、也不能接收密钥。没有别的事项时，这一节只保留合并同意这一项。

回复里不要出现 API key、secret、`.env` 的内容，或未打码的 `verify-nuts-bot-<run-id>`。
