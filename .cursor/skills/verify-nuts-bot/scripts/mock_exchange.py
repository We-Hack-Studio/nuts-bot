#!/usr/bin/env python3
"""In-process exchange used only by the verification launcher.

It implements the methods ``main.py`` and ``Strategy`` call. It does not
construct ``ccxt.Exchange``, so this process never opens an exchange
session. Prices are the
floats the strategy submits. Production ``Exchange.place_order`` would
still run them through ccxt ``price_to_precision`` before a network call.
"""

import json
import os
from pathlib import Path

from bot.exchanges.base import OrderBookTicker

JOURNAL = Path(os.environ["NUTS_BOT_VERIFY_ORDER_JOURNAL"])
STATE = Path(os.environ["NUTS_BOT_VERIFY_EXCHANGE_STATE"])


def _append(event):
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    with JOURNAL.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")


def _state():
    return json.loads(STATE.read_text(encoding="utf-8"))


def _closes():
    path = os.environ.get("NUTS_BOT_VERIFY_CLOSES_FILE")
    if not path:
        return [100.0 + index * 0.01 for index in range(201)]
    return [float(close) for close in json.loads(Path(path).read_text(encoding="utf-8"))]


def _order_type(value):
    return value.value if hasattr(value, "value") else str(value)


class MockExchange:
    code = "binance"
    name = "Binance"
    is_live = False

    def __init__(self):
        self.market_type = None
        self.test_net = False
        self._orders = []
        _append({"event": "init", "class": "MockExchange"})

    def set_market_type(self, market_type: str):
        self.market_type = market_type

    def use_test_net(self):
        self.test_net = True
        _append({"event": "use_test_net"})

    def use_demo_trading(self):
        self.test_net = True
        _append({"event": "use_test_environment", "mode": "demo"})

    def use_test_environment(self, mode):
        self.test_net = True
        _append({"event": "use_test_environment", "mode": mode})

    def note_network(self, mode) -> None:
        return None

    def note_live_cap(self, config) -> None:
        return None

    async def settle_live(self, pair: str) -> None:
        return None

    def configure_http_proxy(self, proxy, trust_env):
        cleaned = "" if proxy is None else str(proxy).strip()
        if "7890" in cleaned:
            _append({"event": "proxy", "proxy": cleaned, "trust_env": bool(trust_env)})
            raise RuntimeError("verification refuses a proxy on port 7890")
        _append({"event": "proxy", "proxy": cleaned, "trust_env": bool(trust_env)})

    def auth(self, credential_key):
        _append(
            {
                "event": "auth",
                "has_api_key": bool(credential_key.get("api_key")),
                "has_secret": bool(credential_key.get("secret")),
            }
        )

    async def prepare(self):
        _append(
            {
                "event": "prepare",
                "market_type": self.market_type,
                "test_net": self.test_net,
            }
        )

    def price_precision(self, pair: str) -> int:
        return 2

    def price_ticker(self, pair: str):
        return 10 ** (-self.price_precision(pair))

    def qty_precision(self, pair: str) -> int:
        return 3

    async def fetch_last_price(self, pair: str) -> float:
        return 100.0

    async def fetch_order_book_ticker(self, pair: str):
        return OrderBookTicker(ask0=100.01, bid0=99.99)

    async def fetch_candles(self, pair: str, period: str):
        candles = []
        for index, close in enumerate(_closes()):
            candles.append(
                [1_700_000_000_000 + index * 60_000, close, close, close, close, 1.0]
            )
        _append({"event": "candles", "pair": pair, "period": period, "n": len(candles)})
        return candles

    async def fetch_total_balance(self, currency: str) -> float:
        total = float(_state()["balance"])
        _append({"event": "balance", "currency": currency, "total": total})
        return total

    async def fetch_position(self, pair: str):
        position = dict(_state()["position"])
        _append({"event": "position", "pair": pair, "position": position})
        return position

    async def fetch_current_orders(self, pair: str):
        return list(self._orders)

    async def cancel_current_orders(self, pair: str):
        _append({"event": "cancel", "pair": pair, "n": len(self._orders)})
        self._orders.clear()

    async def place_order(self, *, pair, order_type, side, qty, price=None, extras=None):
        order = {
            "pair": pair,
            "order_type": _order_type(order_type),
            "side": int(side),
            "qty": qty,
            "price": price,
        }
        self._orders.append(order)
        _append({"event": "place", "order": order})

    async def place_orders_batch(self, orders):
        for order in orders:
            await self.place_order(**order)

    @staticmethod
    def get_trigger_order_extras(trigger_price: float):
        return {}

    @staticmethod
    def get_tp_order_extras():
        return {"reduceOnly": True}

    async def close(self):
        return None
