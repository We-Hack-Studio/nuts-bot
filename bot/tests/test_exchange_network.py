import asyncio
from types import SimpleNamespace

import ccxt.async_support as ccxt
import pytest

from bot.exceptions import ExchangeException, ImproperConfig, PositionException
from bot.exchanges import EXCHANGE_TABLE
from bot.exchanges.base import (
    NETWORK_DEMO,
    NETWORK_SANDBOX,
    Exchange,
    apply_exchange_network,
    precision_to_decimal_places,
    price_tick_from_precision,
    resolve_test_net_mode,
    select_market,
)
from bot.exchanges.binance import Binance


class _Recorder:
    def __init__(self):
        self.modes = []

    def use_test_environment(self, mode):
        self.modes.append(mode)


def test_exchange_table_stays_a_mutable_binance_factory():
    assert EXCHANGE_TABLE["binance"] is Binance


def test_production_robot_does_not_select_demo_or_sandbox():
    exchange = _Recorder()
    assert apply_exchange_network(exchange, False, {"testNetMode": "demo"}, {}) is None
    assert exchange.modes == []


def test_test_net_defaults_to_demo_trading():
    exchange = _Recorder()
    mode = apply_exchange_network(exchange, True, {}, {})
    assert mode == NETWORK_DEMO
    assert exchange.modes == [NETWORK_DEMO]


def test_runtime_config_selects_legacy_sandbox_over_env():
    mode = resolve_test_net_mode(
        {"testNetMode": "sandbox"},
        {"NUTS_BOT_TEST_NET_MODE": "demo"},
    )
    assert mode == NETWORK_SANDBOX


def test_env_selects_legacy_sandbox_names():
    assert resolve_test_net_mode({}, {"NUTS_BOT_TEST_NET_MODE": "testnet"}) == NETWORK_SANDBOX
    assert resolve_test_net_mode({}, {"NUTS_BOT_TEST_NET_MODE": "demo-trading"}) == NETWORK_DEMO


def test_unknown_network_mode_is_rejected():
    with pytest.raises(ImproperConfig):
        resolve_test_net_mode({"testNetMode": "live"}, {})


def test_select_market_prefers_linear_swap_over_spot():
    entry = [
        {"symbol": "ETH/USDT", "spot": True, "swap": False},
        {"symbol": "ETH/USDT:USDT", "swap": True, "linear": True, "inverse": False},
    ]
    assert select_market(entry, "future")["symbol"] == "ETH/USDT:USDT"
    assert select_market({"symbol": "ETH/USDT"}, "future")["symbol"] == "ETH/USDT"


def test_select_market_prefers_inverse_for_delivery():
    entry = [
        {"symbol": "ETH/USD", "spot": True},
        {"symbol": "ETH/USD:ETH", "swap": True, "inverse": True},
    ]
    assert select_market(entry, "delivery")["symbol"] == "ETH/USD:ETH"


def test_select_market_falls_back_to_dated_linear_future():
    entry = [
        {"symbol": "ETH/USDT", "spot": True},
        {"symbol": "ETH/USDT:USDT-231229", "future": True, "swap": False, "linear": True},
    ]
    assert select_market(entry, "future")["symbol"] == "ETH/USDT:USDT-231229"


def test_tick_size_precision_becomes_decimal_places():
    assert precision_to_decimal_places(0.01, ccxt.TICK_SIZE) == 2
    assert precision_to_decimal_places(0.001, ccxt.TICK_SIZE) == 3
    assert precision_to_decimal_places(1, ccxt.TICK_SIZE) == 0
    assert price_tick_from_precision(0.01, ccxt.TICK_SIZE) == pytest.approx(0.01)


def test_integer_precision_stays_decimal_places():
    assert precision_to_decimal_places(2, ccxt.DECIMAL_PLACES) == 2
    assert precision_to_decimal_places(2.0, ccxt.DECIMAL_PLACES) == 2
    assert price_tick_from_precision(2, ccxt.DECIMAL_PLACES) == pytest.approx(0.01)


def _exchange_with_markets(price, amount, mode, default_type="future"):
    exchange = Exchange.__new__(Exchange)
    exchange._ccxt_exchange = SimpleNamespace(
        precisionMode=mode,
        options={"defaultType": default_type},
        markets_by_id={
            "ETHUSDT": [
                {"symbol": "ETH/USDT", "spot": True},
                {"symbol": "ETH/USDT:USDT", "swap": True, "linear": True},
            ]
        },
        markets={
            "ETH/USDT:USDT": {"precision": {"price": price, "amount": amount}},
        },
    )
    return exchange


def test_exchange_precision_uses_selected_swap_market():
    exchange = _exchange_with_markets(0.01, 0.001, ccxt.TICK_SIZE)
    assert exchange._pair_to_ccxt_symbol("ETHUSDT") == "ETH/USDT:USDT"
    assert exchange.price_precision("ETHUSDT") == 2
    assert exchange.qty_precision("ETHUSDT") == 3
    assert exchange.price_ticker("ETHUSDT") == pytest.approx(0.01)


