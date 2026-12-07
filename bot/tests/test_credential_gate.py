"""credentialKey HTTP 403 must stop the process before exchange auth."""

import os
import socket
import subprocess
import sys
import time

DETAIL = "实盘机器人需先完成模拟和币安模拟盘验证"


def _serve():
    from aiohttp import web

    port = int(os.environ["NUTS_BOT_GATE_PORT"])

    async def get_robot(_request):
        return web.json_response(
            {
                "id": 9001,
                "enabled": True,
                "test_net": False,
                "market_type": "linear_perpetual",
                "pair": "ETHUSDT",
                "target_currency": "USDT",
                "exchange": {"code": "binance", "name": "Binance"},
            }
        )

    async def get_credential(_request):
        return web.json_response({"detail": DETAIL}, status=403)

    async def websocket(request):
        socket_response = web.WebSocketResponse()
        await socket_response.prepare(request)
        async for message in socket_response:
            if message.type == web.WSMsgType.ERROR:
                break
        return socket_response

    app = web.Application()
    app.router.add_get("/api/v1/robots/9001/", get_robot)
    app.router.add_get("/api/v1/robots/9001/credentialKey/", get_credential)
    app.router.add_get("/ws/v1/streams/", websocket)
    web.run_app(
        app,
        host="127.0.0.1",
        port=port,
        print=lambda *_args: None,
        access_log=None,
    )


def _free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait_until_listening(proc, port):
    deadline = time.time() + 5
    while time.time() < deadline:
        if proc.poll() is not None:
            output = proc.stdout.read() if proc.stdout is not None else ""
            raise RuntimeError("gate server exited %s\n%s" % (proc.returncode, output))
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("gate server did not listen on 127.0.0.1:%s" % port)


def _stop_server(proc):
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3)


def _drain_bot_tasks():
    import asyncio

    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        return
    if loop.is_closed() or loop.is_running():
        return
    pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
    for task in pending:
        task.cancel()
    if pending:
        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))


if __name__ == "__main__":
    _serve()
else:
    import logging

    import pytest

    import main as bot_main
    from bot.exchanges import EXCHANGE_TABLE

    def test_credential_key_403_exits_before_exchange_auth(monkeypatch, caplog):
        port = _free_port()
        env = os.environ.copy()
        env["NUTS_BOT_GATE_PORT"] = str(port)
        server = subprocess.Popen(
            [sys.executable, __file__],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        calls = []
        network_calls = []

        class Spy:
            def __init__(self):
                calls.append("init")

            def configure_http_proxy(self, proxy, trust_env=False):
                calls.append("configure_http_proxy")

            def set_market_type(self, market_type):
                calls.append("set_market_type")

            def auth(self, credential_key):
                calls.append("auth")

            async def prepare(self):
                calls.append("prepare")

        monkeypatch.setitem(EXCHANGE_TABLE, "binance", Spy)
        original = bot_main.apply_exchange_network

        def record_network(*args, **kwargs):
            network_calls.append("apply_exchange_network")
            return original(*args, **kwargs)

        monkeypatch.setattr(bot_main, "apply_exchange_network", record_network)
        try:
            _wait_until_listening(server, port)
            bot = bot_main.Bot(
                {
                    "robotId": 9001,
                    "restApiBaseUrl": "http://127.0.0.1:%s/api/v1" % port,
                    "wsApiUri": "ws://127.0.0.1:%s/ws/v1/streams/" % port,
                    "apiKey": "gate-test-key",
                    "httpProxy": "",
                }
            )
            with caplog.at_level(logging.DEBUG, logger="bot"):
                with pytest.raises(SystemExit) as raised:
                    bot.run()
            assert raised.value.code == 1
            assert "init" not in calls
            assert "auth" not in calls
            assert "prepare" not in calls
            assert network_calls == []
            refused = [
                record.getMessage()
                for record in caplog.records
                if record.name == "bot" and record.getMessage().startswith("credentialKey refused:")
            ]
            assert refused == ["credentialKey refused: %s" % DETAIL]
            assert "Robot is ready to start" not in caplog.text
        finally:
            _stop_server(server)
            _drain_bot_tasks()
