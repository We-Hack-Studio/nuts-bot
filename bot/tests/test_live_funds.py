import asyncio
import importlib.util
import logging
from decimal import Decimal
from types import SimpleNamespace

import pytest

import main as bot_main
from bot.enums import OrderType
from bot.exceptions import ExchangeException, ImproperConfig, RiskControlException
from bot.exchanges.base import NETWORK_DEMO, NETWORK_LIVE, Exchange, apply_exchange_network
from bot.exchanges.binance import Binance


class _Ccxt:
    def __init__(self):
        self.created = []

    def amount_to_precision(self, symbol, qty):
        return format(Decimal(str(qty)), "f")

    def price_to_precision(self, symbol, price):
        return format(Decimal(str(price)), "f")

    async def create_order(self, **kwargs):
        self.created.append(kwargs)


def _exchange(*, live, cap, position=None, orders=None, last="100"):
    exchange = Exchange.__new__(Exchange)
    exchange._ccxt_exchange = _Ccxt()
    exchange._network = NETWORK_LIVE if live else NETWORK_DEMO
    exchange._live_max_notional = cap
    exchange._position = {"qty": 0, "side": 0} if position is None else dict(position)
    exchange._orders = [] if orders is None else list(orders)
    exchange.cancels = []
    exchange.reads = []
    exchange.trigger_order_type_table = Binance.trigger_order_type_table
    exchange.get_trigger_order_extras = Binance.get_trigger_order_extras
    exchange.get_tp_order_extras = Binance.get_tp_order_extras
    exchange._pair_to_ccxt_symbol = lambda pair: "ETH/USDT:USDT"

    async def fetch_position(pair):
        exchange.reads.append(("position", pair))
        return dict(exchange._position)

    async def fetch_current_orders(pair):
        exchange.reads.append(("orders", pair))
        return list(exchange._orders)

    async def fetch_last_price(pair):
        exchange.reads.append(("last", pair))
        return Decimal(last)

    async def cancel_current_orders(pair):
        exchange.cancels.append(pair)
        exchange._orders.clear()

    exchange.fetch_position = fetch_position
    exchange.fetch_current_orders = fetch_current_orders
    exchange.fetch_last_price = fetch_last_price
    exchange.cancel_current_orders = cancel_current_orders
    return exchange


def _buy(qty, price=100):
    return {
        "pair": "ETHUSDT",
        "order_type": OrderType.limit,
        "side": 1,
        "qty": qty,
        "price": price,
    }


def test_live_batch_over_cap_sends_nothing():
    exchange = _exchange(live=True, cap=Decimal("50"))
    orders = [_buy("0.4"), _buy("0.4")]
    with pytest.raises(RiskControlException):
        asyncio.run(exchange.place_orders_batch(orders))
    assert exchange._ccxt_exchange.created == []


def test_live_without_cap_refuses_new_size():
    exchange = _exchange(live=True, cap=None)
    with pytest.raises(RiskControlException):
        asyncio.run(exchange.place_order(**_buy("0.1")))
    assert exchange._ccxt_exchange.created == []


def test_live_cap_allows_an_order_at_the_ceiling():
    exchange = _exchange(live=True, cap=Decimal("50"))
    asyncio.run(exchange.place_order(**_buy("0.5")))
    assert len(exchange._ccxt_exchange.created) == 1


def test_resting_size_counts_toward_the_cap():
    exchange = _exchange(
        live=True,
        cap=Decimal("50"),
        orders=[{"pair": "ETHUSDT", "side": 1, "qty": "0.4", "price": "100"}],
    )
    with pytest.raises(RiskControlException):
        asyncio.run(exchange.place_order(**_buy("0.4")))
    assert exchange._ccxt_exchange.created == []


def test_demo_without_cap_still_places():
    exchange = _exchange(live=False, cap=None)

    async def forbid(pair):
        raise AssertionError("demo placement read %s" % pair)

    exchange.fetch_position = forbid
    exchange.fetch_current_orders = forbid
    exchange.fetch_last_price = forbid
    asyncio.run(exchange.place_orders_batch([_buy("1"), _buy("1")]))
    assert len(exchange._ccxt_exchange.created) == 2