def test_binance_does_not_hardcode_local_proxy(monkeypatch):
    monkeypatch.delenv("NUTS_BOT_HTTP_PROXY", raising=False)
    exchange = Binance()
    try:
        assert exchange._ccxt_exchange.aiohttp_proxy in (None, "")
        assert "7890" not in str(exchange._ccxt_exchange.aiohttp_proxy)
        assert exchange._ccxt_exchange.aiohttp_trust_env is True
    finally:
        asyncio.run(exchange.close())


def test_proxy_env_and_empty_override(monkeypatch):
    monkeypatch.setenv("NUTS_BOT_HTTP_PROXY", "http://proxy.example:8080")
    exchange = Binance()
    try:
        assert exchange._ccxt_exchange.aiohttp_proxy == "http://proxy.example:8080"
        assert exchange._ccxt_exchange.aiohttp_trust_env is False
        exchange.configure_http_proxy("", trust_env=False)
        assert exchange._ccxt_exchange.aiohttp_proxy is None
        assert exchange._ccxt_exchange.aiohttp_trust_env is False
    finally:
        asyncio.run(exchange.close())


def test_demo_trading_and_sandbox_hit_different_hosts():
    demo = Binance()
    sandbox = Binance()
    try:
        demo.set_market_type("linear_perpetual")
        demo.use_test_environment(NETWORK_DEMO)
        sandbox.set_market_type("linear_perpetual")
        sandbox.use_test_environment(NETWORK_SANDBOX)
        assert "demo-fapi.binance.com" in demo._ccxt_exchange.urls["api"]["fapiPublic"]
        assert "testnet.binancefuture.com" in sandbox._ccxt_exchange.urls["api"]["fapiPublic"]
        assert demo._ccxt_exchange.options.get("enableDemoTrading") is True
        assert sandbox._ccxt_exchange.options.get("sandboxMode") is True
    finally:
        asyncio.run(demo.close())
        asyncio.run(sandbox.close())


def test_missing_enable_demo_trading_is_an_exchange_error():
    exchange = Exchange.__new__(Exchange)
    exchange._ccxt_exchange = SimpleNamespace(set_sandbox_mode=lambda enabled: None)
    with pytest.raises(ExchangeException, match="enable_demo_trading"):
        exchange.use_demo_trading()


def _position(**overrides):
    payload = {
        "symbol": "ETHUSDT",
        "positionAmt": "0",
        "liquidationPrice": "0",
        "entryPrice": "0",
        "unRealizedProfit": "0",
    }
    payload.update(overrides)
    return payload


def test_fetch_position_prefers_v2_and_symbol():
    calls = []

    async def v2(params):
        calls.append(("v2", params))
        return [_position(positionAmt="0.204", liquidationPrice="100", entryPrice="1467.22", unRealizedProfit="1")]

    async def v1(params):
        calls.append(("v1", params))
        return [{"code": -5000, "msg": "retired"}]

    exchange = Binance.__new__(Binance)
    exchange._ccxt_exchange = SimpleNamespace(
        options={"defaultType": "future"},
        fapiPrivateV2GetPositionRisk=v2,
        fapiPrivateGetPositionRisk=v1,
        fapiPrivate_get_positionrisk=v1,
    )
    position = asyncio.run(exchange.fetch_position("ETHUSDT"))
    assert calls == [("v2", {"symbol": "ETHUSDT"})]
    assert position["qty"] == pytest.approx(0.204)
    assert position["side"] == 1
    assert position["avg_price"] == pytest.approx(1467.22)


def test_fetch_position_surfaces_retired_v1_payload():
    async def v2(params):
        return {"code": -5000, "msg": "GET /fapi/v1/positionRisk is retired"}

    exchange = Binance.__new__(Binance)
    exchange._ccxt_exchange = SimpleNamespace(
        options={"defaultType": "future"},
        fapiPrivateV2GetPositionRisk=v2,
    )
    with pytest.raises(ExchangeException, match="-5000|retired"):
        asyncio.run(exchange.fetch_position("ETHUSDT"))


def test_fetch_position_falls_back_when_v2_is_absent():
    calls = []

    async def legacy(params):
        calls.append(params)
        return []

    exchange = Binance.__new__(Binance)
    exchange._ccxt_exchange = SimpleNamespace(
        options={"defaultType": "future"},
        fapiPrivate_get_positionrisk=legacy,
    )
    position = asyncio.run(exchange.fetch_position("ETHUSDT"))
    assert calls == [{"symbol": "ETHUSDT"}]
    assert position["side"] == 0
    assert position["qty"] == 0


def test_fetch_position_rejects_multiple_open_positions():
    async def v2(params):
        return [
            _position(positionAmt="1", positionSide="LONG"),
            _position(positionAmt="-1", positionSide="SHORT"),
        ]

    exchange = Binance.__new__(Binance)
    exchange._ccxt_exchange = SimpleNamespace(
        options={"defaultType": "future"},
        fapiPrivateV2GetPositionRisk=v2,
    )
    with pytest.raises(PositionException):
        asyncio.run(exchange.fetch_position("ETHUSDT"))
