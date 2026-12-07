#!/usr/bin/env python3
"""Local stand-in for the nuts HTTP and websocket API the SDK calls.

Routes match ``yufuquantsdk.clients``. poetry.lock resolves 94e84ba;
``clients.py`` is unchanged from 54ea379. This stand-in is verification
scaffolding, not the nuts service. It never forwards to an exchange.
The worker under test is still ``main.py``.
"""

import json
import os
from pathlib import Path

from aiohttp import web

HOST = "127.0.0.1"
PORT = int(os.environ["NUTS_BOT_VERIFY_PORT"])
API_KEY = os.environ["NUTS_BOT_VERIFY_API_KEY"]
ROBOT_ID = os.environ["NUTS_BOT_VERIFY_ROBOT_ID"]
JOURNAL = Path(os.environ["NUTS_BOT_VERIFY_API_JOURNAL"])
ENABLED_FILE = Path(os.environ["NUTS_BOT_VERIFY_ENABLED_FILE"])

PARAMETERS = {
    "openPosPercent": 0.01,
    "longAdditionDistance": 0.1,
    "shortAdditionDistance": 0.1,
    "maxLeverage": 3,
    "longTakeProfitDistance": 0.5,
    "shortTakeProfitDistance": 0.5,
    "longStopLossDistance": 10,
    "shortStopLossDistance": 10,
    "maxRw": 5.0,
    "maxOpenPosCount": 10,
    "trendFollowing": True,
    "allowLong": True,
    "allowShort": True,
    "candlePeriod": "1m",
    "restInterval": 0,
}
CREDENTIAL = {
    "api_key": "verify-not-a-real-key",
    "secret": "verify-not-a-secret",
    "passphrase": "",
}


def record(event):
    with JOURNAL.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")


def enabled():
    return ENABLED_FILE.read_text(encoding="utf-8").strip() == "1"


def robot_body():
    return {
        "id": int(ROBOT_ID),
        "enabled": enabled(),
        "test_net": False,
        "market_type": "linear_perpetual",
        "pair": "ETHUSDT",
        "target_currency": "USDT",
        "exchange": {"code": "binance", "name": "Binance"},
    }


def authorized(request):
    return request.headers.get("X-Api-Key") == API_KEY


def reject(request):
    record(
        {
            "kind": "rest",
            "method": request.method,
            "path": request.path,
            "status": 401,
        }
    )
    return web.json_response({"detail": "unauthorized"}, status=401)


async def read_json(request):
    text = await request.text()
    if not text:
        return None
    return json.loads(text)


async def get_robot(request):
    if not authorized(request):
        return reject(request)
    record({"kind": "rest", "method": "GET", "path": request.path, "status": 200})
    return web.json_response(robot_body())


async def get_credential(request):
    if not authorized(request):
        return reject(request)
    if os.environ.get("NUTS_BOT_VERIFY_CREDENTIAL_STATUS") == "403":
        record(
            {
                "kind": "rest",
                "method": "GET",
                "path": request.path,
                "status": 403,
            }
        )
        return web.json_response(
            {"detail": "实盘机器人需先完成模拟和币安模拟盘验证"},
            status=403,
        )
    record(
        {
            "kind": "rest",
            "method": "GET",
            "path": request.path,
            "status": 200,
            "note": "credential body omitted from journal",
        }
    )
    return web.json_response(CREDENTIAL)


def load_parameters():
    path = os.environ.get("NUTS_BOT_VERIFY_PARAMETERS_FILE")
    if not path:
        return PARAMETERS
    return json.loads(Path(path).read_text(encoding="utf-8"))


async def get_parameters(request):
    if not authorized(request):
        return reject(request)
    record({"kind": "rest", "method": "GET", "path": request.path, "status": 200})
    return web.json_response(load_parameters())


async def post_ping(request):
    if not authorized(request):
        return reject(request)
    record({"kind": "rest", "method": "POST", "path": request.path, "status": 200})
    return web.json_response({"ok": True})


async def patch_asset(request):
    if not authorized(request):
        return reject(request)
    body = await read_json(request)
    record(
        {
            "kind": "rest",
            "method": "PATCH",
            "path": request.path,
            "status": 200,
            "body": body,
        }
    )
    return web.json_response({"ok": True})


async def put_position(request):
    if not authorized(request):
        return reject(request)
    body = await read_json(request)
    record(
        {
            "kind": "rest",
            "method": "PUT",
            "path": request.path,
            "status": 200,
            "body": body,
        }
    )
    return web.json_response({"ok": True})


async def websocket(request):
    socket = web.WebSocketResponse()
    await socket.prepare(request)
    record({"kind": "ws", "event": "open", "path": request.path})
    async for message in socket:
        if message.type == web.WSMsgType.TEXT:
            record(
                {
                    "kind": "ws",
                    "event": "message",
                    "payload": json.loads(message.data),
                }
            )
        elif message.type == web.WSMsgType.ERROR:
            record({"kind": "ws", "event": "error"})
            break
    record({"kind": "ws", "event": "close"})
    return socket


def make_app():
    app = web.Application()
    prefix = f"/api/v1/robots/{ROBOT_ID}"
    app.router.add_get(prefix + "/", get_robot)
    app.router.add_get(prefix + "/credentialKey/", get_credential)
    app.router.add_get(prefix + "/strategyParameters/", get_parameters)
    app.router.add_post(prefix + "/ping/", post_ping)
    app.router.add_patch(prefix + "/assetRecord/", patch_asset)
    app.router.add_put(prefix + "/positionStore/", put_position)
    app.router.add_get("/ws/v1/streams/", websocket)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), host=HOST, port=PORT, print=lambda *_args: None, access_log=None)