def test_limit_exit_is_allowed_when_the_cap_is_closed():
    exchange = _exchange(
        live=True,
        cap=Decimal("0"),
        position={"qty": "1", "side": 1},
    )
    asyncio.run(
        exchange.place_order(
            pair="ETHUSDT",
            order_type=OrderType.limit,
            side=-1,
            qty="1",
            price="90",
        )
    )
    assert len(exchange._ccxt_exchange.created) == 1


def test_protective_orders_place_when_the_cap_is_missing():
    exchange = _exchange(live=True, cap=None)

    async def forbid(pair):
        raise AssertionError("reduce-only batch read %s" % pair)

    exchange.fetch_position = forbid
    exchange.fetch_current_orders = forbid
    exchange.fetch_last_price = forbid
    asyncio.run(
        exchange.place_orders_batch(
            [
                {
                    "pair": "ETHUSDT",
                    "order_type": OrderType.limit,
                    "side": -1,
                    "qty": "2",
                    "price": "110",
                    "extras": {"reduceOnly": True},
                },
                {
                    "pair": "ETHUSDT",
                    "order_type": OrderType.trigger,
                    "side": -1,
                    "qty": "2",
                    "price": "90",
                },
            ]
        )
    )
    created = exchange._ccxt_exchange.created
    assert len(created) == 2
    assert created[0]["params"]["reduceOnly"] is True
    assert created[1]["params"]["reduceOnly"] is True
    assert created[1]["type"] == "stop_market"


def test_settle_cancels_and_flattens_then_idles():
    exchange = _exchange(
        live=True,
        cap=None,
        position={"qty": "0.2", "side": 1},
        orders=[{"pair": "ETHUSDT", "side": 1, "qty": "0.2", "price": "100"}],
    )
    asyncio.run(exchange.settle_live("ETHUSDT"))
    assert exchange.cancels == ["ETHUSDT"]
    created = exchange._ccxt_exchange.created
    assert len(created) == 1
    assert created[0]["side"] == "sell"
    assert created[0]["type"] == OrderType.market
    assert created[0]["params"] == {"reduceOnly": True}
    assert created[0]["amount"] == "0.2"
    exchange._position = {"qty": 0, "side": 0}
    asyncio.run(exchange.settle_live("ETHUSDT"))
    assert exchange.cancels == ["ETHUSDT"]
    assert len(exchange._ccxt_exchange.created) == 1


def test_settle_still_flattens_when_cancel_fails():
    exchange = _exchange(
        live=True,
        cap=Decimal("0"),
        position={"qty": "1", "side": -1},
        orders=[{"pair": "ETHUSDT", "side": -1, "qty": "1", "price": "100"}],
    )

    async def cancel_current_orders(pair):
        exchange.cancels.append(pair)
        raise ExchangeException("Failed to cancel current orders")

    exchange.cancel_current_orders = cancel_current_orders
    asyncio.run(exchange.settle_live("ETHUSDT"))
    created = exchange._ccxt_exchange.created
    assert exchange.cancels == ["ETHUSDT"]
    assert len(created) == 1
    assert created[0]["side"] == "buy"
    assert created[0]["params"]["reduceOnly"] is True


def test_demo_settle_does_not_cancel_or_place():
    exchange = _exchange(
        live=False,
        cap=Decimal("1"),
        position={"qty": "1", "side": 1},
        orders=[{"pair": "ETHUSDT", "side": 1, "qty": "1", "price": "100"}],
    )
    asyncio.run(exchange.settle_live("ETHUSDT"))
    assert exchange.cancels == []
    assert exchange._ccxt_exchange.created == []
    assert exchange.reads == []


