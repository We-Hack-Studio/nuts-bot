# 启动、登记并 ping

启动 worker 之后，它向坚果 API 认证、订阅自己的日志频道、拉下机器人和凭证，并开始每 5 秒 ping 一次。

## Sub-features

- `start-process` 跑通真实的 `main.py` 直到打出 `Robot is ready to start`。
- `ws-auth-sub` 发送 websocket `auth`，并订阅 `robot#9001.log`。
- `fetch-robot` 拉取机器人配置和凭证。
- `ping-loop` 向 `/api/v1/robots/9001/ping/` 发送 POST。

## How to get to it (user POV)

- 准备一份含 `robotId`、`restApiBaseUrl`、`wsApiUri`、`apiKey` 的配置，执行 `python main.py --config-file <file>`。
- 坚果侧机器人可以是启用的，也可以是关闭的。两条都能完成登记和 ping。

## Driving it with verify-nuts-bot

Preconditions:

- 仓库根目录没有另一个本技能启动的 bot。
- `127.0.0.1:8765` 空闲，或者已经设置了空闲的 `NUTS_BOT_VERIFY_PORT`。

- **启动。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch`。退出码 0，stdout 含 `READY=1`。
- **检查实例。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot doctor`。退出码 0，stdout 含 `doctor: ok`、`ready_log: yes`、`ping: yes`、`proxy_7890: absent`、`auth_rejected_without_key: yes`。
- **登记与 ping。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot drive start-register-ping`。退出码 0，stdout 含 `drive: ok`。`evidence/start-register-ping/bot.stderr.txt` 含 `Starting robot...` 和 `Robot is ready to start`。`orders.jsonl` 有 `event` 为 `proxy`、`proxy` 为空、`trust_env` 为 false 的记录，并且没有 `use_test_net` 或 `use_test_environment`。`api-journal.jsonl` 含 GET `/api/v1/robots/9001/`、GET `credentialKey`、POST `ping`、websocket `auth`，以及订阅主题 `robot#9001.log`。`robotLog` 文本含 `机器人正在启动...`。
- **关闭状态下同样登记。** 先 `cleanup`，再执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch --disabled`，然后 `drive start-register-ping`。退出码 0。ping 仍然出现。这个入口不要求出现挂单日志。

## Gotchas

- 就绪包含第一次 ping。进程刚打出 `Robot is ready to start` 时 ping 可能还要再等最多 5 秒。`launch` 会自己等到 ping。
- 凭证响应在替身日记里不落 body。证据里也不应出现 `verify-not-a-secret`。
- stderr 里的中文 websocket 文本通常是 `\u` 转义。认 `api-journal.jsonl`。
- 不要用仓库根的 `config.json`。
