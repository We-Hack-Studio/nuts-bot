# 凭证被拒绝时退出

坚果对还没完成模拟和币安模拟盘验证的实盘机器人，`GET /robots/{id}/credentialKey/` 返回 403。worker 记下拒绝原因并退出，不向交易所认证。

## Sub-features

- `stop-on-403` 在 credentialKey 返回 403 时结束进程。
- `log-refusal` 打出 `credentialKey refused:` 和「实盘机器人需先完成模拟和币安模拟盘验证」。
- `skip-exchange-auth` 不产生交易所 `auth` 事件。

## How to get to it (user POV)

- 准备一份含 `robotId`、`restApiBaseUrl`、`wsApiUri`、`apiKey` 的配置，执行 `python main.py --config-file <file>`。
- 坚果对该实盘机器人的 credentialKey 返回 403，`detail` 为「实盘机器人需先完成模拟和币安模拟盘验证」。
- 进程退出。日志里有这句拒绝，没有 `Robot is ready to start`。

## Driving it with verify-nuts-bot

Preconditions:

- 仓库根目录没有另一个本技能启动的 bot。
- `127.0.0.1:8765` 空闲，或者已经设置了空闲的 `NUTS_BOT_VERIFY_PORT`。

- **拒绝凭证。** 执行 `.cursor/skills/verify-nuts-bot/scripts/verify-nuts-bot launch --credential-denied`。退出码 0，stdout 含 `STOPPED=1`。bot 的 stderr 含 `credentialKey refused:` 和「实盘机器人需先完成模拟和币安模拟盘验证」，不含 `Robot is ready to start`。`orders.jsonl` 没有 `auth` 事件，也没有 `prepare`、`use_test_net`、`use_test_environment`。替身日记里 GET credentialKey 的 status 是 403。

## Gotchas

- 进程会退出。不要对这次运行执行 `doctor` 或 `drive`。这两条都要求 bot 仍在，并且日志里有 `Robot is ready to start`。
- 成功时打印 `STOPPED=1`，不打印 `READY=1`。
- 套接字只采样一次。进程如果在采样前已经退出，不因此失败。端口 `7890` 或非回环对端则失败。