def test_production_apply_stores_a_live_cap_and_ignores_demo_mode():
    exchange = Exchange.__new__(Exchange)
    mode = apply_exchange_network(
        exchange,
        False,
        {"testNetMode": "demo", "liveMaxNotional": "50"},
        {},
    )
    assert mode is None
    assert exchange.is_live is True
    assert exchange._live_max_notional == Decimal("50")


def test_bad_live_cap_is_rejected_before_the_loop():
    exchange = Exchange.__new__(Exchange)
    with pytest.raises(ImproperConfig):
        apply_exchange_network(exchange, False, {"liveMaxNotional": True}, {})


def _run_disabled_bot(exchange, monkeypatch, caplog):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    logs = []
    try:
        bot = bot_main.Bot(
            {
                "robotId": 1,
                "restApiBaseUrl": "http://127.0.0.1:9/api/v1",
                "wsApiUri": "ws://127.0.0.1:9/ws/v1/streams/",
                "apiKey": "live-safety-test",
            }
        )

        async def _prepare():
            bot._exchange = exchange
            bot._strategy = SimpleNamespace(pair="ETHUSDT")

        seen = {"n": 0}

        async def get_robot(_robot_id):
            seen["n"] += 1
            if seen["n"] > 1:
                raise ImproperConfig("stop")
            return {"enabled": False}

        async def robot_log(text="", **kwargs):
            logs.append(kwargs.get("text", text))

        async def fast_sleep(_seconds):
            return None

        bot._prepare = _prepare
        bot._rest_client.get_robot = get_robot
        bot._ws_client.robot_log = robot_log
        monkeypatch.setattr(bot_main.asyncio, "sleep", fast_sleep)
        with caplog.at_level(logging.INFO, logger="bot"):
            loop.run_until_complete(bot.start())
        return logs
    finally:
        pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        loop.close()
        asyncio.set_event_loop(None)


def test_disabled_live_robot_cancels_and_flattens(monkeypatch, caplog):
    exchange = _exchange(
        live=True,
        cap=None,
        position={"qty": "0.2", "side": 1},
        orders=[{"pair": "ETHUSDT", "side": 1, "qty": "0.2", "price": "100"}],
    )
    logs = _run_disabled_bot(exchange, monkeypatch, caplog)
    assert "Robot it not enabled" in caplog.text
    assert "未开启机器人..." in logs
    assert exchange.cancels == ["ETHUSDT"]
    assert len(exchange._ccxt_exchange.created) == 1
    assert exchange._ccxt_exchange.created[0]["params"]["reduceOnly"] is True


def test_disabled_demo_robot_does_not_settle(monkeypatch, caplog):
    calls = []

    class Demo:
        is_live = False

        async def settle_live(self, pair):
            calls.append(pair)

    _run_disabled_bot(Demo(), monkeypatch, caplog)
    assert calls == []
    assert "Robot it not enabled" in caplog.text


def test_mock_is_live_stays_false_and_settle_does_not_place(tmp_path, monkeypatch):
    journal = tmp_path / "orders.jsonl"
    state = tmp_path / "state.json"
    state.write_text(
        '{"balance": "1000", "position": {"qty": 1, "side": 1}}',
        encoding="utf-8",
    )
    monkeypatch.setenv("NUTS_BOT_VERIFY_ORDER_JOURNAL", str(journal))
    monkeypatch.setenv("NUTS_BOT_VERIFY_EXCHANGE_STATE", str(state))
    path = (
        __import__("pathlib").Path(__file__).resolve().parents[2]
        / ".cursor"
        / "skills"
        / "verify-nuts-bot"
        / "scripts"
        / "mock_exchange.py"
    )
    spec = importlib.util.spec_from_file_location("verify_mock_exchange", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    exchange = module.MockExchange()
    exchange.note_network(None)
    exchange.note_live_cap({"liveMaxNotional": "1"})
    assert exchange.is_live is False
    asyncio.run(exchange.settle_live("ETHUSDT"))
    text = journal.read_text(encoding="utf-8")
    assert '"event": "place"' not in text
    assert '"event": "cancel"' not in text
